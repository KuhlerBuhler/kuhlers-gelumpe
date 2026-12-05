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
        Write-Host "Suche den Raspberry Pi im Netz $net.0/24 (ein paar Sekunden)..."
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
    if ($hits.Count -eq 1) { Write-Host "Raspberry Pi gefunden: $($hits[0])"; return $hits[0] }
    if ($hits.Count -gt 1) {
        Write-Host "Mehrere Raspberry Pis gefunden:"
        for ($i = 0; $i -lt $hits.Count; $i++) { Write-Host "  $($i + 1)) $($hits[$i])" }
        return $hits[[int](Read-Host "Welcher? (Nummer)") - 1]
    }
    return Read-Host "Kein Raspberry Pi gefunden. Gib seine Adresse ein (steht im Router, z. B. 192.168.1.50)"
}

function Select-Vsb {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $d = New-Object System.Windows.Forms.OpenFileDialog
        $d.Title = "Korgs Original-SYSTEM.VSB für dein Modell wählen"
        $d.Filter = "Firmware (*.VSB)|*.VSB|All files (*.*)|*.*"
        if ($d.ShowDialog() -eq "OK") { return $d.FileName }
    } catch { }
    return (Read-Host "Pfad zu Korgs Original-SYSTEM.VSB").Trim('"')
}

$answer = Read-Host "Bist du gerade auf dem Raspberry Pi (j) oder auf diesem Windows-Computer (n)? [n]"
if ($answer -match "^[yYjJ]") {
    Write-Host "Dann starte auf dem Pi stattdessen:"
    Write-Host "  curl -fsSL $Raw/start.sh -o start.sh && bash start.sh"
    return
}
$hostIp = Select-Pi
if (-not $hostIp) { throw "Keine Adresse, ich höre auf." }
$user = Read-Host "Benutzername auf dem Pi [pi]"
if (-not $user) { $user = "pi" }
$vsb = Select-Vsb
if (-not (Test-Path $vsb)) { throw "Datei nicht gefunden: $vsb" }
if ((Get-Item $vsb).Length -ne 0x200100) {
    throw "Das ist keine SYSTEM.VSB (falsche Größe). Lade Korgs Original-Firmware für dein Modell herunter."
}
$target = "$user@$hostIp"

# Windows ssh has no connection sharing, so it asks for the password twice (copy, then setup and rescue).
Write-Host "Kopiere die SYSTEM.VSB auf den Pi (fragt nach dem Pi-Passwort)..."
scp "$vsb" "${target}:SYSTEM.VSB.upload"
if ($LASTEXITCODE) { throw "Kopieren hat nicht geklappt." }
$cmd = "curl -fsSL $Raw/setup-pi.sh | GELUMPE_BRANCH=$Branch bash && " +
    "mv ~/SYSTEM.VSB.upload ~/kuhlers-gelumpe/tools/jtag/rescue/firmware/SYSTEM.VSB"
if ($env:GELUMPE_DRY -ne "1") {
    $cmd += " && cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh firmware/SYSTEM.VSB"
}
Write-Host "Richte den Pi ein und starte die Rettung (Passwort nochmal)..."
ssh -t $target $cmd
if ($env:GELUMPE_DRY -eq "1") { Write-Host "Probelauf: vor debrick.sh aufgehört." }
