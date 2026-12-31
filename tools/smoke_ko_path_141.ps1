# 한글 경로 포터블 스모크: zip을 한글 폴더에 풀고 exe를 그 경로에서 실행
$ErrorActionPreference = "Continue"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$env:PYTHONIOENCODING = "utf-8"
$env:PHOTONEST_SMOKE_PHOTOS = Join-Path $root "test_lib\photos"
$env:PHOTONEST_SMOKE_EXPECT = "30"
$koRoot = Join-Path $root "test_lib\포터한글테스트"
if (Test-Path $koRoot) { Remove-Item $koRoot -Recurse -Force }
[System.IO.Compression.ZipFile]::ExtractToDirectory(
    (Join-Path $root "dist\PhotoNest-Portable-1.4.1-win64.zip"), $koRoot)
$portExe = Join-Path $koRoot "PhotoNest\PhotoNest.exe"
"KO EXE EXISTS: $(Test-Path $portExe)"
$koOut = Join-Path $root "test_lib\smoke_ko_141"
if (Test-Path $koOut) { Remove-Item $koOut -Recurse -Force }
$p = Start-Process $portExe -ArgumentList "--smoke-test", $koOut -PassThru -Wait
"KO SMOKE EXIT=$($p.ExitCode)"
if (Test-Path (Join-Path $koOut "result.json")) {
    $j = Get-Content (Join-Path $koOut "result.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    "KO SMOKE ok=$($j.ok) version=$($j.info.version) mode=$($j.info.data_mode)"
    if (-not $j.ok) {
        foreach ($k in $j.checks.PSObject.Properties.Name) {
            if (-not $j.checks.$k.ok) { "  FAILED: $k" }
        }
        $j.errors | ForEach-Object { "  ERR: $_" }
    }
} else {
    "KO result.json MISSING"
}
Remove-Item $koRoot -Recurse -Force -EA SilentlyContinue
"KO_DONE"