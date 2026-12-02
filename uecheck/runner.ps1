param(
    [Parameter(Mandatory=$true)][string]$ProcessName,
    [string]$PaksDir = "",
    [string]$CrashDir = "",
    [string]$SteamAppId = "",
    [string]$DirectExe = "",
    [string]$LaunchArgs = "",
    # passed as one '|'-joined string: -File arguments cannot carry arrays
    [string]$ProbesRaw = "",
    [double]$AliveSec = 14,
    [double]$LaunchTimeoutSec = 75,
    [int]$SettleMs = 1200,
    [string]$ProbePrefix = "zzz_uecheck_",
    [switch]$OffScreen,
    [Parameter(Mandatory=$true)][string]$OutFile
)

# NOTE: keep this file pure ASCII. Windows PowerShell 5.1 reads scripts with the
# ANSI code page, and any UTF-8 comment makes the whole file fail to parse.
$ErrorActionPreference = 'Stop'

$Probes = @($ProbesRaw -split '\|' | Where-Object { $_ })

$sig = @'
using System;
using System.Runtime.InteropServices;
public class UeWin {
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("kernel32.dll")] public static extern bool SetPriorityClass(IntPtr h, uint cls);
}
'@
if (-not ('UeWin' -as [type])) { Add-Type -TypeDefinition $sig }

$SWP_NOSIZE = 0x1; $SWP_NOZORDER = 0x4; $SWP_NOACTIVATE = 0x10
$SW_SHOWMINNOACTIVE = 7
$IDLE_PRIORITY_CLASS = 0x40

function Test-Locked([string]$path) {
    # A pak the engine actually mounted is held open with no sharing.
    try { $fs = [IO.File]::Open($path, 'Open', 'Read', 'None'); $fs.Close(); return $false }
    catch { return $true }
}

$result = [ordered]@{
    label       = [IO.Path]::GetFileNameWithoutExtension($OutFile)
    verdict     = 'SUSPECT'
    started     = $false
    launchSec   = $null
    exitSec     = $null
    pakLocked   = $null
    crashDirs   = @()
    eventLog    = @()
    crashSummary= $null
    note        = ''
}

# ---------- make sure nothing stale is running ----------
Get-Process -Name $ProcessName -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-Process -ErrorAction SilentlyContinue |
    Where-Object { $_.ProcessName -match 'CrashReport' } |
    Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds $SettleMs

$preCrashes = @()
if ($CrashDir -and (Test-Path $CrashDir)) {
    $preCrashes = @(Get-ChildItem $CrashDir -Directory -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty Name)
}
$t0 = Get-Date

