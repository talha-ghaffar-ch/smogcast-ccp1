#!/usr/bin/env python3
"""platform_info.py -- record the machine and toolchain every timing was taken on.

Usage:  python scripts/platform_info.py [FILE]      default: results/phase1/platform.txt
(Phases 2 and 3 write their own platform.txt.) Works on Windows and on Linux.
"""
import os
import platform
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREE_GB = "free -g | awk '/Mem/{print $2}'"        # Linux: total memory in GB


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, shell=isinstance(cmd, str)).stdout.strip()
    except OSError:
        return "n/a"


def main():
    out = [f"python      {sys.version.split()[0]}",
           f"os          {platform.platform()}",
           f"machine     {platform.machine()}",
           f"gcc         {sh(['gcc', '--version']).splitlines()[0] if sh(['gcc', '--version']) else 'n/a'}",
           f"gcc target  {sh(['gcc', '-dumpmachine'])}",
           f"native      -march=native resolves to "
           f"{(sh('gcc -march=native -Q --help=target') + chr(10)).split('-march=')[1].split()[0]}"]
    if os.name == "nt":
        ps = lambda q: sh(["powershell", "-NoProfile", "-Command", q])
        out += [f"cpu         {ps('(Get-CimInstance Win32_Processor).Name')}",
                f"cores       {ps('(Get-CimInstance Win32_Processor).NumberOfCores')} physical, "
                f"{ps('(Get-CimInstance Win32_Processor).NumberOfLogicalProcessors')} logical",
                f"max clock   {ps('(Get-CimInstance Win32_Processor).MaxClockSpeed')} MHz (base, as Windows reports it)",
                f"caches      L2 {ps('(Get-CimInstance Win32_Processor).L2CacheSize')} KB total, "
                f"L3 {ps('(Get-CimInstance Win32_Processor).L3CacheSize')} KB shared",
                f"memory      {ps('[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1)')} GB; "
                f"modules: {ps('(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { [string]([math]::Round($_.Capacity/1GB)) + \" GB @ \" + $_.Speed + \" MT/s\" }) -join \", \"')}",
                f"model       {ps('$c = Get-CimInstance Win32_ComputerSystem; if ($c.Model.StartsWith($c.Manufacturer)) { $c.Model } else { $c.Manufacturer + \" \" + $c.Model }')}",
                f"power plan  {ps('powercfg /getactivescheme')}",
                f"on AC       {ps('if ((Get-CimInstance Win32_Battery).BatteryStatus -eq 2) { \"yes\" } else { \"no / unknown\" }')}"]
    else:
        out += [f"cpu         {sh('grep -m1 \"model name\" /proc/cpuinfo | cut -d: -f2')}",
                f"cores       {sh('nproc')} logical",
                f"lscpu       {sh('lscpu | grep -E \"^(Socket|Core|Thread|L2|L3)\" | tr -s \" \" | paste -sd \";\"')}",
                f"memory      {sh(FREE_GB)} GB"]
    gpu = sh(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"])
    if gpu != "n/a":
        nvcc = os.path.join(os.environ.get("CUDA_PATH", "/usr/local/cuda"), "bin", "nvcc")
        version = [l for l in sh([nvcc, "--version"]).splitlines() if "release" in l]
        out += [f"gpu         {gpu}", f"nvcc        {version[0] if version else 'n/a'}"]
    text = "\n".join(out) + "\n"
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "results", "phase1", "platform.txt")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
