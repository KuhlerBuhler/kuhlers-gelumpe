# Start the electribe JTAG rescue from a Windows 10/11 computer on the same network as the Raspberry Pi.
#   irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.ps1 | iex
# Or double-click start.bat. Set $env:GELUMPE_DRY = "1" to stop before debrick.sh touches the device.
$ErrorActionPreference = "Stop"
$Branch = if ($env:GELUMPE_BRANCH) { $env:GELUMPE_BRANCH } else { "main" }
$Raw = "https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/$Branch/tools/jtag/rescue"
$PiMacs = "^(b8-27-eb|dc-a6-32|e4-5f-01|28-cd-c1|d8-3a-dd|2c-cf-67)"

function Test-Ssh([string]$Ip) {
    $c = New-Object System.Net.Sockets.TcpClient
    try { return $c.ConnectAsync($Ip, 22).Wait(800) -and $c.Connected } catch { return $false } finally { $c.Close() }
}

function Find-Pis {
    $found = @()
    try {
        $ip = [System.Net.Dns]::GetHostAddresses("raspberrypi.local") |
            Where-Object { $_.AddressFamily -eq "InterNetwork" } | Select-Object -First 1
        if ($ip -and (Test-Ssh $ip.IPAddressToString)) { $found += $ip.IPAddressToString }
    } catch { }
    $own = Get-NetIPAddress -AddressFamily IPv4 -PrefixOrigin Dhcp, Manual -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "169.254*" -and $_.IPAddress -ne "127.0.0.1" } | Select-Object -First 1
    if ($own) {
        $net = $own.IPAddress -replace "\.\d+$", ""
        Write-Host "Searching the network $net.0/24 for a Raspberry Pi (a few seconds)..."
        $tasks = @{}
        foreach ($i in 1..254) {
            $c = New-Object System.Net.Sockets.TcpClient
            $tasks["$net.$i"] = @($c, $c.ConnectAsync("$net.$i", 22))
        }
        Start-Sleep -Milliseconds 1500
        $open = @()
        foreach ($k in $tasks.Keys) {
            $c, $t = $tasks[$k]
            if ($t.IsCompleted -and -not $t.IsFaulted -and $c.Connected) { $open += $k }
            $c.Close()
        }
        foreach ($n in Get-NetNeighbor -AddressFamily IPv4 -ErrorAction SilentlyContinue) {
            if ($open -contains $n.IPAddress -and $n.LinkLayerAddress -match $PiMacs) { $found += $n.IPAddress }
        }
    }
    return @($found | Sort-Object -Unique)
}

function Select-Pi {
    $hits = Find-Pis
    if ($hits.Count -eq 1) { Write-Host "Found a Raspberry Pi at $($hits[0])"; return $hits[0] }
    if ($hits.Count -gt 1) {
        Write-Host "Found several Raspberry Pis:"
        for ($i = 0; $i -lt $hits.Count; $i++) { Write-Host "  $($i + 1)) $($hits[$i])" }
        return $hits[[int](Read-Host "Which one? (number)") - 1]
    }
    return Read-Host "No Raspberry Pi found. Type its address (for example 192.168.1.50)"
}

function Select-Vsb {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $d = New-Object System.Windows.Forms.OpenFileDialog
        $d.Title = "Choose your SYSTEM.VSB"
        $d.Filter = "Firmware (*.VSB)|*.VSB|All files (*.*)|*.*"
        if ($d.ShowDialog() -eq "OK") { return $d.FileName }
    } catch { }
    return (Read-Host "Path to your SYSTEM.VSB").Trim('"')
}

$answer = Read-Host "Are you on the Raspberry Pi right now (y), or on this Windows computer (n)? [n]"
if ($answer -match "^[yYjJ]") {
    Write-Host "Then run this on the Pi instead:"
    Write-Host "  curl -fsSL $Raw/start.sh -o start.sh && bash start.sh"
    return
}
$hostIp = Select-Pi
if (-not $hostIp) { throw "No address, stopping." }
$user = Read-Host "User name on the Pi [pi]"
if (-not $user) { $user = "pi" }
$vsb = Select-Vsb
if (-not (Test-Path $vsb)) { throw "File not found: $vsb" }
$target = "$user@$hostIp"

# Windows ssh has no connection sharing, so it asks for the password twice (copy, then setup and rescue).
Write-Host "Copying your SYSTEM.VSB to the Pi (it asks for the Pi password)..."
scp "$vsb" "${target}:SYSTEM.VSB.upload"
if ($LASTEXITCODE) { throw "Copy failed." }
$cmd = "curl -fsSL $Raw/setup-pi.sh | GELUMPE_BRANCH=$Branch bash && " +
    "mv ~/SYSTEM.VSB.upload ~/kuhlers-gelumpe/tools/jtag/rescue/firmware/SYSTEM.VSB"
if ($env:GELUMPE_DRY -ne "1") {
    $cmd += " && cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh firmware/SYSTEM.VSB"
}
Write-Host "Setting up the Pi and starting the rescue (password again)..."
ssh -t $target $cmd
if ($env:GELUMPE_DRY -eq "1") { Write-Host "Dry run: stopped before debrick.sh." }