# ---------- launch ----------
try {
    if ($SteamAppId) {
        $steam = (Get-ItemProperty 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamExe
        if (-not $steam -or -not (Test-Path $steam)) {
            $steam = 'C:\Program Files (x86)\Steam\steam.exe'
        }
        if (-not (Test-Path $steam)) { throw "steam.exe not found" }
        $full = ('-applaunch ' + $SteamAppId + ' ' + $LaunchArgs).Trim()
        Start-Process -FilePath $steam -ArgumentList $full
    }
    elseif ($DirectExe) {
        if (-not (Test-Path $DirectExe)) { throw "exe not found: $DirectExe" }
        $work = Split-Path $DirectExe -Parent
        Start-Process -FilePath $DirectExe -WorkingDirectory $work -ArgumentList $LaunchArgs
    }
    else { throw "neither SteamAppId nor DirectExe given" }
}
catch {
    $result.verdict = 'LAUNCH-FAILED'
    $result.note = $_.Exception.Message
    ($result | ConvertTo-Json -Depth 6) | Out-File -Encoding utf8 $OutFile
    Write-Output ($result | ConvertTo-Json -Depth 6)
    exit 0
}

$sw = [Diagnostics.Stopwatch]::StartNew()
$p = $null
while ($sw.Elapsed.TotalSeconds -lt $LaunchTimeoutSec) {
    Start-Sleep -Milliseconds 400
    $p = Get-Process -Name $ProcessName -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($p) { break }
}
$result.launchSec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
$result.started = [bool]$p

# ---------- silent monitor ----------
if ($p) {
    try { [UeWin]::SetPriorityClass($p.Handle, $IDLE_PRIORITY_CLASS) | Out-Null } catch { }
    $sw2 = [Diagnostics.Stopwatch]::StartNew()
    $lockChecked = $false
    while ($sw2.Elapsed.TotalSeconds -lt $AliveSec) {
        Start-Sleep -Milliseconds 400
        try { $p.Refresh() } catch { }
        if ($p.HasExited) {
            $result.exitSec = [math]::Round($sw2.Elapsed.TotalSeconds, 1)
            break
        }
        if ($OffScreen) {
            $h = $p.MainWindowHandle
            if ($h -ne [IntPtr]::Zero) {
                [UeWin]::SetWindowPos($h, [IntPtr]::Zero, -32000, -32000, 0, 0,
                    ($SWP_NOSIZE -bor $SWP_NOZORDER -bor $SWP_NOACTIVATE)) | Out-Null
                [UeWin]::ShowWindow($h, $SW_SHOWMINNOACTIVE) | Out-Null
            }
        }
        # A crash reporter blocks the game's exit; kill it so timing stays honest.
        Get-Process -ErrorAction SilentlyContinue |
            Where-Object { $_.ProcessName -match 'CrashReport' } |
            Stop-Process -Force -ErrorAction SilentlyContinue

        if (-not $lockChecked -and $sw2.Elapsed.TotalSeconds -ge 8 -and $Probes.Count -gt 0) {
            $result.pakLocked = @($Probes | ForEach-Object { (Test-Locked $_) })
            $lockChecked = $true
        }
    }

    if (-not $p.HasExited) {
        # survived the window -> shut it down ourselves
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2
    Get-Process -ErrorAction SilentlyContinue |
        Where-Object { $_.ProcessName -match 'CrashReport' } |
        Stop-Process -Force -ErrorAction SilentlyContinue
}

# ---------- evidence ----------
if ($CrashDir -and (Test-Path $CrashDir)) {
    $result.crashDirs = @(Get-ChildItem $CrashDir -Directory -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty Name |
        Where-Object { $preCrashes -notcontains $_ })
}

try {
    $result.eventLog = @(Get-WinEvent -FilterHashtable @{LogName='Application'; StartTime=$t0; Id=1000,1001,1002} -ErrorAction SilentlyContinue |
        Where-Object { $_.Message -match [regex]::Escape($ProcessName) } |
        Select-Object -First 2 |
        ForEach-Object { (($_.Message -split "`r?`n") | Where-Object { $_.Trim() } | Select-Object -First 5) -join ' | ' })
} catch { $result.eventLog = @() }

if ($result.crashDirs.Count -gt 0 -and $CrashDir) {
    $xml = Join-Path (Join-Path $CrashDir $result.crashDirs[0]) 'CrashContext.runtime-xml'
    if (Test-Path $xml) {
        try {
            $x = [xml](Get-Content $xml -Raw)
            $rt = $x.FGenericCrashContext.RuntimeProperties
            $result.crashSummary = [ordered]@{
                errorMessage = [string]$rt.ErrorMessage
                crashType    = [string]$rt.CrashType
                callStack    = ((($rt.CallStack -split "`n") | Select-Object -First 8) -join ' ; ')
                gameName     = [string]$rt.GameName
            }
        } catch { $result.crashSummary = @{ errorMessage = 'crash context parse failed' } }
    }
}

# ---------- verdict ----------
if (-not $result.started) {
    $result.verdict = 'NO-PROCESS'
    $result.note = 'game process never appeared within timeout'
}
elseif ($null -ne $result.exitSec) {
    if ($result.crashDirs.Count -gt 0 -or $result.eventLog.Count -gt 0) { $result.verdict = 'CRASH' }
    else {
        $result.verdict = 'SUSPECT'
        $result.note = 'exited early without crash evidence (check logs manually)'
    }
}
else {
    if ($null -ne $result.pakLocked -and ($result.pakLocked -contains $false)) {
        $result.verdict = 'NO-MOUNT'
        $result.note = 'a probe pak was never opened by the engine'
    }
    else { $result.verdict = 'OK' }
}

$json = $result | ConvertTo-Json -Depth 6
$json | Out-File -Encoding utf8 $OutFile
Write-Output $json
