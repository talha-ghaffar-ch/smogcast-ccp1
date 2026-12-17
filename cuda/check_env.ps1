<#
check_env.ps1 - SmogCast (CCP-1) home-PC CUDA toolchain check (Phase 2 set-up only).

Target: NVIDIA GeForce RTX 5060 Ti 16 GB (Blackwell GB206, compute capability 12.0,
sm_120) on native Windows 10 or 11, no WSL. Written on a laptop without an NVIDIA
GPU, so nothing in cuda\ has been compiled yet; the first compile happens on the
home PC.

Usage, from the repository root (Windows PowerShell 5.1 or PowerShell 7):
    powershell -ExecutionPolicy Bypass -File cuda\check_env.ps1
It prints PASS, WARN, FAIL or INFO for each item, and the fix for each problem.
FAIL means the smoke test cannot be built or run (GPU and driver, CUDA, MSVC).
WARN means it works, but not as planned (CMake, Python, Git, PCIe link, ...).
Exit code: 0 if nothing failed, 1 if anything failed.

------------------------------------------------------------------------------
INSTALL STEPS FOR THE HOME PC (in this order)
------------------------------------------------------------------------------
1. NVIDIA driver, first.
   https://www.nvidia.com/Download/index.aspx -> GeForce -> GeForce RTX 50 Series
   -> GeForce RTX 5060 Ti -> Windows 11 -> Game Ready or Studio driver (either).
   The NVIDIA App can install it too. The CUDA 13 installers for Windows no
   longer contain a driver, so this step is not optional. CUDA 13.x needs driver
   580 or newer, and CUDA 13.5 belongs to the R620 branch: take the newest driver.
   Reboot, then check in a terminal:   nvidia-smi
   It should list "NVIDIA GeForce RTX 5060 Ti" and "CUDA Version: 13.x".

2. Visual Studio Build Tools (the host C++ compiler, cl.exe). Install it BEFORE
   the CUDA Toolkit, so that the CUDA installer can add its Visual Studio
   integration (the CMake Visual Studio generator needs it).
   https://visualstudio.microsoft.com/downloads/ -> "Tools for Visual Studio"
   -> "Build Tools for Visual Studio 2022" (or 2026). In the installer tick the
   workload "Desktop development with C++" and keep its default components
   (the MSVC x64 compiler and a Windows SDK). Visual Studio Community with the
   same workload works as well.
   CUDA 13.5 supports Visual Studio 2026 (18.x), 2022 (17.x) and 2019 (16.x);
   Visual Studio 2026 needs CUDA 13.2 or newer. Command-line alternative (2022):
     winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--passive --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"

3. CUDA Toolkit.
   https://developer.nvidia.com/cuda-downloads -> Windows -> x86_64 -> 11
   -> exe (local). Current release: CUDA 13.5 (November 2026). The RTX 5060 Ti
   (sm_120) needs CUDA 12.8 or newer. Keep the default components, including
   "Visual Studio Integration". Afterwards open a NEW terminal, so that PATH and
   CUDA_PATH are picked up, and check:   nvcc --version

4. CMake (optional: cuda\build.ps1 builds without it).
   https://cmake.org/download/ -> Windows x64 Installer, and let it add CMake
   to the PATH. Or:   winget install --id Kitware.CMake -e
   cuda\CMakeLists.txt needs CMake 3.24 or newer; the Visual Studio 2026
   generator needs CMake 4.2 or newer.

5. Python 3 and Git (the rest of the repository uses them):
   https://www.python.org/downloads/windows/  (tick "Add python.exe to PATH")
   https://git-scm.com/download/win

6. Check everything:
     powershell -ExecutionPolicy Bypass -File cuda\check_env.ps1

7. Build and run the smoke test, from the repository root:
   a) without CMake (also saves the output to results\gpu\smoke_<computer>.txt):
        powershell -ExecutionPolicy Bypass -File cuda\build.ps1 -Run
   b) with CMake (Visual Studio generator):
        cmake -S cuda -B cuda\build
        cmake --build cuda\build --config Release
        mkdir results\gpu
        cuda\build\Release\gpu_smoke.exe results\gpu\smoke_$env:COMPUTERNAME.txt
   Expected: "NVIDIA GeForce RTX 5060 Ti", compute capability 12.0,
   "PASS vector add", a triad table in GB/s and "SMOKE TEST PASSED" (exit
   code 0). Keep the results file: its XL triad line replaces the "85% of
   448 GB/s" assumption of the Phase 1 report.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Continue'
