<#
build.ps1 - build the SmogCast GPU smoke test with nvcc directly (no CMake needed),
and run it if asked.

Target: NVIDIA GeForce RTX 5060 Ti 16 GB (compute capability 12.0, sm_120) on native
Windows with the MSVC host compiler. Written on a laptop without an NVIDIA GPU, so it
has not been run yet; the first build happens on the home PC.

Usage, from the repository root (Windows PowerShell 5.1 or PowerShell 7):
    powershell -ExecutionPolicy Bypass -File cuda\build.ps1
        builds cuda\build\gpu_smoke.exe
    powershell -ExecutionPolicy Bypass -File cuda\build.ps1 -Run
        builds it, runs it, and writes its output to results\gpu\smoke_<computer>.txt
    powershell -ExecutionPolicy Bypass -File cuda\build.ps1 -Arch sm_89
        builds for another GPU (sm_89 is the RTX 40 series), for testing only

If cl.exe is not on PATH, the script finds Visual Studio with vswhere.exe and loads its
vcvars64.bat into this PowerShell process first, so a plain terminal is enough.
Exit code: 0 on success; 1 if a tool is missing; nvcc's exit code if the build fails;
with -Run, the smoke test's exit code (0 passed, 1 wrong result, 2 CUDA error).
#>
[CmdletBinding()]
param(
    [switch]$Run,
    [ValidatePattern('^sm_[0-9]+[a-z]?$')]
    [string]$Arch = 'sm_120'
)

$ErrorActionPreference = 'Continue'
$src    = Join-Path $PSScriptRoot 'smoke_test.cu'
$outDir = Join-Path $PSScriptRoot 'build'
$exe    = Join-Path $outDir 'gpu_smoke.exe'
$repo   = Split-Path -Parent $PSScriptRoot

function Exit-Build {
    param([string]$Message, [int]$Code = 1)
    Write-Host ('build.ps1: ' + $Message) -ForegroundColor Red
    Write-Host 'For a full check of the tools, run: powershell -ExecutionPolicy Bypass -File cuda\check_env.ps1'
    exit $Code
}

function Get-PathVersion {
    param([string]$Text)
    if ($Text -match '(\d+)\.(\d+)') { return [version]('{0}.{1}' -f $Matches[1], $Matches[2]) }
    return [version]'0.0'
}

function Find-Nvcc {
    $cmd = Get-Command -Name 'nvcc.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Path }
    $candidates = @()
    if ($env:CUDA_PATH) { $candidates += (Join-Path $env:CUDA_PATH 'bin\nvcc.exe') }
    $candidates += @(Get-Item -Path "$env:ProgramFiles\NVIDIA GPU Computing Toolkit\CUDA\v*\bin\nvcc.exe" -ErrorAction SilentlyContinue |
        Sort-Object -Property @{ Expression = { Get-PathVersion $_.FullName } } -Descending |
        ForEach-Object { $_.FullName })
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c) { return $c }
    }
    return $null
}

function Import-VcVars {
    param([string]$BatchFile)
    # cmd /s strips the outer quotes, so the line it runs is:  "...\vcvars64.bat" >nul 2>&1 && set
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $env:ComSpec
    $psi.Arguments = '/s /c ""' + $BatchFile + '" >nul 2>&1 && set"'
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.CreateNoWindow = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $text = $p.StandardOutput.ReadToEnd()
    $p.WaitForExit()
    if ($p.ExitCode -ne 0) { return $false }
    foreach ($line in ($text -split "`r?`n")) {
        $eq = $line.IndexOf('=')
        if ($eq -gt 0) {
            [Environment]::SetEnvironmentVariable($line.Substring(0, $eq), $line.Substring($eq + 1), 'Process')
        }
    }
    return $true
}

