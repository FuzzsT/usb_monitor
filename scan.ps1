$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$devices = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\VID_*' })
$keys = @('DEVPKEY_Device_LastArrivalDate','DEVPKEY_Device_DriverInfPath','DEVPKEY_Device_DriverVersion','DEVPKEY_Device_BusReportedDeviceDesc')
$result = foreach ($d in $devices) {
    $p = @{}
    Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName $keys -ErrorAction SilentlyContinue |
        ForEach-Object { $p[$_.KeyName] = $_.Data }
    $date = $p['DEVPKEY_Device_LastArrivalDate']
    $arrival = if ($date -is [datetime]) { $date.ToUniversalTime().ToString('o') } else { '' }
    $port = ''
    if ($d.Class -eq 'Ports') {
        $path = "HKLM:\SYSTEM\CurrentControlSet\Enum\$($d.InstanceId)\Device Parameters"
        $port = (Get-ItemProperty -LiteralPath $path -Name PortName -ErrorAction SilentlyContinue).PortName
    }
    [pscustomobject]@{
        id = $d.InstanceId
        name = if ($d.FriendlyName) { $d.FriendlyName } else { $p['DEVPKEY_Device_BusReportedDeviceDesc'] }
        category = $d.Class
        status = [string]$d.Status
        arrival = $arrival
        inf = $p['DEVPKEY_Device_DriverInfPath']
        version = $p['DEVPKEY_Device_DriverVersion']
        port = [string]$port
    }
}
ConvertTo-Json -InputObject @($result) -Compress
