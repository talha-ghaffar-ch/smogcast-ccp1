@echo off
rem nvcc.bat -- runs nvcc on Windows with Microsoft's C++ compiler on the PATH.
rem nvcc accepts no other compiler on Windows. The Makefile calls this file.
setlocal
if defined CUDA_PATH (set "NVCC=%CUDA_PATH%\bin\nvcc.exe") else set "NVCC=nvcc.exe"
"%NVCC%" --version >nul 2>nul || (
    echo nvcc was not found. Install the CUDA Toolkit, or build without the GPU version: mingw32-make cpu
    exit /b 1
)
rem vswhere is a part of the Visual Studio installer; it finds every edition of Visual Studio 2022.
set "VS="
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -version [17.0^,18.0^) -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2^>nul`) do set "VS=%%i"
if not defined VS (
    echo Visual Studio 2022 with "Desktop development with C++" was not found; nvcc needs it.
    exit /b 1
)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul 2>nul || exit /b 1
"%NVCC%" %*