$script:nPass = 0
$script:nWarn = 0
$script:nFail = 0

$CudaMinForSm120  = [version]'12.8'   # first CUDA with compiler support for sm_120
$CudaCurrent      = [version]'13.5'   # current release as of December 2026
$DriverMinCuda13  = 580               # oldest driver branch for CUDA 13.x
$CudaMinForVs2026 = [version]'13.2'   # first CUDA whose Windows guide lists Visual Studio 2026

# ---- helpers -------------------------------------------------------------------
function Write-Check {
    param([string]$Status, [string]$Item, [string]$Detail, [string]$Fix = '')
    $colour = 'Gray'
    if ($Status -eq 'PASS') { $colour = 'Green'; $script:nPass++ }
    elseif ($Status -eq 'WARN') { $colour = 'Yellow'; $script:nWarn++ }
    elseif ($Status -eq 'FAIL') { $colour = 'Red'; $script:nFail++ }
    Write-Host ('[{0}] ' -f $Status.PadRight(4)) -ForegroundColor $colour -NoNewline
    Write-Host ('{0}: {1}' -f $Item, $Detail)
    if ($Fix -ne '') {
        $first = $true
        foreach ($line in ($Fix -split "`n")) {
            if ($first) { Write-Host ('       fix: ' + $line); $first = $false }
            else { Write-Host ('            ' + $line) }
        }
    }
}

function Write-Section {
    param([string]$Title)
    Write-Host ''
    Write-Host ('== ' + $Title) -ForegroundColor Cyan
}

# Runs a program and returns its exit code, standard output and standard error.
# (A .NET process instead of the & operator, so that Windows PowerShell 5.1
# does not turn a tool's error output into PowerShell errors.)
function Invoke-Tool {
    param([string]$FilePath, [string]$Arguments = '', [int]$TimeoutSec = 120, [switch]$Utf8)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = $Arguments
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    if ($Utf8) { $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8 }
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    try { [void]$p.Start() }
    catch { return [pscustomobject]@{ ExitCode = -1; Output = ''; Error = [string]$_.Exception.Message } }
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
        try { $p.Kill() } catch { }
        return [pscustomobject]@{ ExitCode = -2; Output = ''; Error = ('timed out after {0} s' -f $TimeoutSec) }
    }
    $p.WaitForExit()
    return [pscustomobject]@{ ExitCode = $p.ExitCode; Output = [string]$outTask.Result; Error = [string]$errTask.Result }
}

function Get-PathVersion {
    param([string]$Text)
    if ($Text -match '(\d+)\.(\d+)') { return [version]('{0}.{1}' -f $Matches[1], $Matches[2]) }
    return [version]'0.0'
}

# Finds a program on PATH, else at the first matching candidate path (newest
# version first). Returns Path and OnPath, or $null. Skips the Microsoft Store
# "python.exe" placeholder in WindowsApps.
function Find-Tool {
    param([string]$Name, [string[]]$Candidates = @())
    $cmd = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -notlike '*\WindowsApps\*' } | Select-Object -First 1
    if ($cmd) { return [pscustomobject]@{ Path = [string]$cmd.Path; OnPath = $true } }
    foreach ($c in $Candidates) {
        if ([string]::IsNullOrEmpty($c)) { continue }
        $hits = @(Get-Item -Path $c -ErrorAction SilentlyContinue |
            Sort-Object -Property @{ Expression = { Get-PathVersion $_.FullName } } -Descending)
        if ($hits.Count -gt 0) { return [pscustomobject]@{ Path = [string]$hits[0].FullName; OnPath = $false } }
    }
    return $null
}

