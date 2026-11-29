# 测试flash速率这里8192是flah 8Mib的上限
# $t = Measure-Command {
#     pt save -r 0x10000000 0x10800000 NUL -t bin | Out-Host
# }
# '{0:F2} 秒，{1:F0} KiB/s' -f $t.TotalSeconds, (8192 / $t.TotalSeconds)

param(
    [ValidatePattern('^COM[0-9]+$')]
    [string]$PortName
)

$picotool = Join-Path $PSScriptRoot 'picotool.exe'
Set-Alias -Name pt -Value $picotool -Scope Global
(Get-Alias pt).Definition

function Test-MagxBootsel {
    # 没有 RP2350 处于 BOOTSEL 模式时，picotool 会返回非零退出码。
    $PSNativeCommandUseErrorActionPreference = $false
    & $picotool info -d --vid 0x2e8a --pid 0x000f *> $null
    return ($LASTEXITCODE -eq 0)
}

$inBootsel = Test-MagxBootsel
if (-not $inBootsel) {
    $ports = @([System.IO.Ports.SerialPort]::GetPortNames() |
        Where-Object { $_ -match '^COM[0-9]+$' } |
        Sort-Object -Property { [int]$_.Substring(3) } -Unique)
    if (-not $ports.Count) {
        Write-Warning 'No RP2350 in BOOTSEL and no serial ports found. Check the USB connection.'
    } elseif (-not $PortName) {
        Write-Host 'Available serial ports:'
        for ($i = 0; $i -lt $ports.Count; $i++) {
            Write-Host ('  {0}. {1}' -f ($i + 1), $ports[$i])
        }
        do {
            $choice = (Read-Host 'Select the MAGX port by number or COM name [Enter to skip]').Trim()
            if (-not $choice) { break }

            $number = 0
            if ([int]::TryParse($choice, [ref]$number) -and $number -ge 1 -and $number -le $ports.Count) {
                $PortName = $ports[$number - 1]
            } elseif ($choice -in $ports) {
                $PortName = $choice.ToUpperInvariant()
            } else {
                Write-Warning 'Select one of the listed serial ports.'
            }
        } until ($PortName)
        if (-not $PortName) { Write-Host 'Left the device in its current mode.' }
    } elseif ($PortName -notin $ports) {
        Write-Warning "No RP2350 in BOOTSEL and $PortName is not available. Check the USB connection or run without -PortName to choose a port."
    }
}

if (-not $inBootsel -and $PortName -in $ports) {
    $answer = Read-Host "RP2350 is not in BOOTSEL. Enter BOOTSEL via $PortName at 1200 baud? Stop MAGX sampling first [y/N]"
    if ($answer -match '^\s*y(es)?\s*$') {
        $port = [System.IO.Ports.SerialPort]::new($PortName, 1200)
        $openError = $null
        try {
            $port.Open()
        } catch {
            $cause = $_.Exception.GetBaseException()
            if ($cause -is [System.UnauthorizedAccessException] -or
                $cause.HResult -in @(0x80070020, 0x80070021, 0x800700AA)) {
                throw [System.InvalidOperationException]::new(
                    "Cannot open ${PortName}: the port is in use or access was denied. Stop MAGX sampling or close the app using the port, then retry.",
                    $cause)
            }
            # 板子重启时，USB 串口可能在 Open() 返回前消失。
            $openError = $cause.Message
        } finally {
            $port.Dispose()
        }

        $timer = [System.Diagnostics.Stopwatch]::StartNew()
        do {
            $inBootsel = Test-MagxBootsel
            if (-not $inBootsel) { Start-Sleep -Milliseconds 250 }
        } until ($inBootsel -or $timer.Elapsed.TotalSeconds -ge 6)

        if ($inBootsel) {
            Write-Host 'RP2350 entered BOOTSEL mode.'
        } else {
            Write-Warning "picotool could not detect RP2350 BOOTSEL after trying $PortName. Check the cable and close any app using the port."
            if ($openError) { Write-Warning $openError }
        }
    } else {
        Write-Host 'Left the device in its current mode.'
    }
}

$buildDir = Join-Path $PSScriptRoot 'build'
$firmware = Join-Path $buildDir 'MAGX.uf2'

# 显示常用命令速查表。

@"

Common commands (run one at a time):
  pt help                          Show help
  Get-ChildItem "$buildDir" -Filter *.uf2
                                   List firmware files on this PC

With the board in BOOTSEL mode:
  pt info -d                       Show the connected chip and flash size
  pt info -a                       Show detailed device and firmware info
  pt partition info                Show the board's partition table
  pt bdev ls                       List on-board files (requires a recognized filesystem)

  pt load -u -v -x "$firmware"
                                   Flash MAGX, verify, and reboot
  pt verify "$firmware"
                                   Compare the board with the local file without writing
  pt reboot -a                     Exit BOOTSEL without flashing

"@
