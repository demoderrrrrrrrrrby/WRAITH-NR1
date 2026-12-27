// WRAITH NR1 optional desktop hardware overlay. No game memory, hooks or driver installs.
#define NOMINMAX
#include <windows.h>
#include <tlhelp32.h>
#include <gdiplus.h>
#include <shlwapi.h>
#include <memory>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <ctime>
#include <filesystem>
#include <string>
using namespace Gdiplus;
namespace fs = std::filesystem;
using std::wstring;

struct Sample {
    int cpu=-1, cpuC=-1, gpu=-1, gpuC=-1, watts=-1, cpuW=-1;
    float ram=-1,vram=-1;
};
// Layout from the installed MSI Afterburner SDK, version 2.0.
struct Header { DWORD tag, version, bytes, count, stride, epoch, gpus, gpuStride; };
struct Sensor { char name[260], other[1040]; float reading; };
static_assert(sizeof(Header)==32 && offsetof(Sensor,reading)==1300);
void readMsi(Sample& m) {
    HANDLE map=OpenFileMappingW(FILE_MAP_READ,FALSE,L"MAHMSharedMemory");
    if (!map) return;
    auto p=static_cast<const BYTE*>(MapViewOfFile(map,FILE_MAP_READ,0,0,0));
    CloseHandle(map);
    if (!p) return;
    MEMORY_BASIC_INFORMATION info{};
    if (VirtualQuery(p,&info,sizeof info) && info.RegionSize>=sizeof(Header)) {
        Header h{}; memcpy(&h,p,sizeof h);
        if (h.tag==0x4d41484d && (h.version>>16)==2 && h.bytes>=sizeof h &&
            h.bytes<=info.RegionSize && h.stride>=sizeof(Sensor) && h.count<=4096 &&
            h.count<=(info.RegionSize-h.bytes)/h.stride && std::abs(time(nullptr)-h.epoch)<=5) {
            for (size_t i=0;i<h.count;++i) {
                const BYTE *entry=p+h.bytes+i*h.stride;
                const char *n=reinterpret_cast<const char*>(entry);
                float v; memcpy(&v,entry+offsetof(Sensor,reading),sizeof v);
                if (!std::isfinite(v) || v<0 || v>1000) continue;
                if (!strncmp(n,"CPU temperature",260) && v>0 && v<=125) m.cpuC=lroundf(v);
                else if (!strncmp(n,"CPU usage",260) && v<=100) m.cpu=lroundf(v);
                else if (!strncmp(n,"CPU power",260)) m.cpuW=lroundf(v);
            }
        }
    }
    UnmapViewOfFile(p);
}