# ---- 0. this computer ----------------------------------------------------------------
Write-Host 'SmogCast CUDA environment check (target: GeForce RTX 5060 Ti 16 GB, sm_120, native Windows)'
try {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
    Write-Check 'INFO' 'Windows' ('{0}, build {1}; PowerShell {2}' -f $os.Caption, $os.BuildNumber, $PSVersionTable.PSVersion)
} catch {
    Write-Check 'INFO' 'Windows' ('PowerShell {0}' -f $PSVersionTable.PSVersion)
}
if (-not [Environment]::Is64BitOperatingSystem) {
    Write-Check 'FAIL' 'Windows' '32-bit Windows' 'CUDA needs 64-bit Windows 10 or 11.'
}

# ---- 1. NVIDIA GPU and driver --------------------------------------------------------
Write-Section '1. NVIDIA GPU and driver'
$driverMajor = 0
$driverCuda = $null
$driverFix = 'Install the newest GeForce Game Ready or Studio driver for the RTX 5060 Ti from' + "`n" +
             'https://www.nvidia.com/Download/index.aspx (or the NVIDIA App), then reboot.' + "`n" +
             'CUDA 13.x needs driver 580 or newer; the CUDA 13 installer does not contain a driver.'
$adapters = @()
try {
    $adapters = @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop | ForEach-Object { [string]$_.Name })
} catch { }
$nvAdapters = @($adapters | Where-Object { $_ -match 'NVIDIA' })
$smi = Find-Tool 'nvidia-smi' @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe")

