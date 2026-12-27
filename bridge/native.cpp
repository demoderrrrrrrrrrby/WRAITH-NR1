// In-renderer post-RR integration. No DXGI proxy, API hooks or swap-chain changes.
#include <Windows.h>
#include <d3d12.h>
#include <wrl/client.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <format>
#include <string>
#include <string_view>
#include "nr/host.hpp"
#include "nr/session.hpp"
#include "nr/log.hpp"
#include "sources/nr_pipeline.hpp"
#include "sources/work_size.hpp"

namespace {
namespace nr = uplift::nr;
namespace src = uplift::sources;
namespace col = uplift::color;
using Microsoft::WRL::ComPtr;
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

void info(std::string_view msg) { nr::Log(nr::LogLevel::INFO,msg); }
struct Handle {
    HANDLE h = nullptr;
    ~Handle(){ if (h && h!=INVALID_HANDLE_VALUE) CloseHandle(h); }
    Handle() = default;
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
};
// Borrowed from the renderer. Registration must precede recording and outlive shutdown.
nr::Host* provider = nullptr;
ID3D12Device* registeredDevice = nullptr;
struct State {
    Handle event;
    ComPtr<ID3D12Device> device;
    ComPtr<ID3D12Fence> fence;
    ComPtr<ID3D12CommandQueue> last;
    std::unique_ptr<nr::Timeline> timeline;
    std::unique_ptr<nr::Session> session;
    std::unique_ptr<src::NrPipeline> pipeline;
    ID3D12GraphicsCommandList* pending=nullptr;
    ID3D12CommandQueue* prepared=nullptr;
    nr::Size previous{};
    Clock::time_point lastTime{};
    bool gap=true, fault=false;
    uint64_t calls=0,applied=0,submissions=0,switches=0,cancelled=0;
    void init(ID3D12GraphicsCommandList* list) {
        event.h=CreateEventW(nullptr,FALSE,FALSE,nullptr);
        if (!event.h || FAILED(list->GetDevice(IID_PPV_ARGS(&device))) ||
            device.Get()!=registeredDevice ||
            FAILED(device->CreateFence(0,D3D12_FENCE_FLAG_NONE,IID_PPV_ARGS(&fence))))
            throw std::runtime_error("D3D12 fence initialization failed");
        // Single ticket from record to actual submission. Every mark uses this same ordered fence.
        timeline=std::make_unique<nr::Timeline>(
          [this] { return fence->GetCompletedValue(); },
          [this](ID3D12CommandQueue* q,uint64_t v) {
            if (FAILED(q->Signal(fence.Get(),v))) { fault=true; info("queue signal failed"); }
          },
          [this](uint64_t v,std::chrono::milliseconds timeout) {
            if (!last || fence->GetCompletedValue()>=v) return true;
            return SUCCEEDED(fence->SetEventOnCompletion(v,event.h)) &&
                WaitForSingleObject(event.h,static_cast<DWORD>(timeout.count()))==WAIT_OBJECT_0 &&
                fence->GetCompletedValue()>=v;
          });
        timeline->BeginFrame(nullptr);
        session=std::make_unique<nr::Session>(*provider,*timeline);
        pipeline=std::make_unique<src::NrPipeline>(device.Get(),*session,*timeline);
        std::string why;
        if(!pipeline->Initialize(&why)) throw std::runtime_error(why);
        std::array<uint32_t,nr::MAX_PASSES> presets{};
        presets.fill(1);
        session->SetCreateOptions(presets,3);
        session->SetPassCount(1);
        session->SetGrace(3s);
        session->SetVramCheck(nr::VramCheck::CAREFUL);
        session->SetEnabled(true);
        info("post-RR D3D12 linear HDR; edge aware; temporal history reset on gaps");
    }
    int record(ID3D12GraphicsCommandList* list, ID3D12Resource* out, ID3D12Resource* mv,
               ID3D12Resource* depth, UINT w,UINT h,UINT iw,UINT ih,bool reset,UINT scale) {
        if (fault || pending) {gap=true;return 0;}
        auto kind=list->GetType();
        auto d=out->GetDesc(),m=mv->GetDesc(),z=depth->GetDesc();
        auto fits=[](const D3D12_RESOURCE_DESC& desc,UINT width,UINT height){
            return desc.Dimension==D3D12_RESOURCE_DIMENSION_TEXTURE2D && desc.SampleDesc.Count==1 &&
                desc.DepthOrArraySize==1 && desc.Width>=width && desc.Height>=height;
        };
        if (kind!=D3D12_COMMAND_LIST_TYPE_DIRECT ||
            !fits(d,w,h) || !fits(m,iw,ih) || !fits(z,iw,ih) || !iw || !ih ||
            d.Format!=DXGI_FORMAT_R16G16B16A16_FLOAT || !(d.Flags&D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS) ||
            m.Format!=DXGI_FORMAT_R16G16_FLOAT || (scale!=50 && scale!=58 && scale!=75 && scale!=100)) {
            if(!calls) info(std::format("incompatible inputs: color {}, mv {}, z {}, scale {}",int(d.Format),int(m.Format),int(z.Format),scale));
            gap=true;return 0;
        }
        if (!w || !h) {gap=true;return 0;}
        const double ratio=static_cast<double>(scale)/100.0;
        const auto work=src::WorkSize(w*ratio,h*ratio,{w,h});
        if(!nr::MeetsNrFloor(work)){gap=true;return 0;}
        ComPtr<ID3D12Device> currentDevice;
        if(FAILED(list->GetDevice(IID_PPV_ARGS(&currentDevice))) || currentDevice.Get()!=device.Get()) {
            gap=true;return 0;
        }
        pending=list;
        session->SetEnabled(true);
        prepared=nullptr;
        session->NoteFrameSize(work);
        session->Tick();
        if (session->State()!=nr::SessionState::ACTIVE) {
            pipeline->ReleaseIntermediates();
            gap=true;return 0;
        }
        auto now=Clock::now();
        float dt=lastTime==Clock::time_point{}?1.f/30.f:std::chrono::duration<float>(now-lastTime).count();
        lastTime=now;
        src::LookConfig look{};
        look.fixes.input_exposure=col::InputExposure::AUTO;
        look.fixes.auto_mode=col::AutoExposureMode::BLEND;
        look.fixes.auto_blend=.80f;
        look.frame_seconds=std::clamp(dt,1.f/300.f,.1f);
        pipeline->SetLookConfig(look);
        src::UavTarget target{};
        target.resource=out;
        target.region={0,0,w,h};
        target.encoding=col::Encoding::LINEAR_BT709;
        target.diffuse_white_nits=100.f;
        target.transfer_strength=1.f;
        target.color_strength=0.f;
        target.direct_motion_only=true;
        nr::FrameInputs inputs{};
        inputs.motion={mv,{0,0,iw,ih}};
        inputs.reset_hint=reset || gap || dt>.25f || work!=previous;
        inputs.depth_inverted=1;
        nr::Controls controls{};
        controls.intensity=.75f;
        controls.mask_blend_mode=1;
        src::WorkLayout layout{};
        layout.image=work;
        auto r=pipeline->RecordUav(list,target,inputs,controls,layout);
        ++calls;
        if(r.nr_applied) ++applied;
        if(calls==1 || gap==r.nr_applied || calls%300==0 || work!=previous) {
            info(std::format("work={}x{} output={}x{} vectors={}x{} calls={} applied={} passes={} reason={} list={} switches={}",
                 work.width,work.height,w,h,iw,ih,calls,applied,r.passes_run,int(r.reason),int(kind),switches));
        }
        previous=work;
        gap=!r.nr_applied;
        return r.nr_applied?1:0;
    }
    void before(ID3D12CommandQueue* q) {
        if(last && last.Get()!=q) {
            ++switches;
            // For an actual queue switch order this list after the previous submission on the GPU.
            const auto value=timeline->CurrentFrame()-1;
            if (fence->GetCompletedValue()<value && FAILED(q->Wait(fence.Get(),value))) {
                fault=true;
                info("queue ordering failed; disabling NR");
            }
        }
        prepared=q;
    }
    void submitted(ID3D12CommandQueue* q) {
        pending=nullptr;
        if(!q) {++cancelled;gap=true;return;}
        if(last && last.Get()!=q && prepared!=q) {
            fault=true;info("missing pre-submit on queue change");
        }
        timeline->BeginFrame(q);
        last=q;
        ++submissions;
        timeline->Poll();
    }
};
std::mutex gate;
State* state=nullptr;
bool disabled=false;
void disable(const char* reason) noexcept {
    disabled=true;
    try { info(reason); } catch(...) {}
}
}
#define EXPORT extern "C" __declspec(dllexport)
// The application supplies a compatible, authorized implementation of the upstream Host API.
EXPORT int32_t sn_set_provider(nr::Host* host, ID3D12Device* device) noexcept {
    std::lock_guard guard(gate);
    if (disabled || state || provider || !host || !device) return 0;
    provider=host;
    registeredDevice=device;
    return 1;
}
EXPORT int32_t sn_prepare() noexcept {
    std::lock_guard guard(gate);
    return provider && !disabled && (!state || !state->fault) ? 1 : 0;
}
// Called only while winding down after a setting change. No waits on a render thread.
EXPORT int32_t sn_idle() noexcept {
    std::lock_guard guard(gate);
    if (disabled || !state || state->fault) return 0;
    if (state->pending) return 1;
    try {
        state->gap=true;
        state->session->SetEnabled(false);
        state->session->Tick();
        if (state->session->State()!=nr::SessionState::OFF) return 1;
        state->pipeline->ReleaseIntermediates();
        state->timeline->Poll();
        info("idle: NR features and intermediates released");
    } catch (...) {disable("idle cleanup failure");}
    return 0;
}
EXPORT int32_t sn_record(ID3D12GraphicsCommandList* list, ID3D12Resource* out,ID3D12Resource* motion,
                        ID3D12Resource* depth,UINT w,UINT h,UINT iw,UINT ih,UINT reset,UINT scale) noexcept {
    std::lock_guard guard(gate);
    if (disabled || !provider || !list || !out || !motion || !depth) return 0;
    try {
        if (!state) {
            auto candidate=std::make_unique<State>();
            candidate->init(list);
            state=candidate.release();
        }
        return state->record(list,out,motion,depth,w,h,iw,ih,reset!=0,scale);
    } catch (const std::exception& e) {disable(e.what());}
      catch (...) {disable("unknown record failure");}
    return -1;
}
EXPORT void sn_before_submit(ID3D12CommandQueue* q,ID3D12GraphicsCommandList* list) noexcept {
    std::lock_guard guard(gate);
    if (state && q && list && state->pending==list)
        try { state->before(q); } catch (...) {disable("pre-submit failure");}
}
EXPORT void sn_submitted(ID3D12CommandQueue* q,ID3D12GraphicsCommandList* list) noexcept {
    std::lock_guard guard(gate);
    if (state && list && state->pending==list)
        try { state->submitted(q); } catch (...) {disable("submission failure");}
}
EXPORT int32_t sn_shutdown() noexcept {
    std::lock_guard guard(gate);
    disabled=true;
    try {
        if (state) {
            info(std::format("closing applied={} calls={} submissions={} cancelled={} switches={}",state->applied,
                 state->calls,state->submissions,state->cancelled,state->switches));
            if (state->pending) { info("unsubmitted list; retaining resources");return 0; }
            if (FAILED(state->device->GetDeviceRemovedReason())) state->session->OnDeviceLost();
            else {
                if (state->fault || !state->timeline->WaitIdle(3000ms).empty()) {
                    info("could not prove GPU idle; retaining resources");return 0;
                }
                state->session->OnDeviceDestroyed();
            }
            delete state;
            state=nullptr;
        }
        provider=nullptr;
        registeredDevice=nullptr;
        return 1;
    } catch (...) { disable("shutdown failure"); return 0; }
}
