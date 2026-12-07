[CmdletBinding()]
param(
    [ValidateSet('success', 'decline', 'insufficient')]
    [string]$Outcome = 'success'
)
$ErrorActionPreference = 'Stop'
$amount = if ($Outcome -eq 'insufficient') { 10000.01 } else { 12.50 }
$body = @{ amount_rupees = $amount; simulate_decline = ($Outcome -eq 'decline') } | ConvertTo-Json
$claim = Invoke-RestMethod -Method Post -Uri 'http://localhost:8001/claims' -ContentType application/json -Body $body
$url = "http://localhost:8001/claims/$($claim.id)"
$approval = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$url/approve"
$deadline = [DateTime]::UtcNow.AddSeconds(45)
do {
    $status = Invoke-RestMethod -Uri $url -TimeoutSec 3
    $notices = @(Invoke-RestMethod -Uri "http://localhost:8004/notifications/$($claim.id)" -TimeoutSec 3)
    if (($status.state -in 'refunded','failed') -and $notices[0].outcome -eq $status.state) { break }
    Start-Sleep -Milliseconds 200
} while ([DateTime]::UtcNow -lt $deadline)
$expected = if ($Outcome -eq 'success') { 'refunded' } else { 'failed' }
if ($status.state -ne $expected -or $notices[0].outcome -ne $expected) {
    throw "Claim $($claim.id) expected $expected. Last state $($status.state), reason $($status.failure_reason), notices $($notices | ConvertTo-Json -Compress)."
}
$refundUrl = "http://localhost:8002/refunds/$($claim.id)"
if ($Outcome -eq 'insufficient') {
    if ($status.failure_reason -ne 'Insufficient refund budget') {
        throw "Expected a budget rejection. Actual reason: $($status.failure_reason)"
    }
    try {
        $null = Invoke-RestMethod -Uri $refundUrl -TimeoutSec 3
        throw "Budget rejection unexpectedly created a refund for claim $($claim.id)"
    } catch {
        if ([int]$_.Exception.Response.StatusCode -ne 404) { throw }
    }
} else {
    if ($Outcome -eq 'decline' -and $status.failure_reason -ne 'Simulated refund declined') {
        throw "Expected a provider decline. Actual reason: $($status.failure_reason)"
    }
    $refund = Invoke-RestMethod -Uri $refundUrl -TimeoutSec 3
    $expectedRefund = if ($Outcome -eq 'decline') { 'declined' } else { 'succeeded' }
    if ($refund.outcome -ne $expectedRefund) {
        throw "Expected refund outcome $expectedRefund. Actual outcome: $($refund.outcome)"
    }
}
[pscustomobject]@{
    ClaimId = $claim.id
    ApprovalState = ($approval.Content | ConvertFrom-Json).state
    State = $status.state
    Reason = $status.failure_reason
    Notification = $notices[0].outcome
    TraceId = $approval.Headers['X-Trace-ID']
    AvailableRupees = (Invoke-RestMethod 'http://localhost:8003/budget').available_rupees
}