if ($null -eq $smi) {
    if ($nvAdapters.Count -eq 0) {
        $list = '(none reported)'
        if ($adapters.Count -gt 0) { $list = $adapters -join ', ' }
        Write-Check 'FAIL' 'NVIDIA GPU' ('no NVIDIA graphics card in this computer (display adapters: {0}). Expected on the laptop: run this script on the home PC.' -f $list) ('Fit the RTX 5060 Ti in the top PCIe x16 slot, connect its power cable and the monitor,' + "`n" + 'then install the driver (step 1 in the comment at the top of this script).')
    } else {
        Write-Check 'FAIL' 'NVIDIA driver' ('card found ({0}) but nvidia-smi is missing, so the NVIDIA driver is not installed' -f ($nvAdapters -join ', ')) $driverFix
    }
} else {
    $fields = 'name,compute_cap,memory.total,driver_version,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max'
    $q = Invoke-Tool $smi.Path ('--query-gpu=' + $fields + ' --format=csv,noheader,nounits')
    $lines = @($q.Output -split "`r?`n" | Where-Object { $_.Trim() -ne '' })
    if ($q.ExitCode -ne 0 -or $lines.Count -eq 0) {
        Write-Check 'FAIL' 'nvidia-smi' ('query failed (exit code {0}): {1} {2}' -f $q.ExitCode, $q.Output.Trim(), $q.Error.Trim()) ('The driver is missing, broken, or too old to report compute_cap.' + "`n" + $driverFix)
    } else {
        if ($lines.Count -gt 1) {
            Write-Check 'INFO' 'GPUs' ('{0} NVIDIA GPUs; checking the first one (the smoke test also uses device 0)' -f $lines.Count)
        }
        $f = @($lines[0] -split ',' | ForEach-Object { $_.Trim() })
        while ($f.Count -lt 8) { $f += '' }
        $name = $f[0]; $cc = $f[1]; $memMiB = $f[2]; $drv = $f[3]
        $genCur = $f[4]; $genMax = $f[5]; $widthCur = $f[6]; $widthMax = $f[7]

        if ($name -match 'RTX 5060 Ti') { Write-Check 'PASS' 'GPU' $name }
        else { Write-Check 'WARN' 'GPU' ('{0} (the Phase 2 plan and its estimates assume a GeForce RTX 5060 Ti 16 GB)' -f $name) }

        $ccv = $null
        if ($cc -match '^(\d+)\.(\d+)$') { $ccv = [version]('{0}.{1}' -f $Matches[1], $Matches[2]) }
        if ($null -eq $ccv) {
            Write-Check 'WARN' 'Compute capability' ('not reported ("{0}")' -f $cc) 'Update the driver (step 1); the smoke test prints it as well.'
        } elseif ($ccv -eq [version]'12.0') {
            Write-Check 'PASS' 'Compute capability' '12.0 (sm_120), as planned'
        } elseif ($ccv.Major -eq 12) {
            Write-Check 'WARN' 'Compute capability' ('{0}: sm_120 code runs on it, but the estimates assume 12.0' -f $cc)
        } elseif ($ccv.Major -gt 12) {
            Write-Check 'WARN' 'Compute capability' ('{0}: newer than 12.0; the sm_120 build runs through its embedded PTX, but the estimates assume 12.0' -f $cc)
        } else {
            Write-Check 'FAIL' 'Compute capability' ('{0}: older than 12.0, so code built for sm_120 will not run here' -f $cc) ('Use the RTX 5060 Ti, or build for this card with: cuda\build.ps1 -Arch sm_{0}{1}' -f $ccv.Major, $ccv.Minor)
        }

        $memNum = 0.0
        if ([double]::TryParse($memMiB, [ref]$memNum)) {
            $memGB = $memNum * 1048576 / 1e9
            if ($memNum -ge 15000) { Write-Check 'PASS' 'GPU memory' ('{0:N0} MiB ({1:N1} GB)' -f $memNum, $memGB) }
            else { Write-Check 'WARN' 'GPU memory' ('{0:N0} MiB ({1:N1} GB); the plan assumes 16 GB (XL with 32 members needs about 6.7 GB)' -f $memNum, $memGB) }
        } else {
            Write-Check 'WARN' 'GPU memory' ('not reported ("{0}")' -f $memMiB)
        }

        $dv = $null
        if ($drv -match '^(\d+)\.(\d+)') { $dv = [version]('{0}.{1}' -f $Matches[1], $Matches[2]); $driverMajor = $dv.Major }
        if ($null -eq $dv) {
            Write-Check 'WARN' 'Driver' ('version not reported ("{0}")' -f $drv) $driverFix
        } elseif ($dv.Major -ge $DriverMinCuda13) {
            Write-Check 'PASS' 'Driver' ('{0} (CUDA 13.x needs 580 or newer)' -f $drv)
        } else {
            Write-Check 'FAIL' 'Driver' ('{0} is too old for CUDA 13.x, which needs 580 or newer' -f $drv) $driverFix
        }

        $banner = Invoke-Tool $smi.Path ''
        if ($banner.Output -match 'CUDA Version:\s*(\d+)\.(\d+)') {
            $driverCuda = [version]('{0}.{1}' -f $Matches[1], $Matches[2])
            Write-Check 'INFO' 'Driver CUDA level' ('this driver runs programs built with CUDA up to {0}' -f $driverCuda)
        }

        $gc = 0; $gm = 0; $wc = 0; $wm = 0
        $okGen = [int]::TryParse($genMax, [ref]$gm)
        $okWidth = [int]::TryParse($widthCur, [ref]$wc)
        [void][int]::TryParse($genCur, [ref]$gc)
        [void][int]::TryParse($widthMax, [ref]$wm)
        if (-not ($okGen -and $okWidth)) {
            Write-Check 'WARN' 'PCIe link' ('not reported (generation {0}/{1}, width {2}/{3})' -f $genCur, $genMax, $widthCur, $widthMax)
        } else {
            $detail = ('PCIe {0}.0 x{1}, {2} lanes possible (generation now {3}: an idle card drops to a lower generation to save power)' -f $gm, $wc, $wm, $gc)
            if ($wc -lt 8) {
                Write-Check 'WARN' 'PCIe link' ($detail + '; fewer than the card''s 8 lanes') ('Fit the card in the top x16 slot (the one wired to the CPU), check the slot setting in the BIOS,' + "`n" + 'and run this again while the smoke test runs (some idle cards report fewer lanes).')
            } elseif ($gm -lt 5) {
                Write-Check 'WARN' 'PCIe link' ($detail + ('; this board runs the card at PCIe {0}.0, so uploads run at about half the PCIe 5.0 speed (15.8 instead of 31.5 GB/s at x8). Harmless for SmogCast: about 0.18 s instead of 0.09 s for the XL source fields.' -f $gm))
            } else {
                Write-Check 'PASS' 'PCIe link' $detail
            }
        }
    }
}

