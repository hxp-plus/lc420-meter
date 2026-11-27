# build.ps1 — 编译 lc420_temp.dll（AMD RMSDK 温度封装，需 VS Build Tools）
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$env:AMDRMSDKPATH = "C:\Program Files\AMD\RyzenMasterSDK"

# 定位 vcvars64
$candidates = @(
  "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat",
  "C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat",
  "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat",
  "C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat",
  "C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"
)
$vcvars = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $vcvars) { throw "找不到 VS Build Tools（vcvars64.bat）。请先安装：winget install Microsoft.VisualStudio.2022.BuildTools" }

$outDir = Join-Path $root "bin"
New-Item -ItemType Directory -Force $outDir | Out-Null

$cl = Join-Path $root "build_cl.bat"
@"
@echo off
call "$vcvars" >nul || exit /b 1
cl /nologo /O2 /LD /std:c++17 /EHsc /utf-8 ^
   /I "%AMDRMSDKPATH%\include" ^
   "$root\src\lc420_temp.cpp" ^
   /Fe:"$outDir\lc420_temp.dll" ^
   /link /LIBPATH:"%AMDRMSDKPATH%\lib" Platform.lib Device.lib
if %errorlevel% neq 0 exit /b 1
copy /y "%AMDRMSDKPATH%\bin\Platform.dll" "$outDir\" >nul
copy /y "%AMDRMSDKPATH%\bin\Device.dll" "$outDir\" >nul
"@ | Set-Content -Encoding ascii $cl

cmd /c $cl
if ($LASTEXITCODE -ne 0) { throw "编译失败" }
Remove-Item $cl -ErrorAction SilentlyContinue
Write-Host "OK -> $outDir\lc420_temp.dll" -ForegroundColor Green
