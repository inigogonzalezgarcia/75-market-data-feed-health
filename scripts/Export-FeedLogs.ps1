<#
.SYNOPSIS
    Reads the logs of the market data distribution servers and of the applications that consume them, and writes the
    disconnections to connections.csv for Market Data Feed Health. Read-only: it only reads log files.

.DESCRIPTION
    Each line with a timestamp that matches -DownPattern starts a disconnection for that component; the next line that
    matches -UpPattern ends it. One row per disconnection: Start, Source, Component, DurationS, Event, Note.

    The default patterns cover the usual wording:
      - Bloomberg API session events (SessionConnectionDown / SessionConnectionUp, ServiceDown / ServiceUp);
      - LSEG Real-Time SDK channel and stream events (CHANNEL_DOWN / CHANNEL_UP, Data State: Suspect / Ok);
      - plain "connection lost" / "reconnected" lines.
    Log formats change between products and versions: run it on one day you know and compare with what happened before
    relying on it, and pass your own -DownPattern / -UpPattern if needed.

.EXAMPLE
    .\Export-FeedLogs.ps1 -Path D:\logs\bpipe -Source Bloomberg -Component bpipe-mad-01 -Since 2026-12-01 -Out data\connections.csv
    .\Export-FeedLogs.ps1 -Path \\ads-mad-02\logs -Source LSEG -Component ads-mad-02 -Since 2026-12-01 -Out data\connections.csv -Append
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string[]] $Path,
    [Parameter(Mandatory)] [ValidateSet('LSEG', 'Bloomberg')] [string] $Source,
    [Parameter(Mandatory)] [string] $Component,
    [datetime] $Since = (Get-Date).Date.AddDays(-7),
    [string] $Filter = '*.log',
    [string] $DownPattern = 'SessionConnectionDown|ServiceDown|CHANNEL_DOWN|Data State: Suspect|connection (lost|down|closed)|disconnected',
    [string] $UpPattern = 'SessionConnectionUp|ServiceUp|CHANNEL_UP|Data State: Ok|connection (up|restored|established)|reconnected',
    [string] $Out = 'connections.csv',
    [switch] $Append
)

$stamp = '^\D{0,3}(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})'
$files = Get-ChildItem -Path $Path -Filter $Filter -File -Recurse -ErrorAction Stop |
    Where-Object { $_.LastWriteTime -ge $Since } | Sort-Object LastWriteTime
Write-Verbose "$($files.Count) log files since $($Since.ToString('yyyy-MM-dd'))"

$rows = New-Object System.Collections.Generic.List[object]
$down = $null
$note = ''
foreach ($f in $files) {
    foreach ($line in [System.IO.File]::ReadLines($f.FullName)) {
        $m = [regex]::Match($line, $stamp)
        if (-not $m.Success) { continue }
        $t = [datetime]::Parse($m.Groups[1].Value.Replace('T', ' '), [Globalization.CultureInfo]::InvariantCulture)
        if ($t -lt $Since) { continue }
        if ($null -eq $down -and $line -match $DownPattern) {
            $down = $t
            $note = ($line.Substring($m.Length).Trim() -replace '\s+', ' ')
            if ($note.Length -gt 120) { $note = $note.Substring(0, 120) }
        }
        elseif ($null -ne $down -and $line -match $UpPattern) {
            $rows.Add([pscustomobject]@{
                Start     = $down.ToString('yyyy-MM-dd HH:mm:ss')
                Source    = $Source
                Component = $Component
                DurationS = [math]::Round(($t - $down).TotalSeconds)
                Event     = 'Disconnect'
                Note      = $note
            })
            $down = $null
        }
    }
}
if ($null -ne $down) {
    Write-Warning "$Component was still down at the end of the logs (since $($down.ToString('yyyy-MM-dd HH:mm:ss'))): not written"
}

if ($Append -and (Test-Path $Out)) {
    $rows | Export-Csv -Path $Out -NoTypeInformation -Encoding UTF8 -Append
}
else {
    $rows | Export-Csv -Path $Out -NoTypeInformation -Encoding UTF8
}
Write-Host "$($rows.Count) disconnections of $Component written to $Out"
