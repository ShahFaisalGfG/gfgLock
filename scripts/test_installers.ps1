#Requires -Version 7.2
# test_installers.ps1 - what a user goes through with the installers, on a clean PC: the released version,
# this version over it, the app's start, the command line, uninstalling, and a first install.
#
#   ./scripts/test_installers.ps1 -Released v3.2.1 -Cli bin\gfglock.exe
#
# It installs and uninstalls the app, and uninstalling deletes the user's settings, so it runs
# only on GitHub's machines (.github/workflows/installers.yml). gfgLock, gfgRoyal Media Downloader,
# gfgShield, and CC-Gen-Ultimate share this file: keep the copies identical.
param(
    [Parameter(Mandatory)] [string]$Released,  # the tag of the version users have now
    [Parameter(Mandatory)] [string]$Cli,       # the command-line tool, inside the install folder
    [string]$Section = ""                      # the part of settings.json that holds the theme, if it has parts
)

if (-not $env:GITHUB_ACTIONS) { throw "This installs and uninstalls the app and deletes its settings. It runs only on GitHub's machines." }
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\common.ps1"
$meta = Get-AppMeta
$fileName = $meta.FileName ?? $meta.AppName
$old = $Released.TrimStart("v")
$failed = @()

function Check([string]$What, [bool]$Right, [string]$Detail = "") {
    Write-Host ("{0} {1} {2}" -f ($Right ? "PASS" : "FAIL"), $What, ($Right ? "" : "<- $Detail"))
    if (-not $Right) { $script:failed += $What }
}

function Get-Entries {
    # Settings > Apps: every entry of this app, for this user and for all users.
    Get-ChildItem "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall" |
        Get-ItemProperty | Where-Object { $_.PSObject.Properties["DisplayName"] -and $_.DisplayName -like "$($meta.AppName)*" }
}

function Invoke-Setup([string]$Path) {
    # An installer or uninstaller, silently; its log is shown when it fails.
    $log = Join-Path $env:RUNNER_TEMP "setup.log"
    $run = Start-Process $Path -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$log`"" -PassThru
    if (-not $run.WaitForExit(300000)) { $run.Kill($true); return "still running after 5 minutes" }
    if ($run.ExitCode -ne 0) { Get-Content $log -Tail 25 | Out-Host }
    return "$($run.ExitCode)"
}

function Test-Start([string]$Folder, [string]$What) {
    # The window opens and stays, then the app is ended.
    $app = Start-Process (Join-Path $Folder $meta.ExeName) -PassThru
    $title = ""
    for ($i = 0; $i -lt 60 -and -not $title -and -not $app.HasExited; $i++) { Start-Sleep 1; $app.Refresh(); $title = $app.MainWindowTitle }
    Start-Sleep 5
    Check "${What}: the app opens" ($title -and -not $app.HasExited) "title '$title', ended: $($app.HasExited)"
    Get-Process | Where-Object { $_.Path -like "$Folder*" } | Stop-Process -Force
    Start-Sleep 3
}

function Test-Installed([string]$What, [string]$Version) {
    $entries = @(Get-Entries)
    Check "${What}: one entry in Windows' app list, version $Version" ($entries.Count -eq 1 -and $entries[0].DisplayVersion -eq $Version) `
        ($entries | ForEach-Object { "$($_.DisplayName) $($_.DisplayVersion)" } | Join-String -Separator "; ")
    return $entries[0].InstallLocation.TrimEnd("\")
}

foreach ($kind in "user", "system") {
    $new = Join-Path $root "build\installer\${fileName}_$($meta.Version)_${kind}_installer.exe"
    $before = Join-Path $env:RUNNER_TEMP "${fileName}_${old}_${kind}_installer.exe"
    if (-not (Test-Path $before)) {
        gh release download $Released --repo $env:GITHUB_REPOSITORY --pattern (Split-Path -Leaf $before) --dir $env:RUNNER_TEMP
        if ($LASTEXITCODE -ne 0) { throw "$Released has no $(Split-Path -Leaf $before)" }
    }
    $settings = Join-Path $env:APPDATA "$($meta.AppName)\settings.json"

    Check "${kind}: $Released installs" (($code = Invoke-Setup $before) -eq "0") $code
    $folder = Test-Installed "$kind, $Released" $old
    Test-Start $folder "$kind, $Released"
    # A choice the user made, to follow through the update; an app may write no settings before the first one.
    $null = New-Item (Split-Path $settings) -ItemType Directory -Force
    $choice = @{ theme = "dark" }
    ($Section ? @{ $Section = $choice } : $choice) | ConvertTo-Json | Set-Content $settings
    $kept = (Get-FileHash $settings).Hash

    Check "${kind}: this version installs over it" (($code = Invoke-Setup $new) -eq "0") $code
    $folder = Test-Installed "$kind, updated" $meta.Version
    Check "${kind}: the settings are as they were" ((Test-Path $settings) -and (Get-FileHash $settings).Hash -eq $kept)
    Check "${kind}: the command line answers" ("$(& (Join-Path $folder $Cli) --version)".Contains($meta.Version))
    Test-Start $folder "$kind, updated"
    $saved = Get-Content $settings -Raw | ConvertFrom-Json
    Check "${kind}: the updated app keeps the user's choice" (($Section ? $saved.$Section : $saved).theme -eq "dark")

    foreach ($round in "after the update", "after a first install") {
        $uninstall = (Get-Entries).UninstallString.Trim('"')
        Check "${kind}: uninstalls $round" (($code = Invoke-Setup $uninstall) -eq "0") $code
        for ($i = 0; $i -lt 30 -and (Test-Path $folder); $i++) { Start-Sleep 1 }  # it deletes itself last
        $left = (Test-Path $folder) ? @($folder) + @(Get-ChildItem $folder -Recurse | Select-Object -First 5 -ExpandProperty FullName) : @()
        Check "${kind}: nothing left of the program $round" (-not $left) "$left"
        if ($kind -eq "user") {  # the version for all users keeps every user's data
            $data = $env:APPDATA, $env:LOCALAPPDATA | Join-Path -ChildPath $meta.AppName
            $left = $data | Where-Object { Test-Path $_ } | ForEach-Object { $_; (Get-ChildItem $_ -Recurse | Select-Object -First 5).FullName }
            Check "${kind}: nothing left of the user's data $round" (-not $left) "$left"
        }
        Check "${kind}: gone from Windows' app list $round" (-not (Get-Entries))
        $paths = [Environment]::GetEnvironmentVariable("Path", "User"), [Environment]::GetEnvironmentVariable("Path", "Machine")
        Check "${kind}: gone from PATH $round" (-not ($paths -join ";").Contains($folder))
        if ($round -eq "after the update") {
            Check "${kind}: a first install" (($code = Invoke-Setup $new) -eq "0") $code
            $folder = Test-Installed "$kind, first install" $meta.Version
            Test-Start $folder "$kind, first install"
        }
    }
}

if ($failed) { throw "$($failed.Count) of the installers' checks failed:`n$($failed -join "`n")" }
Write-Host "The installers passed every check."
