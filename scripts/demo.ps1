[CmdletBinding()]
param(
    [ValidateSet('success', 'decline', 'insufficient')]
    [string]$Outcome = 'success'
)
$ErrorActionPreference = 'Stop'
$amount = if ($Outcome -eq 'insufficient') { 1000001 } else { 1250 }
$body = @{ amount_paise = $amount; simulate_decline = ($Outcome -eq 'decline') } | ConvertTo-Json
$claim = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8001/claims' -ContentType application/json -Body $body
$url = "http://127.0.0.1:8001/claims/$($claim.id)"
$approval = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$url/approve"
$deadline = [DateTime]::UtcNow.AddSeconds(45)
do {
    $status = Invoke-RestMethod -Uri $url -TimeoutSec 3
    $notices = @(Invoke-RestMethod -Uri "http://127.0.0.1:8004/notifications/$($claim.id)" -TimeoutSec 3)
    if (($status.state -in 'refunded','failed') -and $notices[0].outcome -eq $status.state) { break }
    Start-Sleep -Milliseconds 200
} while ([DateTime]::UtcNow -lt $deadline)
$expected = if ($Outcome -eq 'success') { 'refunded' } else { 'failed' }
if ($status.state -ne $expected -or $notices[0].outcome -ne $expected) {
    throw "Claim $($claim.id) expected $expected. Last state $($status.state), reason $($status.failure_reason), notices $($notices | ConvertTo-Json -Compress)."
}
[pscustomobject]@{
    ClaimId = $claim.id
    ApprovalState = ($approval.Content | ConvertFrom-Json).state
    State = $status.state
    Reason = $status.failure_reason
    Notification = $notices[0].outcome
    TraceId = $approval.Headers['X-Trace-ID']
    AvailablePaise = (Invoke-RestMethod 'http://127.0.0.1:8003/budget').available_paise
}
