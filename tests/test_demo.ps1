# Verify that two different failures cannot satisfy the same demo assertion.
$ErrorActionPreference = 'Stop'
$demo = Join-Path $PSScriptRoot '../scripts/demo.ps1'

function Invoke-WebRequest {
    return @{ Content = '{"state":"budget_pending"}'; Headers = @{} }
}

function Invoke-RestMethod {
    param($Uri, $Method, $Body, $ContentType, $TimeoutSec)
    switch -Wildcard ($Uri) {
        '*/claims' { return @{ id = 'demo' } }
        '*/claims/demo' { return @{ state = 'failed'; failure_reason = $case.Reason } }
        '*/notifications/demo' { return @{ outcome = 'failed' } }
        '*/refunds/demo' { return @{ outcome = 'succeeded' } }
        default { throw "Unexpected request to $Uri" }
    }
}

foreach ($case in @(
    @{ Outcome = 'decline'; Reason = 'Insufficient refund budget'; Message = 'Expected a provider decline*' }
    @{ Outcome = 'decline'; Reason = 'Simulated refund declined'; Message = 'Expected refund outcome declined*' }
    @{ Outcome = 'insufficient'; Reason = 'Insufficient refund budget'; Message = 'Budget rejection unexpectedly created a refund*' }
)) {
    try {
        $null = & $demo $case.Outcome
    } catch {
        if ($_.Exception.Message -notlike $case.Message) { throw }
        continue
    }
    throw "Demo incorrectly passed for $($case.Outcome)"
}
