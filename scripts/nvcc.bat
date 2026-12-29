@echo off
rem nvcc.bat -- start NVIDIA's compiler on Windows. nvcc needs Microsoft's C++
rem compiler (cl.exe); vcvars64.bat is Microsoft's own script that puts it on the PATH.
call "%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul 2>nul
"%CUDA_PATH%\bin\nvcc.exe" %*