# ---- 2. CUDA Toolkit -------------------------------------------------------------------
Write-Section '2. CUDA Toolkit (nvcc)'
$nvccVer = $null
$cudaFix = 'Install the CUDA Toolkit 13.5 (current release): https://developer.nvidia.com/cuda-downloads' + "`n" +
           '-> Windows -> x86_64 -> 11 -> exe (local). sm_120 needs CUDA 12.8 or newer.' + "`n" +
           'Install Visual Studio Build Tools first (step 2), then open a new terminal after the CUDA installer.'
$cudaCandidates = @()
if ($env:CUDA_PATH) { $cudaCandidates += (Join-Path $env:CUDA_PATH 'bin\nvcc.exe') }
$cudaCandidates += "$env:ProgramFiles\NVIDIA GPU Computing Toolkit\CUDA\v*\bin\nvcc.exe"
$nvcc = Find-Tool 'nvcc' $cudaCandidates
if ($null -eq $nvcc) {
    Write-Check 'FAIL' 'nvcc' 'not found (not on PATH, not in CUDA_PATH, not under C:\Program Files\NVIDIA GPU Computing Toolkit)' $cudaFix
} else {
    $v = Invoke-Tool $nvcc.Path '--version'
    if ($v.Output -match 'release (\d+)\.(\d+)') { $nvccVer = [version]('{0}.{1}' -f $Matches[1], $Matches[2]) }
    if ($null -eq $nvccVer) {
        Write-Check 'FAIL' 'nvcc' ('cannot read the version of {0}' -f $nvcc.Path) $cudaFix
    } elseif ($nvccVer -lt $CudaMinForSm120) {
        Write-Check 'FAIL' 'nvcc' ('CUDA {0} at {1} cannot build for sm_120 (needs 12.8 or newer)' -f $nvccVer, $nvcc.Path) $cudaFix
    } else {
        $note = ''
        if ($nvccVer -lt $CudaCurrent) { $note = ('; CUDA {0} is the current release' -f $CudaCurrent) }
        Write-Check 'PASS' 'nvcc' ('CUDA {0} at {1} (sm_120 needs 12.8 or newer{2})' -f $nvccVer, $nvcc.Path, $note)
        if (-not $nvcc.OnPath) {
            Write-Check 'WARN' 'nvcc on PATH' 'nvcc works but is not on PATH in this terminal (build.ps1 finds it anyway)' ('Open a new terminal after installing CUDA, or add {0} to PATH.' -f (Split-Path -Parent $nvcc.Path))
        }
        $archList = Invoke-Tool $nvcc.Path '--list-gpu-arch'
        if ($archList.Output -match 'compute_120') { Write-Check 'PASS' 'sm_120 target' 'nvcc lists compute_120' }
        else { Write-Check 'FAIL' 'sm_120 target' 'nvcc does not list compute_120' $cudaFix }
        if ($null -ne $driverCuda -and $driverCuda -lt $nvccVer) {
            Write-Check 'WARN' 'Driver and toolkit' ('the driver runs CUDA up to {0}, the toolkit is {1}' -f $driverCuda, $nvccVer) ('Update the NVIDIA driver (step 1); programs built with CUDA {0} may not start with this driver.' -f $nvccVer)
        }
    }
}
if ($env:CUDA_PATH) { Write-Check 'INFO' 'CUDA_PATH' $env:CUDA_PATH }

# ---- 3. MSVC host compiler -------------------------------------------------------------
Write-Section '3. MSVC host compiler (Visual Studio or Build Tools)'
$cudaForVs = $nvccVer
if ($null -eq $cudaForVs) { $cudaForVs = $CudaCurrent }
$vsList = 'Visual Studio 2019 (16.x) or 2022 (17.x)'
if ($cudaForVs -ge $CudaMinForVs2026) { $vsList = 'Visual Studio 2019 (16.x), 2022 (17.x) or 2026 (18.x)' }
$vsFix = 'Install "Build Tools for Visual Studio 2022" (or 2026) from https://visualstudio.microsoft.com/downloads/' + "`n" +
         '("Tools for Visual Studio") and tick the workload "Desktop development with C++".' + "`n" +
         'Install it before the CUDA Toolkit, or run the CUDA installer again afterwards to add its Visual Studio integration.'
