# CMakeLists.txt -- SmogCast (CCP-1) home-PC CUDA smoke test (Phase 2 set-up only).
#
# Target: NVIDIA GeForce RTX 5060 Ti 16 GB (compute capability 12.0, sm_120),
# native Windows with the MSVC host compiler and CUDA 12.8 or newer.
# Written on a machine without an NVIDIA GPU, so it has not been built yet;
# the first build happens on the home PC.
#
# From the repository root:
#   cmake -S cuda -B cuda/build
#   cmake --build cuda/build --config Release
#   mkdir results\gpu      (once; the program does not create folders)
#   cuda\build\Release\gpu_smoke.exe results\gpu\smoke_$env:COMPUTERNAME.txt
# (That last line is for PowerShell; in cmd write %COMPUTERNAME% instead.
#  With a single-configuration generator such as Ninja the program is
#  cuda/build/gpu_smoke.exe, and Release is already the default.)
# If CMake reports "No CUDA toolset found", the CUDA installer did not add its
# Visual Studio integration: run the CUDA installer again with that component
# ticked, or build with cuda/build.ps1, which needs no CMake.
cmake_minimum_required(VERSION 3.24)

# sm_120 only. Set before project() so CMake's first test compile uses it too.
if(NOT DEFINED CMAKE_CUDA_ARCHITECTURES)
  set(CMAKE_CUDA_ARCHITECTURES 120)
endif()

project(smogcast_gpu_setup LANGUAGES CXX CUDA)

# Release by default (single-configuration generators; Visual Studio picks the
# configuration at build time with --config Release).
get_property(smog_multi_config GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
if(NOT smog_multi_config AND NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()
if(smog_multi_config)
  message(STATUS "Multi-configuration generator: build with  cmake --build <dir> --config Release")
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CUDA_STANDARD 17)
set(CMAKE_CUDA_STANDARD_REQUIRED ON)

add_executable(gpu_smoke smoke_test.cu)
target_compile_options(gpu_smoke PRIVATE $<$<COMPILE_LANGUAGE:CUDA>:-lineinfo>)
