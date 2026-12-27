# Windows x64. Requires Visual Studio C++ Build Tools and the Windows 10 or 11 SDK.
# This script only compiles the companion. It never launches a window or a game.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$base=$PSScriptRoot
$vswhere=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (!(Test-Path -LiteralPath $vswhere)) {throw 'Install Visual Studio C++ Build Tools first.'}
$vs=& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if(!$vs) {throw 'No installed x64 C++ tools were found.'}
$msvc=Get-ChildItem -LiteralPath (Join-Path $vs 'VC\Tools\MSVC') -Directory |
    Where-Object {Test-Path -LiteralPath (Join-Path $_.FullName 'bin\Hostx64\x64\cl.exe')} |
    Sort-Object {[version]$_.Name} -Descending | Select-Object -First 1 -ExpandProperty FullName
$sdk=Get-ItemPropertyValue -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows Kits\Installed Roots' -Name KitsRoot10
$ver=Get-ChildItem -LiteralPath (Join-Path $sdk 'Include') -Directory |
    Where-Object {($_.Name -match '^10\.0\.\d+\.\d+$') -and (Test-Path -LiteralPath (Join-Path $sdk "bin\$($_.Name)\x64\rc.exe")) -and (Test-Path -LiteralPath "$($_.FullName)\um\Windows.h")} |
    Sort-Object {[version]$_.Name} -Descending | Select-Object -First 1 -ExpandProperty Name
if(!$msvc -or !$ver){throw 'The x64 C++ compiler and a Windows SDK are required.'}
$cl=Join-Path $msvc 'bin\Hostx64\x64\cl.exe'
$rc=Join-Path $sdk "bin\$ver\x64\rc.exe"
$src='WraithSensors.cpp'
$resource='WraithSensors.rc'
$exe='WraithSensors-nr1.exe'
$includes=@("$msvc\include","$sdk\Include\$ver\ucrt","$sdk\Include\$ver\shared","$sdk\Include\$ver\um","$sdk\Include\$ver\winrt")
$libs=@("$msvc\lib\x64","$sdk\Lib\$ver\ucrt\x64","$sdk\Lib\$ver\um\x64")
$oldTemp=$env:TEMP
$oldTmp=$env:TMP
Push-Location -LiteralPath $base
try {
    foreach($file in $src,$resource,'WRAITH.png'){
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) {throw "Missing $file"}
    }
    $env:TEMP=Join-Path $base 'obj'
    $env:TMP=$env:TEMP
    [void][IO.Directory]::CreateDirectory($env:TEMP)
    $rcArgs=@('/nologo','/fo','obj\WraithSensors.res')
    foreach($p in $includes){$rcArgs+=@('/i',$p)}
    & $rc @rcArgs $resource
    if ($LASTEXITCODE) {throw 'Resource compiler failed.'}
    $clArgs=@('/nologo','/std:c++20','/O2','/W4','/EHsc','/guard:cf','/DUNICODE','/D_UNICODE','/utf-8','/MT',('/Fe'+$exe),'/Foobj\WraithSensors.obj')
    foreach($p in $includes){$clArgs+='/I'+$p}
    $clArgs+=@($src,'obj\WraithSensors.res','/link','/SUBSYSTEM:WINDOWS','/DYNAMICBASE','/guard:cf','/NXCOMPAT','/INCREMENTAL:NO')
    foreach($p in $libs){$clArgs+='/LIBPATH:'+$p}
    $clArgs+=@('user32.lib','gdi32.lib','gdiplus.lib','shell32.lib','shlwapi.lib','kernel32.lib','ole32.lib')
    & $cl @clArgs
    if ($LASTEXITCODE) {throw 'C++ build failed.'}
    $result=[ordered]@{
        Executable=$exe
        SHA256=(Get-FileHash -LiteralPath $exe).Hash
        SourceSHA256=(Get-FileHash -LiteralPath $src).Hash
        ResourceSHA256=(Get-FileHash -LiteralPath $resource).Hash
        LogoSHA256=(Get-FileHash -LiteralPath 'WRAITH.png').Hash
        SDK=$ver
        ExecutedDuringBuild=$false
    }
    $result |ConvertTo-Json |Set-Content -LiteralPath 'build-result.json' -Encoding utf8
    [pscustomobject]$result
} finally {
    $env:TEMP=$oldTemp
    $env:TMP=$oldTmp
    Pop-Location
}