$vsBest = $null
$vsSupported = @()
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vswhere)) {
    Write-Check 'FAIL' 'MSVC' 'no Visual Studio or Build Tools installed (vswhere.exe, part of the Visual Studio Installer, is missing)' $vsFix
} else {
    $r = Invoke-Tool $vswhere '-products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -format json -utf8' -Utf8
    $installs = @()
    if ($r.ExitCode -eq 0 -and $r.Output.Trim() -ne '') {
        try {
            $parsed = ConvertFrom-Json -InputObject $r.Output
            foreach ($x in $parsed) { $installs += $x }
        } catch { $installs = @() }
    }
    if ($installs.Count -eq 0) {
        # Other products (SQL Server Management Studio, for example) use the same
        # installer, so tell Visual Studio itself apart from the rest.
        $any = Invoke-Tool $vswhere '-products * -format json -utf8' -Utf8
        $others = @()
        try {
            $parsedAny = ConvertFrom-Json -InputObject $any.Output
            foreach ($x in $parsedAny) { $others += $x }
        } catch { $others = @() }
        $vsEditions = @($others | Where-Object { [string]$_.productId -match '^Microsoft\.VisualStudio\.Product\.(Community|Professional|Enterprise|BuildTools)$' })
        if ($vsEditions.Count -gt 0) {
            Write-Check 'FAIL' 'MSVC' ('{0} is installed, but without the C++ x64 tools' -f (@($vsEditions | ForEach-Object { $_.displayName }) -join ', ')) 'Open "Visual Studio Installer" -> Modify -> tick "Desktop development with C++" -> Modify.'
        } elseif ($others.Count -gt 0) {
            Write-Check 'FAIL' 'MSVC' ('no Visual Studio or Build Tools (the Visual Studio Installer is only here for: {0})' -f (@($others | ForEach-Object { $_.displayName }) -join ', ')) $vsFix
        } else {
            Write-Check 'FAIL' 'MSVC' 'no Visual Studio or Build Tools with the C++ x64 tools' $vsFix
        }
    } else {
        foreach ($i in $installs) {
            $iv = $null
            try { $iv = [version][string]$i.installationVersion } catch { $iv = $null }
            Write-Check 'INFO' 'Visual Studio' ('{0} {1} at {2}' -f $i.displayName, $i.installationVersion, $i.installationPath)
            if ($null -eq $iv) { continue }
            $ok = ($iv.Major -eq 16) -or ($iv.Major -eq 17) -or (($iv.Major -eq 18) -and ($cudaForVs -ge $CudaMinForVs2026))
            if ($ok) { $vsSupported += [pscustomobject]@{ Version = $iv; Path = [string]$i.installationPath; Name = [string]$i.displayName } }
        }
        if ($vsSupported.Count -eq 0) {
            Write-Check 'FAIL' 'MSVC' ('none of these is a version CUDA {0} supports ({1})' -f $cudaForVs, $vsList) ($vsFix + "`n" + 'Or update CUDA to 13.5, which also supports Visual Studio 2026.')
        } else {
            $vsBest = $vsSupported | Sort-Object -Property Version -Descending | Select-Object -First 1
            Write-Check 'PASS' 'MSVC' ('{0} {1}, supported by CUDA {2}' -f $vsBest.Name, $vsBest.Version, $cudaForVs)
            $cl = @(Get-Item -Path (Join-Path $vsBest.Path 'VC\Tools\MSVC\*\bin\Hostx64\x64\cl.exe') -ErrorAction SilentlyContinue |
                Sort-Object -Property @{ Expression = { Get-PathVersion $_.FullName } } -Descending)
            if ($cl.Count -gt 0) {
                Write-Check 'PASS' 'cl.exe' ('x64 compiler, MSVC toolset {0}' -f $cl[0].Directory.Parent.Parent.Parent.Name)
            } else {
                Write-Check 'FAIL' 'cl.exe' ('no x64 cl.exe under {0}' -f $vsBest.Path) 'Open "Visual Studio Installer" -> Modify -> tick "Desktop development with C++" -> Modify.'
            }
            $vcvars = Join-Path $vsBest.Path 'VC\Auxiliary\Build\vcvars64.bat'
            if (Test-Path -LiteralPath $vcvars) { Write-Check 'PASS' 'vcvars64.bat' $vcvars }
            else { Write-Check 'FAIL' 'vcvars64.bat' ('missing under {0}' -f $vsBest.Path) 'Repair the installation in "Visual Studio Installer".' }
            $sdk = @(Get-Item -Path "${env:ProgramFiles(x86)}\Windows Kits\10\Lib\*\um\x64\kernel32.lib" -ErrorAction SilentlyContinue)
            if ($sdk.Count -gt 0) {
                $sdkNames = @($sdk | ForEach-Object { $_.Directory.Parent.Parent.Name } | Sort-Object -Descending)
                Write-Check 'PASS' 'Windows SDK' ('found ({0})' -f $sdkNames[0])
            } else {
                Write-Check 'FAIL' 'Windows SDK' 'not found; the linker needs it' 'Open "Visual Studio Installer" -> Modify -> "Desktop development with C++" -> tick a Windows 11 SDK -> Modify.'
            }
        }
    }
}
$clOnPath = Get-Command -Name 'cl.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($clOnPath) { Write-Check 'INFO' 'cl.exe on PATH' $clOnPath.Path }
else { Write-Check 'INFO' 'cl.exe on PATH' 'no (normal in a plain terminal: build.ps1 loads vcvars64.bat itself and CMake finds Visual Studio)' }