class Sensors {
    using Device=void*;
    struct Util { unsigned gpu,memory; };
    struct Vram { uint64_t total,free,used; };
    using Init=int(*)();
    using Handle=int(*)(unsigned,Device*);
    using ReadUtil=int(*)(Device,Util*);
    using ReadTemp=int(*)(Device,unsigned,unsigned*);
    using ReadPower=int(*)(Device,unsigned*);
    using ReadMemory=int(*)(Device,Vram*);
    HMODULE mod=LoadLibraryExW(L"nvml.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32);
    Device device=nullptr;
    template<class T> T api(const char* name) {
        FARPROC a=mod ? GetProcAddress(mod,name) : nullptr;
        T f{}; static_assert(sizeof(f)==sizeof(a)); memcpy(&f,&a,sizeof f); return f;
    }
    Init init=api<Init>("nvmlInit_v2"), stop=api<Init>("nvmlShutdown");
    Handle get=api<Handle>("nvmlDeviceGetHandleByIndex_v2");
    ReadUtil util=api<ReadUtil>("nvmlDeviceGetUtilizationRates");
    ReadTemp temp=api<ReadTemp>("nvmlDeviceGetTemperature");
    ReadPower power=api<ReadPower>("nvmlDeviceGetPowerUsage");
    ReadMemory memory=api<ReadMemory>("nvmlDeviceGetMemoryInfo");
    bool ready=init && stop && get && init()==0;
    uint64_t idle=0, total=0;
    static uint64_t ns(FILETIME t) { return (uint64_t(t.dwHighDateTime)<<32)|t.dwLowDateTime; }
public:
    ~Sensors() { if (ready) stop(); if (mod) FreeLibrary(mod); }
    Sample poll() {
        Sample s; readMsi(s);
        FILETIME i,k,u;
        if (GetSystemTimes(&i,&k,&u)) {
            const auto t=ns(k)+ns(u);
            if (s.cpu<0 && total && t>total && ns(i)>=idle)
                s.cpu=std::clamp(int(lround(100.0*(1.0-double(ns(i)-idle)/double(t-total)))),0,100);
            total=t; idle=ns(i);
        }
        MEMORYSTATUSEX ms{}; ms.dwLength=sizeof ms;
        if (GlobalMemoryStatusEx(&ms)) s.ram=float(ms.ullTotalPhys-ms.ullAvailPhys)/1073741824.f;
        if (ready && !device && get(0,&device)) device=nullptr;
        if (device) {
            Util data{}; unsigned r=0;
            if (util && !util(device,&data) && data.gpu<=100) s.gpu=int(data.gpu);
            if (temp && !temp(device,0,&r) && r>0 && r<125) s.gpuC=int(r);
            if (power && !power(device,&r) && r<1500000) s.watts=int((r+500)/1000);
            Vram mem{};
            if(memory && !memory(device,&mem) && mem.used<=mem.total) s.vram=float(mem.used)/1073741824.f;
            if (s.gpu<0 && s.gpuC<0) device=nullptr;
        }
        return s;
    }
};

wstring number(int v,const wchar_t* unit) { return v<0 ? L"—" : std::to_wstring(v)+unit; }
void roundBox(GraphicsPath& path,float x,float y,float w,float h,float d) {
    path.AddArc(x,y,d,d,180.f,90.f); path.AddArc(x+w-d,y,d,d,270.f,90.f);
    path.AddArc(x+w-d,y+h-d,d,d,0.f,90.f); path.AddArc(x,y+h-d,d,d,90.f,90.f);
    path.CloseFigure();
}
// Units are relative to a 1080p game client. A per-monitor-aware window uses
// client pixels, never applying the Windows desktop scale a second time.
struct Layout { float right, top, width, height; };
constexpr Layout modern{4,90,244,122};
wstring capacity(const wchar_t* name,float gib) {
    wchar_t value[50]; swprintf_s(value,L"%s  %.1f GiB",name,gib);
    return gib>=0 ? wstring(value) : wstring(name)+L"  —";
}

// Decode the embedded artwork once. The crop removes unused dark margins in
// the supplied logo without distorting its proportions or losing the glow.
class Mark {
    std::unique_ptr<Bitmap> icon;
    float aspect=1.f;
    void prepare(Bitmap& src) {
        const int w=int(src.GetWidth()), h=int(src.GetHeight());
        if (w<1 || h<1 || w>8192 || h>8192) return;
        Rect bounds(0,0,w,h); BitmapData data{};
        if (src.LockBits(&bounds,ImageLockModeRead,PixelFormat32bppARGB,&data)!=Ok) return;
        int l=w, t=h, r=-1, b=-1;
        for(int y=0;y<h;++y) {
            const auto row=static_cast<const BYTE*>(data.Scan0)+ptrdiff_t(y)*data.Stride;
            for(int x=0;x<w;++x) {
                const auto p=row+4*x;
                if (p[3]<48 || p[2]<64 || p[2]<std::max(p[0],p[1])+28) continue;
                l=std::min(l,x);r=std::max(r,x);t=std::min(t,y);b=std::max(b,y);
            }
        }
        src.UnlockBits(&data);
        if (r<l || b<t) return;
        const int pad=std::max(1,std::max(r-l,b-t)/18);
        l=std::max(0,l-pad);t=std::max(0,t-pad);
        r=std::min(w-1,r+pad);b=std::min(h-1,b+pad);
        const int sw=r-l+1,sh=b-t+1;
        aspect=float(sw)/sh;
        const float factor=std::min(1.f,180.f/std::max(sw,sh));
        int iw=std::max(1,int(lroundf(sw*factor))),ih=std::max(1,int(lroundf(sh*factor)));
        auto temp=std::make_unique<Bitmap>(iw,ih,PixelFormat32bppPARGB);
        {
            Graphics paint(temp.get());
            paint.Clear(Color(255,8,8,11));
            paint.SetInterpolationMode(InterpolationModeHighQualityBicubic);
            paint.SetPixelOffsetMode(PixelOffsetModeHalf);
            ImageAttributes attrs;attrs.SetWrapMode(WrapModeTileFlipXY);
            if(paint.DrawImage(&src,Rect(0,0,iw,ih),l,t,sw,sh,UnitPixel,&attrs)!=Ok) return;
        }
        icon=std::move(temp);
    }
public:
    explicit Mark(HINSTANCE instance) {
        auto resource=FindResourceW(instance,MAKEINTRESOURCEW(101),RT_RCDATA);
        if (!resource) return;
        const DWORD len=SizeofResource(instance,resource);
        auto buf=static_cast<const BYTE*>(LockResource(LoadResource(instance,resource)));
        if (!buf || len==0 || len>32u*1024u*1024u) return;
        IStream* stream=SHCreateMemStream(buf,len);
        if (!stream) return;
        {
            Bitmap image(stream);
            if (image.GetLastStatus()==Ok) prepare(image);
        }
        stream->Release();
    }
    bool loaded() const {return icon!=nullptr;}
    void draw(Graphics& g, float cx, float cy) const {
        if(icon) {
            const float w=std::min(43.f,32.f*aspect), h=w/aspect;
            g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
            g.SetPixelOffsetMode(PixelOffsetModeHalf);
            ImageAttributes attrs; attrs.SetWrapMode(WrapModeTileFlipXY);
            g.DrawImage(icon.get(),RectF(cx-.5f*w,cy-.5f*h,w,h),0.f,0.f,
                float(icon->GetWidth()),float(icon->GetHeight()),UnitPixel,&attrs);
            g.SetPixelOffsetMode(PixelOffsetModeDefault);
            return;
        }
        // A small geometric fallback keeps the overlay usable if a resource is missing.
        const PointF pts[]={{cx-18.f,cy-10.f},{cx-10.f,cy-10.f},{cx-6.f,cy+1.f},
            {cx,cy-7.f},{cx+6.f,cy+1.f},{cx+10.f,cy-10.f},{cx+18.f,cy-10.f},
            {cx+8.f,cy+12.f},{cx,cy+3.f},{cx-8.f,cy+12.f}};
        SolidBrush red(Color(255,244,42,64));g.FillPolygon(&red,pts,int(std::size(pts)));
    }
};

// Fit the actual ink rather than relying on a font's nominal width. Integer
// percentage peaks, 3-digit temperatures and unavailable values share a cell.
enum class Align { Left, Right, Center };
void render(Bitmap& bmp,const Sample& s,const Mark& mark) {
    const float width=modern.width, height=modern.height;
    Graphics g(&bmp);
    g.Clear(Color(0,0,0,0));
    g.SetSmoothingMode(SmoothingModeAntiAlias);
    g.ScaleTransform(bmp.GetWidth()/width,bmp.GetHeight()/height);
    GraphicsPath border;roundBox(border,.5f,.5f,width-1.f,height-1.f,12.f);
    SolidBrush body(Color(248,14,16,21)),header(Color(255,8,8,11));
    g.FillPath(&body,&border);
    g.SetClip(&border); g.FillRectangle(&header,0.f,0.f,width,40.f);g.ResetClip();
    FontFamily face(L"Segoe UI");
    const Color white(255,249,249,251), muted(255,198,201,213),red(255,255,71,87);
    const Color teal(255,109,231,222), lilac(255,195,172,255);
    auto ink=[&](const wstring& v,float em,bool bold,Color colour,float x,float y,float w,float h,Align a=Align::Right) {
        GraphicsPath path;
        auto family=face.GetLastStatus()==Ok ? &face : FontFamily::GenericSansSerif();
        if(path.AddString(v.c_str(),-1,family,bold?FontStyleBold:FontStyleRegular,em,PointF(0,0),StringFormat::GenericTypographic())!=Ok) return;
        RectF box;if(path.GetBounds(&box)!=Ok || box.Width<=0.f || box.Height<=0.f) return;
        float scale=std::min({1.f,w/box.Width,h/box.Height});
        const float pad=w-box.Width*scale;
        const float left=x+(a==Align::Right?pad:(a==Align::Center?pad*.5f:0.f));
        Matrix place(scale,0.f,0.f,scale,left-box.X*scale,y-(box.Y+.5f*box.Height)*scale);
        path.Transform(&place); SolidBrush brush(colour);g.FillPath(&brush,&path);
    };
    mark.draw(g,59.f,20.f);
    ink(L"WRAITH",17.5f,true,white,86.f,20.f,74.f,16.f,Align::Left);
    GraphicsPath tag;roundBox(tag,166.f,10.5f,37.f,19.f,6.f);
    SolidBrush badge(Color(255,53,15,23));g.FillPath(&badge,&tag);
    Pen tagEdge(Color(180,174,37,48),.75f);g.DrawPath(&tagEdge,&tag);
    ink(L"NR1",12.f,true,red,169.f,20.f,31.f,12.f,Align::Center);
    Pen line(Color(110,136,43,56),.8f);g.DrawLine(&line,1.f,40.f,width-1.f,40.f);
    for(int row=0;row<2;++row) {
        const bool gpu=row==0; const float y=gpu?53.5f:78.f;
        ink(gpu?L"GPU":L"CPU",13.f,true,gpu?teal:lilac,12.f,y,37.f,14.f,Align::Left);
        ink(number(gpu?s.gpu:s.cpu,L"%"),15.f,true,white,52.f,y,47.f,16.f);
        ink(number(gpu?s.gpuC:s.cpuC,L" °C"),15.f,true,white,106.f,y,59.f,16.f);
        ink(number(gpu?s.watts:s.cpuW,L" W"),13.f,false,muted,173.f,y,59.f,14.f);
    }
    Pen divider(Color(60,194,191,212),.7f);g.DrawLine(&divider,12.f,91.f,width-12.f,91.f);
    ink(capacity(L"VRAM",s.vram),12.5f,false,muted,12.f,106.f,108.f,15.f,Align::Left);
    ink(capacity(L"RAM",s.ram),12.5f,false,muted,125.f,106.f,107.f,15.f);
    Pen rim(Color(68,123,116,133),.8f);g.DrawPath(&rim,&border);
}

struct Surface {
    HDC dc=CreateCompatibleDC(nullptr);
    HBITMAP bits=nullptr;
    HGDIOBJ previous=nullptr;
    BYTE *memory=nullptr;
    int w=0,h=0;
    void clear() {
        if (previous) SelectObject(dc,previous);
        if (bits) DeleteObject(bits);
        previous=nullptr; bits=nullptr; memory=nullptr;
    }
    ~Surface(){ clear(); if(dc) DeleteDC(dc); }
    bool draw(HWND hwnd,POINT pt,float scale,const Sample& sample,const Mark& logo) {
        const auto layout=modern;
        const int width=lroundf(layout.width*scale),height=lroundf(layout.height*scale);
        if (width!=w || height!=h || !memory) {
            clear();
            BITMAPINFO b{}; b.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
            b.bmiHeader.biWidth=width; b.bmiHeader.biHeight=-height;
            b.bmiHeader.biPlanes=1; b.bmiHeader.biBitCount=32; b.bmiHeader.biCompression=BI_RGB;
            void* base=nullptr;
            bits=CreateDIBSection(dc,&b,DIB_RGB_COLORS,&base,nullptr,0);
            if (!bits || !base) return false;
            previous=SelectObject(dc,bits); memory=static_cast<BYTE*>(base);
            w=width;h=height;
        }
        Bitmap out(w,h,w*4,PixelFormat32bppPARGB,memory);
        render(out,sample,logo);
        SIZE sz{w,h}; POINT origin{0,0}; BLENDFUNCTION blend{AC_SRC_OVER,0,255,AC_SRC_ALPHA};
        return UpdateLayeredWindow(hwnd,nullptr,&pt,&sz,dc,&origin,0,&blend,ULW_ALPHA)!=FALSE;
    }
};

fs::path expectedRuntime(const fs::path& telemetry) {
    return telemetry.parent_path()/L"bin"/L"larp.exe";
}
bool imageMatches(const fs::path& expected,const wchar_t* image) {
    return CompareStringOrdinal(expected.c_str(),-1,image,-1,TRUE)==CSTR_EQUAL;
}
DWORD parsePid(const wchar_t* text) {
    DWORD value=0;
    for(;*text;++text) {
        if(*text<L'0' || *text>L'9') return 0;
        DWORD digit=DWORD(*text-L'0');
        if(value>(MAXDWORD-digit)/10) return 0;
        value=value*10+digit;
    }
    return value;
}
// Wait for this launcher's own game process only. Never attach to a different build.
HANDLE openGame(DWORD id,const fs::path& expected) {
    HANDLE game=OpenProcess(SYNCHRONIZE|PROCESS_QUERY_LIMITED_INFORMATION,FALSE,id);
    if (!game) return nullptr;
    wchar_t path[32768]; DWORD size=DWORD(std::size(path));
    if (QueryFullProcessImageNameW(game,0,path,&size) && imageMatches(expected,path) &&
        WaitForSingleObject(game,0)==WAIT_TIMEOUT) return game;
    CloseHandle(game);
    return nullptr;
}
HANDLE waitForGame(DWORD parent,const fs::path& expected) {
    HANDLE launcher=OpenProcess(SYNCHRONIZE,FALSE,parent);
    if (!launcher) return nullptr;
    HANDLE game=nullptr;
    for(int i=0;i<90 && !game && WaitForSingleObject(launcher,0)==WAIT_TIMEOUT;++i) {
        HANDLE ss=CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS,0);
        if (ss!=INVALID_HANDLE_VALUE) {
            PROCESSENTRY32W e{}; e.dwSize=sizeof e;
            if (Process32FirstW(ss,&e)) do {
                if (e.th32ParentProcessID==parent && !_wcsicmp(e.szExeFile,L"larp.exe")) {
                    game=openGame(e.th32ProcessID,expected);
                    if (game) break;
                }
            } while(Process32NextW(ss,&e));
            CloseHandle(ss);
        }
        if(!game) WaitForSingleObject(launcher,500);
    }
    CloseHandle(launcher);
    return game;
}
LRESULT CALLBACK windowProc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp) {
    if (msg==WM_NCHITTEST) return HTTRANSPARENT;
    if (msg==WM_MOUSEACTIVATE) return MA_NOACTIVATE;
    if (msg==WM_DESTROY) {PostQuitMessage(0);return 0;}
    return DefWindowProcW(hwnd,msg,wp,lp);
}
int overlay(HANDLE game,const fs::path& dir,HINSTANCE instance,const Mark& logo) {
    const auto layout=modern;
    const DWORD id=GetProcessId(game);
    wstring name=L"Local\\WRAITH.HardwareHUD."+std::to_wstring(id);
    HANDLE unique=CreateMutexW(nullptr,FALSE,name.c_str());
    if(!unique || GetLastError()==ERROR_ALREADY_EXISTS) return 4;
    WNDCLASSW wc{};wc.hInstance=instance;wc.lpszClassName=L"WraithHardwarePanel";wc.lpfnWndProc=windowProc;
    if (!RegisterClassW(&wc)) return 5;
    HWND panel=CreateWindowExW(WS_EX_LAYERED|WS_EX_TRANSPARENT|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW|WS_EX_TOPMOST,
        wc.lpszClassName,L"WRAITH NR1",WS_POPUP,0,0,1,1,nullptr,nullptr,instance,nullptr);
    if (!panel) return 6;
    Sensors sensors; unsigned count=0;
    Surface surface;
    bool running=true,enabled=true,key=false,visible=false,checked=false;
    ULONGLONG nextSample=0;
    while(running && WaitForSingleObject(game,0)==WAIT_TIMEOUT) {
        MSG msg{};
        while(PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) {
            if (msg.message==WM_QUIT) {running=false;break;}
            if (msg.message==WM_HOTKEY && msg.wParam==1) {enabled=!enabled; nextSample=0;}
            else {TranslateMessage(&msg); DispatchMessageW(&msg);}
        }
        if (!running) break;
        auto front=GetForegroundWindow(); DWORD owner=0;
        GetWindowThreadProcessId(front,&owner);
        RECT rect{}; POINT p{};
        bool active=owner==id && IsWindowVisible(front) && !IsIconic(front)
            && GetClientRect(front,&rect) && rect.right>=960 && rect.bottom>=540 && ClientToScreen(front,&p);
        if (active && !key) key=RegisterHotKey(panel,1,MOD_CONTROL|MOD_ALT|MOD_NOREPEAT,'U')!=FALSE;
        if (!active && key) { UnregisterHotKey(panel,1);key=false; }
        if (!active || !enabled) {
            if (visible) {ShowWindow(panel,SW_HIDE); visible=false;count=0;nextSample=0;}
        } else if (ULONGLONG now=GetTickCount64();now>=nextSample) {
            nextSample=now+1000;
            Sample s=sensors.poll();
            ++count;
            float scale=std::min(float(rect.right)/1920.f,float(rect.bottom)/1080.f);
            p.x+=rect.right-lroundf((layout.right+layout.width)*scale);p.y+=lroundf(layout.top*scale);
            if (GetForegroundWindow()==front && surface.draw(panel,p,scale,s,logo)) {
                if (!visible) {
                    SetWindowPos(panel,HWND_TOPMOST,0,0,0,0,SWP_SHOWWINDOW|SWP_NOACTIVATE|SWP_NOSIZE|SWP_NOMOVE);
                    visible=true;
                }
                if (!checked && count>=3) {
                    FILE* f=nullptr;
                    if (!_wfopen_s(&f,(dir/L"last-panel-nr1.txt").c_str(),L"w")) {
                        fprintf(f,"pid=%lu x=%ld y=%ld width=%d height=%d key=%d cpu=%d cpuC=%d gpu=%d gpuC=%d\n",
                           id,p.x,p.y,surface.w,surface.h,key,s.cpu,s.cpuC,s.gpu,s.gpuC);
                        fclose(f);
                    }
                    checked=true;
                }
            }
        }
        MsgWaitForMultipleObjects(1,&game,FALSE,200,QS_ALLINPUT);
    }
    if (key) UnregisterHotKey(panel,1);
    if (IsWindow(panel)) DestroyWindow(panel);
    CloseHandle(unique);
    return 0;
}
int preview(const fs::path& dir,const Mark& logo) {
    // No live readings or window. The examples exercise the same drawing routine.
    const Sample examples[]={{41,69,99,67,231,94,23.1f,10.3f},
                             {100,125,100,124,1500,1000,256.0f,128.0f},{}};
    CLSID png{0x557cf406,0x1a04,0x11d3,{0x9a,0x73,0x00,0x00,0xf8,0x1e,0xf3,0x2e}};
    for (int size : {720,1080,1350,1440,1620,2160}) {
        float scale=size/1080.f;
        for (unsigned i=0;i<std::size(examples);++i) {
            Bitmap b(lroundf(modern.width*scale),lroundf(modern.height*scale),PixelFormat32bppPARGB);
            render(b,examples[i],logo);
            auto name=L"preview-"+std::to_wstring(size)+L"-"+std::to_wstring(i)+L".png";
            if (b.Save((dir/name).c_str(),&png)!=Ok) return 8;
        }
    }
    return logo.loaded()?0:14;
}


