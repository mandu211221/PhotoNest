# PhotoNest v1.4.1 스모크 테스트 3종: 소스 트리 · 설치판(무인 설치→실행→제거) · 포터블
$ErrorActionPreference = "Continue"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$photos = Join-Path $root "test_lib\photos"
$env:PHOTONEST_SMOKE_PHOTOS = $photos
$env:PHOTONEST_SMOKE_EXPECT = "30"
$env:PYTHONIOENCODING = "utf-8"
Set-Location $root

function Show-Result([string]$name, [string]$jsonPath) {
    if (Test-Path $jsonPath) {
        $j = Get-Content $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
        "{0} SMOKE ok={1} seconds={2} version={3} mode={4} data={5}" -f $name, $j.ok, $j.seconds, $j.info.version, $j.info.data_mode, $j.info.data_dir
        if (-not $j.ok) {
            "  FAILED CHECKS:"
            foreach ($k in $j.checks.PSObject.Properties.Name) {
                if (-not $j.checks.$k.ok) { "    - $k : $($j.checks.$k.extra | ConvertTo-Json -Compress -Depth 3)" }
            }
            "  ERRORS:"
            $j.errors | ForEach-Object { "    $_" }
        }
    } else {
        "{0} SMOKE result.json MISSING" -f $name
    }
}

# ── 1. 소스 트리 ──
"== 1/3 소스 트리 스모크 =="
$srcData = Join-Path $root "test_lib\smoke_src141_data"
if (Test-Path $srcData) { Remove-Item $srcData -Recurse -Force }
$env:PHOTONEST_DATA_DIR = $srcData
$srcOut = Join-Path $root "test_lib\smoke_src_141"
if (Test-Path $srcOut) { Remove-Item $srcOut -Recurse -Force }
cmd /c ".venv\Scripts\python.exe -u app.py --smoke-test `"$srcOut`" > test_lib\smoke_src_141.log 2>&1"
"SRC EXIT=$LASTEXITCODE"
Remove-Item Env:PHOTONEST_DATA_DIR -EA SilentlyContinue
Show-Result "SRC" (Join-Path $srcOut "result.json")

# ── 2. 설치판: 무인 설치 → 스모크 → 제거(데이터 폴더 유지 확인) ──
"== 2/3 설치판 스모크 =="
$instDir = Join-Path $env:LOCALAPPDATA "Programs\PhotoNest"
$dataDir = Join-Path $env:LOCALAPPDATA "PhotoNest"
if (Test-Path $dataDir) { Remove-Item $dataDir -Recurse -Force }
if (Test-Path $instDir) { Remove-Item $instDir -Recurse -Force }
Start-Process (Join-Path $root "dist\PhotoNest-Setup-1.4.1.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait
"INSTALL EXE EXISTS: $(Test-Path (Join-Path $instDir 'PhotoNest.exe'))"
$instOut = Join-Path $root "test_lib\smoke_inst_141"
if (Test-Path $instOut) { Remove-Item $instOut -Recurse -Force }
$p = Start-Process (Join-Path $instDir "PhotoNest.exe") -ArgumentList "--smoke-test", $instOut -PassThru -Wait
"INST SMOKE EXIT=$($p.ExitCode)"
Show-Result "INST" (Join-Path $instOut "result.json")
$unins = Get-ChildItem $instDir -Filter "unins*.exe" -EA SilentlyContinue | Select-Object -First 1
if ($unins) {
    Start-Process $unins.FullName -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES" -Wait
    "UNINSTALL DONE, install dir exists: $(Test-Path (Join-Path $instDir 'PhotoNest.exe'))"
    "DATA DIR PRESERVED: $(Test-Path $dataDir)"
} else {
    "UNINSTALLER NOT FOUND"
}

# ── 3. 포터블: zip 해제 → 스모크 ──
"== 3/3 포터블 스모크 =="
$portRoot = Join-Path $root "test_lib\port12"
if (Test-Path $portRoot) { Remove-Item $portRoot -Recurse -Force }
# Expand-Archive는 대형 zip에서 실패할 수 있어 .NET ZipFile API로 직접 푼다
[System.IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $root "dist\PhotoNest-Portable-1.4.1-win64.zip"), $portRoot)
$portExe = Join-Path $portRoot "PhotoNest\PhotoNest.exe"
"PORT EXE EXISTS: $(Test-Path $portExe) / FLAG EXISTS: $(Test-Path (Join-Path $portRoot 'PhotoNest\portable.flag'))"
$portOut = Join-Path $root "test_lib\smoke_port_141"
if (Test-Path $portOut) { Remove-Item $portOut -Recurse -Force }
$p = Start-Process $portExe -ArgumentList "--smoke-test", $portOut -PassThru -Wait
"PORT SMOKE EXIT=$($p.ExitCode)"
Show-Result "PORT" (Join-Path $portOut "result.json")

"ALL DONE"