# ---- 4. CMake --------------------------------------------------------------------------
Write-Section '4. CMake (optional)'
$cmakeFix = 'Install CMake from https://cmake.org/download/ (Windows x64 Installer, add it to the PATH),' + "`n" +
            'or: winget install --id Kitware.CMake -e. cuda\build.ps1 does not need it.'
$cmakeCandidates = @("$env:ProgramFiles\CMake\bin\cmake.exe")
if ($vsBest) { $cmakeCandidates += (Join-Path $vsBest.Path 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe') }
$cmake = Find-Tool 'cmake' $cmakeCandidates
if ($null -eq $cmake) {
    Write-Check 'WARN' 'CMake' 'not found (cuda\build.ps1 works without it)' $cmakeFix
} else {
    $cv = Invoke-Tool $cmake.Path '--version'
    $cmv = $null
    $cmFull = ''
    if ($cv.Output -match 'cmake version (\d+)\.(\d+)(\.\d+)?') {
        $cmv = [version]('{0}.{1}' -f $Matches[1], $Matches[2])
        $cmFull = $Matches[0] -replace 'cmake version ', ''
    }
    $where = $cmake.Path
    if (-not $cmake.OnPath) { $where = $where + ' (not on PATH)' }
    $only2026 = ($vsSupported.Count -gt 0) -and (@($vsSupported | Where-Object { $_.Version.Major -lt 18 }).Count -eq 0)
    if ($null -eq $cmv) {
        Write-Check 'WARN' 'CMake' ('cannot read the version of {0}' -f $cmake.Path) $cmakeFix
    } elseif ($cmv -lt [version]'3.24') {
        Write-Check 'WARN' 'CMake' ('{0} is older than 3.24, which cuda\CMakeLists.txt needs' -f $cmFull) $cmakeFix
    } elseif ($only2026 -and $cmv -lt [version]'4.2') {
        Write-Check 'WARN' 'CMake' ('{0} does not know the Visual Studio 2026 generator (needs CMake 4.2 or newer)' -f $cmFull) $cmakeFix
    } elseif (-not $cmake.OnPath) {
        Write-Check 'WARN' 'CMake' ('{0} at {1}' -f $cmFull, $where) 'Add its folder to PATH, or install CMake from https://cmake.org/download/ with "add to PATH".'
    } else {
        Write-Check 'PASS' 'CMake' ('{0} at {1}' -f $cmFull, $where)
    }
}

# ---- 5. Python 3 and Git ---------------------------------------------------------------
Write-Section '5. Python 3 and Git'
$pyExe = $null
$pyVer = $null
$launcher = Find-Tool 'py' @("$env:SystemRoot\py.exe", "$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe")
if ($launcher) {
    $t = Invoke-Tool $launcher.Path '-3 -c "import sys; print(sys.version.split()[0]); print(sys.executable)"'
    $tl = @($t.Output -split "`r?`n" | Where-Object { $_.Trim() -ne '' })
    if ($t.ExitCode -eq 0 -and $tl.Count -ge 2) { $pyVer = $tl[0].Trim(); $pyExe = $tl[1].Trim() }
}
$pyCmd = Find-Tool 'python' @("$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe")
if ($null -eq $pyExe -and $null -ne $pyCmd) {
    $t = Invoke-Tool $pyCmd.Path '--version'
    if ($t.ExitCode -eq 0 -and (($t.Output + ' ' + $t.Error) -match 'Python (\d+\.\d+\.\d+)')) { $pyVer = $Matches[1]; $pyExe = $pyCmd.Path }
}
$pythonOnPath = ($null -ne $pyCmd) -and $pyCmd.OnPath
$firstPython = Get-Command -Name 'python' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$stubFirst = ($null -ne $firstPython) -and ([string]$firstPython.Path -like '*\WindowsApps\*')
$pyFix = 'Install Python 3 from https://www.python.org/downloads/windows/ and tick "Add python.exe to PATH"' + "`n" +
         '(or: winget install --id Python.Python.3.12 -e).'
if ($null -eq $pyExe) {
    Write-Check 'WARN' 'Python 3' 'not found (the repository scripts need it; the smoke test does not)' $pyFix
} elseif ((Get-PathVersion $pyVer) -lt [version]'3.8') {
    Write-Check 'WARN' 'Python 3' ('{0} at {1} is older than 3.8' -f $pyVer, $pyExe) $pyFix
} elseif (-not $pythonOnPath) {
    $pyDir = Split-Path -Parent $pyExe
    Write-Check 'WARN' 'Python 3' ('{0} at {1}, but the command "python" is not on PATH (the README commands use it)' -f $pyVer, $pyExe) (('Add {0} and {1} to PATH, reinstall with "Add python.exe to PATH" ticked,' -f $pyDir, (Join-Path $pyDir 'Scripts')) + "`n" + 'or type py instead of python.')
} elseif ($stubFirst) {
    Write-Check 'WARN' 'Python 3' ('{0} at {1}, but typing "python" first finds the Microsoft Store placeholder {2}, which comes earlier on PATH' -f $pyVer, $pyCmd.Path, $firstPython.Path) ('Turn off python.exe and python3.exe under Settings -> Apps -> Advanced app settings -> App execution aliases,' + "`n" + 'or type py instead of python.')
} else {
    Write-Check 'PASS' 'Python 3' ('{0} at {1}' -f $pyVer, $pyExe)
}

$git = Find-Tool 'git' @("$env:ProgramFiles\Git\cmd\git.exe")
$gitFix = 'Install Git for Windows: https://git-scm.com/download/win (or: winget install --id Git.Git -e).'
if ($null -eq $git) {
    Write-Check 'WARN' 'Git' 'not found' $gitFix
} else {
    $gv = Invoke-Tool $git.Path '--version'
    $gitVer = ($gv.Output.Trim() -replace '^git version\s*', '')
    if ($git.OnPath) { Write-Check 'PASS' 'Git' ('{0} at {1}' -f $gitVer, $git.Path) }
    else { Write-Check 'WARN' 'Git' ('{0} at {1}, but not on PATH' -f $gitVer, $git.Path) ('Add {0} to PATH (the Git installer can do this).' -f (Split-Path -Parent $git.Path)) }
}

# ---- summary ---------------------------------------------------------------------------
Write-Host ''
Write-Host ('Summary: {0} PASS, {1} WARN, {2} FAIL' -f $script:nPass, $script:nWarn, $script:nFail)
if ($script:nFail -gt 0) {
    Write-Host 'Fix the FAIL items in the order of the install steps at the top of this script, then run it again.' -ForegroundColor Red
    exit 1
}
Write-Host 'Ready. Build and run the smoke test with:  powershell -ExecutionPolicy Bypass -File cuda\build.ps1 -Run' -ForegroundColor Green
exit 0
