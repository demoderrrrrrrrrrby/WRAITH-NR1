# Build the 18 D3D12 helpers for a patched Native 18 source checkout.
# Use a disposable checkout. A failed build leaves its scratch directory for inspection.
[CmdletBinding()]
param(
    [string]$SourceRoot = '.',
    [string]$Dxc = 'dxc.exe',
    [switch]$CheckReference
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$compiler = (Get-Command -Name $Dxc -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$source = (Resolve-Path -LiteralPath $SourceRoot).ProviderPath
$shaderDir = Join-Path $source 'crates/hustler-pc/shaders'
foreach ($name in 'guides.hlsl','spark.hlsli','pane.hlsli','undercover.hlsli','iris.hlsli','fsr_sun.hlsl','fsr_continuity.hlsli','fsr_previous.hlsli','fsr_material.hlsl','rays.hlsl','screen.hlsl','grade.hlsl','sharpen.hlsl') {
    if (!(Test-Path -LiteralPath (Join-Path $shaderDir $name) -PathType Leaf)) {
        throw "Missing $name in the patched shader sources."
    }
}
# These SHA-256 values describe the reference helper files on the development
# system. Comparing them is optional because different DXC versions can differ.
$expected = [ordered]@{
    'fsr_sun_trace.dxil' = 'BDA8E781F54B8ADD98458D21534561CC2A6C1325804CD9ED5CCE9548F52DFEE6'
    'fsr_sun.dxil' = 'DA79299643C73B5820ACEE38F21020330EA629A3A90A9332A6DE164E3CCA2957'
    'fsr_material.dxil' = '558BEAAD0700CEA0A9E8B0F7878CD3194467C89994169F738488A36D40F2A335'
    'guides.dxil' = '11D60CBA05E4DDC8B7525F3A69C7E1A163899E7C24239FDDD3EDBE17BC5451CF'
    'guides_room.dxil' = '14C8DFB77F01DE0C8EEF2E25EEB3F6C5FB1E6C9473AB5F60E37CC023FB88D72A'
    'guides_exterior.dxil' = '9B30E5F8936B06132F9D5180D163876BD6358B5F3A48BA9BC265BADAFF2DFD30'
    'rays_positions.dxil' = '5BD0364005C4A81F479FDB98AE7260AB3263C473FBD6AE4D78B84194F3F850DF'
    'screen_texel.dxil' = '0B4E64D7B432F2C9BEC89262537AB144E090F8878B96FD00F0AD57A649811E97'
    'screen_scaled.dxil' = '80D97A65E77CC1044ECE9DF40D3DC69AC67101C0A16EDA17D2CF84567F294BAF'
    'screen_pane.dxil' = '47A3C72A6D7EB3DC39E069C3315D41BB8EAE6A063A34EB69B9D7E4CF5DFC3F7C'
    'screen_part.dxil' = '260B150F5699870F238FE9A8274F655B995D1BF243C53984ED042191817E3B18'
    'screen_texel_graded.dxil' = '325C1B4D97EE57DFC27B6A0CF339AE5A98865F19C4084FCABA146052A80BC470'
    'screen_texel_renodrt.dxil' = '76E41F3ECBFFA9D04530C495D329048FE9D2A8B3CCF37745A95B8D5EC43F369D'
    'screen_texel_psychov.dxil' = '8016A6F86F6EE3460ADF0AF9B4A1DC82A98A034495E380F39C1319BD68DB8861'
    'screen_scaled_graded.dxil' = 'A3A2E21F6C7BFFE2E90B896013D282EC8E8160BF1D3F1B84D4C307348FE35175'
    'screen_scaled_renodrt.dxil' = '8A4CA72F3860B6B4B566C1B3A68D4512FD7F56E3BF55122437FA11403194AED6'
    'screen_scaled_psychov.dxil' = 'A01EA72A6C1026C3D705237A242B7C2EA8151412F050F9581B3B665EEF3C37EA'
    'sharpen.dxil' = 'ED6D4A84C8958D66F078B3B2876EA8D7F3B45E12CC2E9203FBD1CBD5E03EFF87'
}
$stage = Join-Path $source ('target/wraith-shaders-' + [guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $stage -Force)
$seen = @{}
function Invoke-WraithHelperDxc {
    $commandArgs = @($args)
    $i = [array]::IndexOf($commandArgs, '-Fo')
    if ($i -lt 0 -or $i + 1 -ge $commandArgs.Count) { throw 'Missing output name.' }
    $name = [string]$commandArgs[$i + 1]
    if (!$expected.Contains($name) -or $seen.ContainsKey($name)) { throw "Unexpected helper $name" }
    $output = Join-Path $stage $name
    $commandArgs[$i + 1] = $output
    & $compiler @commandArgs
    if ($LASTEXITCODE -ne 0) { throw "DXC failed for $name" }
    $bytes = [IO.File]::ReadAllBytes($output)
    if ($bytes.Length -lt 32 -or [Text.Encoding]::ASCII.GetString($bytes, 0, 4) -ne 'DXBC') {
        throw "Missing DXIL container for $name"
    }
    $digest = (Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash
    if ($CheckReference -and $digest -ne $expected[$name]) { throw "Different reference digest for $name" }
    $seen[$name] = $digest
}
Push-Location -LiteralPath $shaderDir
try {
    Invoke-WraithHelperDxc -T cs_6_0 -E guides -Fo guides.dxil guides.hlsl
    Invoke-WraithHelperDxc -T cs_6_0 -E guides -D WRAITH_ROOM=1 -Fo guides_room.dxil guides.hlsl
    Invoke-WraithHelperDxc -T cs_6_0 -E guides -D WRAITH_ROOM=1 -D WRAITH_FULL_EXTERIOR=1 -Fo guides_exterior.dxil guides.hlsl
    Invoke-WraithHelperDxc -T cs_6_6 -E positions -Fo rays_positions.dxil rays.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E texel -Qstrip_reflect -Fo screen_texel.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E scaled -Qstrip_reflect -Fo screen_scaled.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E pane -Qstrip_reflect -Fo screen_pane.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E part -Qstrip_reflect -validator-version 1.8 -Fo screen_part.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E texel -D MAPPER=0 -Qstrip_reflect -validator-version 1.8 -Fo screen_texel_graded.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E texel -D MAPPER=1 -Qstrip_reflect -validator-version 1.8 -Fo screen_texel_renodrt.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E texel -D MAPPER=2 -Qstrip_reflect -validator-version 1.8 -Fo screen_texel_psychov.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E scaled -D MAPPER=0 -Qstrip_reflect -validator-version 1.8 -Fo screen_scaled_graded.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E scaled -D MAPPER=1 -Qstrip_reflect -validator-version 1.8 -Fo screen_scaled_renodrt.dxil screen.hlsl
    Invoke-WraithHelperDxc -T ps_6_6 -E scaled -D MAPPER=2 -Qstrip_reflect -validator-version 1.8 -Fo screen_scaled_psychov.dxil screen.hlsl
    Invoke-WraithHelperDxc -T cs_6_0 -E sharpen -Fo sharpen.dxil sharpen.hlsl
    Invoke-WraithHelperDxc -T cs_6_0 -E fsr_material -WX -O3 -Fo fsr_material.dxil fsr_material.hlsl
    Invoke-WraithHelperDxc -T cs_6_0 -E fsr_material -WX -O3 -Fo fsr_sun.dxil fsr_sun.hlsl
    Invoke-WraithHelperDxc -T cs_6_0 -E fsr_material -WX -O3 -D WRAITH_FSR_TRACE=1 -Fo fsr_sun_trace.dxil fsr_sun.hlsl
    if ($seen.Count -ne $expected.Count) { throw 'The helper set is incomplete.' }
    foreach ($name in $expected.Keys) {
        $output = Join-Path $shaderDir $name
        Copy-Item -LiteralPath (Join-Path $stage $name) -Destination $output -Force
        if ((Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash -ne $seen[$name]) {
            throw "Copy check failed for $name"
        }
    }
    Write-Output "Scratch directory $stage contains the compiled shader set."
    Write-Output "Verified $($seen.Count) shader outputs in the checkout."
} finally {
    Pop-Location
}
