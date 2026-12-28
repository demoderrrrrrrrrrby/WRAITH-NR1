@echo off
setlocal EnableExtensions DisableDelayedExpansion
if /I not "%VSCMD_ARG_TGT_ARCH%"=="x64" (
  echo Use a Visual Studio x64 Native Tools Command Prompt.
  exit /b 2
)
set "SRC=%~dp0"
set "SDK=%SRC%sdk"
if defined VICEHOOK_SDK for %%I in ("%VICEHOOK_SDK%") do set "SDK=%%~fI"
if not "%~1"=="" set "SDK=%~f1"
set "OUT=%SRC%build"
if not "%~2"=="" set "OUT=%~f2"
if not exist "%OUT%" mkdir "%OUT%" || exit /b 1
pushd "%OUT%" || exit /b 1
set "FLAGS=/nologo /O2 /Gy /MT /W4 /WX /EHsc /std:c++20 /permissive- /utf-8 /DNOMINMAX /DWIN32_LEAN_AND_MEAN /guard:cf"
cl.exe %FLAGS% "%SRC%check.cpp" /link /OUT:check.exe /GUARD:CF /INCREMENTAL:NO || goto :failed
".\check.exe" || goto :failed
if /I "%~1"=="--test" (
  popd
  exit /b 0
)
if not exist "%SDK%\inc\natives.h" goto :missing
set "IMPORT=%SDK%\lib\ViceHook.lib"
if not exist "%IMPORT%" set "IMPORT=%SDK%\ViceHook.lib"
if not exist "%IMPORT%" (
  if not exist "%SDK%\ViceHook.def" goto :missing
  lib.exe /nologo /machine:x64 /def:"%SDK%\ViceHook.def" /out:ViceHook.lib || goto :failed
  set "IMPORT=%OUT%\ViceHook.lib"
)
cl.exe %FLAGS% /LD /external:I"%SDK%\inc" /external:W0 "%SRC%room.cpp" "%IMPORT%" ^
  /link /OUT:WraithRoom.asi /GUARD:CF /DYNAMICBASE /NXCOMPAT /OPT:REF /OPT:ICF /INCREMENTAL:NO || goto :failed
popd
echo Built "%OUT%\WraithRoom.asi"
exit /b 0

:missing
echo Supply the ViceHook SDK with inc\natives.h and an import library or ViceHook.def.
echo Usage: Build-Room.cmd [SdkFolder or --test] [OutputFolder]
popd
exit /b 2

:failed
popd
exit /b 1
