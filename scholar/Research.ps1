param(
    [ValidateSet('status','start','stop','run','latest','findings','experiments','download','logs','login','usage','jobs','review')]
    [string]$Action = 'status'
)
$ErrorActionPreference = 'Stop'
$Action = $Action.ToLowerInvariant()
$options = @('-o', 'ClearAllForwardings=yes')
if ($Action -eq 'login') {
    & ssh.exe @options -t merlin 'runuser -u scholar -- /usr/local/bin/codex login --device-auth'
    exit $LASTEXITCODE
}
$command = switch ($Action) {
    'start' { 'systemctl enable --now scholar.target && systemctl list-timers scholar.timer scholar-review.timer scholar-followup.timer scholar-experiments.timer --no-pager' }
    'stop' { 'systemctl disable --now scholar.target && systemctl stop scholar.timer scholar-review.timer scholar-followup.timer scholar-experiments.timer scholar.service scholar-experiments.service scholar-jobs.service scholar-followup.service scholar-review.service' }
    'review' { 'systemctl is-active --quiet scholar.target && systemctl start --no-block scholar-review.service' }
    'run' { 'systemctl is-active --quiet scholar.target && systemctl start --no-block scholar.service && echo "Investigation requested. Check status or logs."' }
    'status' { 'systemctl show scholar.target scholar.service scholar-experiments.service scholar-jobs.service scholar-followup.service scholar-review.service -p Id -p ActiveState -p SubState -p Result -p MemoryCurrent --no-pager; systemctl list-timers scholar.timer scholar-review.timer scholar-followup.timer scholar-experiments.timer --no-pager; df -h / /var/lib/scholar/work /var/lib/scholar/work/lab/scratch; df -i / /var/lib/scholar/work /var/lib/scholar/work/lab/scratch; runuser -u scholar -- /usr/local/bin/codex login status 2>&1' }
    'logs' { 'journalctl -u scholar.service -u scholar-followup.service -u scholar-review.service -n 25 --no-pager; journalctl -u scholar-experiments.service -u scholar-jobs.service -n 6 --no-pager' }
    default { "runuser -u scholar -- /usr/bin/python3 -I -B /opt/scholar/control.py $Action" }
}
& ssh.exe @options merlin $command
if ($LASTEXITCODE -ne 0) { throw "Research command failed. Check status and logs." }
if ($Action -eq 'download') {
    $directory = Join-Path $env:LOCALAPPDATA 'MerlinResearch'
    [System.IO.Directory]::CreateDirectory($directory) | Out-Null
    $file = Join-Path $directory ('research-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.zip')
    & scp.exe @options -q 'merlin:/var/lib/scholar/work/records/research.zip' $file
    if ($LASTEXITCODE -ne 0) { throw 'Research download failed.' }
    Write-Output $file
}
