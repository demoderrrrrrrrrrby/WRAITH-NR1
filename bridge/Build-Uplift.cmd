@echo off
setlocal EnableExtensions DisableDelayedExpansion
if "%~1"=="" (
  echo Usage: Build-Uplift.cmd SourceRoot [NgxInclude] [VulkanInclude] [OutputFolder]
  exit /b 2
)
if /I not "%VSCMD_ARG_TGT_ARCH%"=="x64" (
  echo Use a Visual Studio x64 native tools command prompt.
  exit /b 2
)
set "SRC=%~f1"
set "NGX=%~f2"
set "VK=%~f3"
set "OUT=%~f4"
if "%~2"=="" set "NGX=%SRC%\third_party\_deps\dlss\include"
if "%~3"=="" set "VK=%SRC%\third_party\_deps\vulkan\include"
if "%~4"=="" set "OUT=%CD%\build-wraith-nr"
if not defined DXC set "DXC=dxc.exe"
findstr /c:"direct_motion_only" "%SRC%\src\sources\nr_pipeline.hpp" >nul || (
  echo Apply uplift.patch to the indicated source tree first.
  exit /b 2
)
if not exist "%OUT%" mkdir "%OUT%" || exit /b 1
pushd "%OUT%" || exit /b 1
set "S=%SRC%\src"
for %%F in (encode_cs decode_cs motion_cs look_pyramid_cs look_stabilize_cs look_shape_cs resolve_cs meter_cs faces_cs) do (
  call :shader %%F cs_6_0 %%F || goto :failed
)
call :shader decode_vs vs_6_0 decode_vs || goto :failed
call :shader decode_ps ps_6_0 decode_ps || goto :failed
call :shader decode_inplace_cs cs_6_0 decode_cs "-DUPLIFT_VK_SOURCE_STORAGE=1" || goto :failed

cl.exe /nologo /LD /MD /MP3 /std:c++20 /utf-8 /permissive- /Zc:__cplusplus /W4 /EHsc /O2 /Gy /DNDEBUG ^
  /DNOMINMAX /DWIN32_LEAN_AND_MEAN /DUNICODE /D_UNICODE /DVK_NO_PROTOTYPES ^
  /DUPLIFT_NR_MIN_SHORT_SIDE=360 /DUPLIFT_NR_MIN_LONG_SIDE=640 ^
  /I"%S%" /I"%NGX%" /I"%VK%" /I"%OUT%" ^
  "%~dp0native.cpp" "%S%\nr\log.cpp" "%S%\nr\timeline.cpp" "%S%\nr\budget.cpp" "%S%\nr\session.cpp" ^
  "%S%\look\look_math.cpp" "%S%\color\encoding.cpp" "%S%\color\reference.cpp" "%S%\color\color_pipeline.cpp" ^
  "%S%\sources\work_size.cpp" "%S%\sources\nr_pipeline.cpp" "%S%\sources\look_plan.cpp" "%S%\sources\auto_exposure.cpp" ^
  /link /OUT:WraithNR.dll /IMPLIB:WraithNR.lib /INCREMENTAL:NO /OPT:REF /OPT:ICF d3d12.lib dxgi.lib || goto :failed
popd
echo Built "%OUT%\WraithNR.dll"
exit /b 0

:shader
"%DXC%" -nologo -HV 2021 -T %2 -E main -O3 -WX %~4 -Fh "%1.h" -Vn "g_%1" "%SRC%\shaders\%3.hlsl"
exit /b %errorlevel%

:failed
popd
exit /b 1
