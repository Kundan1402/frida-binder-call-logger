# Start frida-server on the emulator, log the test app's Binder calls, tap its button, make the report.
# Needs: emulator running (google_apis image, so "adb root" works), test app installed.
param([string]$Package = 'com.example.insecurenotes', [int]$Seconds = 40)
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUNBUFFERED = '1'

if ((& $adb shell id -u) -ne '0') { & $adb root | Out-Null; Start-Sleep 3; & $adb wait-for-device }   # restarting adbd drops the connection, so only if needed
if (-not (& $adb shell pidof frida-server)) {
    $server = @('..\tools\frida-server-16.7.19-x86_64', '.\frida-server-16.7.19-x86_64') | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $server) { throw 'frida-server-16.7.19-x86_64 not found. See Setup in README.md' }
    & $adb push $server /data/local/tmp/frida-server | Out-Null
    & $adb shell chmod 755 /data/local/tmp/frida-server
    # redirect everything, otherwise "adb shell" waits forever
    & $adb shell "nohup /data/local/tmp/frida-server >/dev/null 2>&1 </dev/null &"
    Start-Sleep 3
}
Write-Host "frida-server pid: $(& $adb shell pidof frida-server)"

$p = Start-Process python -ArgumentList 'logger.py', $Package, '--seconds', $Seconds `
     -RedirectStandardOutput run.out -RedirectStandardError run.err -PassThru -WindowStyle Hidden
Start-Sleep 18

# find the "Call system services" button on screen and tap it
& $adb shell uiautomator dump /sdcard/ui.xml | Out-Null
$ui = "$(& $adb shell cat /sdcard/ui.xml)"
if ($ui -match '(?i)text="Call system services[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"') {
    $x = [int](([int]$Matches[1] + [int]$Matches[3]) / 2); $y = [int](([int]$Matches[2] + [int]$Matches[4]) / 2)
    Write-Host "tapping the button at $x,$y"; & $adb shell input tap $x $y
} else { Write-Host "button not found on screen" }

if (-not $p.WaitForExit(($Seconds + 40) * 1000)) { $p.Kill(); Write-Host "logger did not stop in time" }
Get-Content run.err -Tail 15
Get-Content run.out -TotalCount 6
Write-Host "..."
Get-Content run.out -Tail 25

