@echo off
setlocal
cd /d "%~dp0"
for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSROOT=%%i"
if not defined VSROOT exit /b 1
set "BUILD_ARCH=%~1"
if not defined BUILD_ARCH set "BUILD_ARCH=x64"
if /I "%BUILD_ARCH%"=="x86" (
  call "%VSROOT%\VC\Auxiliary\Build\vcvars32.bat" || exit /b 1
) else if /I "%BUILD_ARCH%"=="x64" (
  call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" || exit /b 1
) else (
  echo Unsupported architecture: %BUILD_ARCH%
  exit /b 2
)
cl /std:c++17 /EHsc /O2 /MT /W4 /utf-8 camera.cpp /Fe:camera.exe
if errorlevel 1 exit /b 1
cl /std:c++17 /EHsc /O2 /MT /W4 /utf-8 serials.cpp /Fe:serials.exe
if errorlevel 1 exit /b 1
cl /std:c++17 /EHsc /O2 /MT /W4 /utf-8 device.cpp /Fe:device.exe
if errorlevel 1 exit /b 1
cl /TC /std:c17 /O2 /MT /W4 /utf-8 inventory.c /Fe:inventory.exe
if errorlevel 1 exit /b 1
cl /TC /std:c17 /O2 /MT /W4 /utf-8 floppy.c /Fe:floppy.exe
exit /b %errorlevel%