# ---- 1. nvcc -------------------------------------------------------------------
$nvcc = Find-Nvcc
if (-not $nvcc) {
    Exit-Build 'nvcc not found. Install the CUDA Toolkit (12.8 or newer for sm_120; current release 13.5) from https://developer.nvidia.com/cuda-downloads and open a new terminal.'
}
$verText = (& $nvcc --version | Out-String)
$nvccVer = [version]'0.0'
if ($verText -match 'release (\d+)\.(\d+)') { $nvccVer = [version]('{0}.{1}' -f $Matches[1], $Matches[2]) }
Write-Host ('nvcc: CUDA {0} at {1}' -f $nvccVer, $nvcc)
if ($Arch -eq 'sm_120' -and $nvccVer -lt [version]'12.8') {
    Exit-Build ('CUDA {0} cannot build for sm_120. Install CUDA 12.8 or newer (current release 13.5).' -f $nvccVer)
}

# ---- 2. MSVC host compiler -----------------------------------------------------------
if (-not (Get-Command -Name 'cl.exe' -CommandType Application -ErrorAction SilentlyContinue)) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) {
        Exit-Build 'cl.exe is not on PATH and no Visual Studio was found. Install "Build Tools for Visual Studio 2022" (or 2026) with the workload "Desktop development with C++": https://visualstudio.microsoft.com/downloads/'
    }
    $vsArgs = @('-latest', '-products', '*', '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath')
    if ($nvccVer -lt [version]'13.2') {
        $vsArgs += @('-version', '[16.0,18.0)')    # Visual Studio 2026 needs CUDA 13.2 or newer
    }
    $vsPath = & $vswhere @vsArgs | Select-Object -First 1
    if (-not $vsPath) {
        Exit-Build ('no Visual Studio with the C++ x64 tools that CUDA {0} supports. Open "Visual Studio Installer", Modify, and tick "Desktop development with C++" (Visual Studio 2022; 2026 only with CUDA 13.2 or newer).' -f $nvccVer)
    }
    $vcvars = Join-Path $vsPath 'VC\Auxiliary\Build\vcvars64.bat'
    if (-not (Test-Path -LiteralPath $vcvars)) { Exit-Build ('vcvars64.bat not found under {0}.' -f $vsPath) }
    Write-Host ('MSVC: loading {0}' -f $vcvars)
    if (-not (Import-VcVars $vcvars)) { Exit-Build 'vcvars64.bat failed.' }
    if (-not (Get-Command -Name 'cl.exe' -CommandType Application -ErrorAction SilentlyContinue)) {
        Exit-Build 'vcvars64.bat ran, but cl.exe is still not on PATH.'
    }
}
$cl = (Get-Command -Name 'cl.exe' -CommandType Application | Select-Object -First 1).Path
Write-Host ('MSVC: {0}' -f $cl)

# ---- 3. build -------------------------------------------------------------------------
if (-not (Test-Path -LiteralPath $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }
$nvccArgs = @('-O3', "-arch=$Arch", '-std=c++17', '-lineinfo', '-Xcompiler', '/EHsc,/W3', '-o', $exe, $src)
Write-Host ('nvcc ' + ($nvccArgs -join ' '))
& $nvcc @nvccArgs
$code = $LASTEXITCODE
if ($code -ne 0) { Exit-Build ('nvcc failed with exit code {0}.' -f $code) $code }
Write-Host ('built {0}' -f $exe) -ForegroundColor Green

# ---- 4. run, if asked -------------------------------------------------------------
if ($Run) {
    $resDir = Join-Path $repo 'results\gpu'
    if (-not (Test-Path -LiteralPath $resDir)) { New-Item -ItemType Directory -Path $resDir | Out-Null }
    $computer = [string]$env:COMPUTERNAME
    if (-not $computer) { $computer = 'unknown' }
    $computer = $computer -replace '[^A-Za-z0-9_-]', '_'
    $resFile = Join-Path $resDir ('smoke_{0}.txt' -f $computer)
    Write-Host ''
    & $exe $resFile
    $code = $LASTEXITCODE
    Write-Host ''
    Write-Host ('output saved to {0}' -f $resFile)
    if ($code -eq 0) { Write-Host 'gpu_smoke: PASSED (exit code 0)' -ForegroundColor Green }
    else { Write-Host ('gpu_smoke: FAILED (exit code {0})' -f $code) -ForegroundColor Red }
    exit $code
}
exit 0