int sample(const fs::path& dir,const Mark& logo) {
    Sensors sensors; Sample r;
    FILE* f=nullptr;
    if (_wfopen_s(&f,(dir/L"test.csv").c_str(),L"w")) return 7;
    fprintf(f,"CPU_percent,CPU_degC,GPU_percent,GPU_degC,CPU_watts,GPU_watts,RAM_GiB\n");
    for (int i=0;i<10;++i) {
        if(i) Sleep(1000);
        Sample s=sensors.poll(); r=s;
        fprintf(f,"%d,%d,%d,%d,%d,%d,%.1f\n",s.cpu,s.cpuC,s.gpu,s.gpuC,s.cpuW,s.watts,s.ram);
    }
    fclose(f);
    // Exercise the same compositing path as the live companion without taking focus.
    HWND test=CreateWindowExW(WS_EX_LAYERED|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW|WS_EX_TRANSPARENT,
        L"STATIC",L"Sensor check",WS_POPUP,0,0,1,1,nullptr,nullptr,GetModuleHandleW(nullptr),nullptr);
    Surface surface;
    if (!test) return 11;
    for(float scale:{1.f,1.25f,1440.f/1080.f,1.5f,2.f}) {
        if (!surface.draw(test,{0,0},scale,r,logo)) return 12;
        RECT bounds{};
        if (!GetWindowRect(test,&bounds) || bounds.right-bounds.left!=lroundf(modern.width*scale)
             || bounds.bottom-bounds.top!=lroundf(modern.height*scale)) return 13;
    }
    DestroyWindow(test);
    return r.cpu>=0 && r.gpu>=0 && r.cpuC>0 && r.gpuC>0 ? 0 : 9;
}
int run(HINSTANCE instance,int argc,wchar_t** argv) {
    wchar_t path[32768]; const DWORD size=GetModuleFileNameW(nullptr,path,DWORD(std::size(path)));
    if(!size || size>=std::size(path)) return 1;
    const auto dir=fs::path(path).parent_path();
    Mark logo(instance);
    if(argc==2 && !wcscmp(argv[1],L"--preview")) return preview(dir,logo);
    if(argc==2 && !wcscmp(argv[1],L"--test")) return sample(dir,logo);
    if(argc!=3) return 1;
    const DWORD target=parsePid(argv[2]);
    if(!target) return 1;
    const auto runtime=expectedRuntime(dir);
    HANDLE game=nullptr;
    if (!wcscmp(argv[1],L"--attach")) game=openGame(target,runtime);
    if (!wcscmp(argv[1],L"--wait")) game=waitForGame(target,runtime);
    if (!game) return 2;
    // Use the compact numerical HUD for both an existing session and fresh launches.
    int rc=overlay(game,dir,instance,logo);
    CloseHandle(game);
    return rc;
}
int WINAPI wWinMain(HINSTANCE instance,HINSTANCE,LPWSTR,int) {
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    GdiplusStartupInput opts; ULONG_PTR token=0;
    if(GdiplusStartup(&token,&opts,nullptr)!=Ok) return 3;
    int argc=0,rc=1; auto argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    try { if(argv) rc=run(instance,argc,argv); } catch(...) {rc=10;}
    if(argv) LocalFree(argv);
    GdiplusShutdown(token);
    return rc;
}
