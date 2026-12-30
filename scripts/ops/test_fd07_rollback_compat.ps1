# FD07 self-test: no SSH application is invoked.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$gate = Join-Path $PSScriptRoot 'check_rollback_compat_readonly.ps1'
function Assert-Fd07([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}
foreach ($path in @($gate, $PSCommandPath)) {
    $bytes = [IO.File]::ReadAllBytes($path)
    Assert-Fd07 ($bytes.Length -gt 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191) "Missing UTF-8 BOM: $path"
    $tokens = $null; $errors = $null
    [Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors) | Out-Null
    Assert-Fd07 ($errors.Count -eq 0) "PowerShell parser errors: $errors"
}
$script:sshCalls = 0
function ssh { $script:sshCalls++; throw 'SSH forbidden in FD07 self-test' }
$oldMode = $env:CAT_OPS_TEST_MODE
$tempReport = Join-Path ([IO.Path]::GetTempPath()) ('fd07-' + [Guid]::NewGuid().ToString('N') + '.txt')
try {
    $env:CAT_OPS_TEST_MODE = '1'
    $result = & $gate -SshHost localhost -SshUser fd07 -SshPort 22 -DryRun -TestMode -ReportPath $tempReport
    Assert-Fd07 ($result.DryRun -and $result.ReadOnly -and $result.ExitCode -eq 0) 'DryRun contract failed'
    $sql = $result.ScriptText
    foreach ($required in @('BEGIN TRANSACTION READ ONLY;', 'ROLLBACK;', 'ON_ERROR_STOP=1',
        'flyway_schema_history', 'exit_reason_unknown_to_old8', 'exit_reason_unknown_to_v103',
        'PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED',
        'fill_accounting_pending','position_cleanup','order_settlement_discrepancy',
        'real_running','real_closing','real_held','applied_missing','reported_ne_applied',
        'qty_mismatch','balance_mismatch','closing_without_decided_at',
        'ROLLBACK_COMPAT_OK','STOP_INCOMPATIBLE','STOP_ACTIVE_STATE')) {
        Assert-Fd07 ($sql.Contains($required)) "Missing SQL contract: $required"
    }
    Assert-Fd07 (([regex]::Matches($sql, 'BEGIN TRANSACTION READ ONLY;')).Count -eq 1) 'Expected one read-only transaction'
    Assert-Fd07 (([regex]::Matches($sql, 'ROLLBACK;')).Count -eq 1) 'Expected one rollback'
    Assert-Fd07 ($sql.Contains('psql -X -q -A -t -v ON_ERROR_STOP=1')) 'psql must suppress command tags and ignore user startup files'
    Assert-Fd07 ($sql.Contains(":'latest_version' NOT IN ('103', '104')")) 'V103/V104 schema gate missing'
    $old8 = [regex]::Match($sql, "exit_reason_unknown_to_old8='.*?NOT IN \(([^)]+)\)").Groups[1].Value
    $v103 = [regex]::Match($sql, "exit_reason_unknown_to_v103='.*?NOT IN \(([^)]+)\)").Groups[1].Value
    Assert-Fd07 (($old8.Split(',')).Count -eq 8 -and -not $old8.Contains('ENTRY_REJECTED')) 'Old8 whitelist mismatch'
    Assert-Fd07 (($v103.Split(',')).Count -eq 9 -and $v103.Contains('ENTRY_REJECTED')) 'V103 whitelist mismatch'
    Assert-Fd07 ($sql -notmatch '(?i)\b(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|COMMIT)\b') 'SQL mutation detected'
    Assert-Fd07 ($sql -notmatch '(?i)(realized_pnl|unrealized_pnl|SELECT p\.\*)') 'Protected performance columns queried'
    Assert-Fd07 ([IO.File]::ReadAllText($tempReport) -ceq $sql) 'Report does not match DryRun script'
    foreach ($production in @('yhpapa.iptime.org', 'cat-prod', 'YHPAPA.IPTIME.ORG.')) {
        $blocked = $false
        try { & $gate -SshHost $production -SshUser fd07 -DryRun -TestMode | Out-Null }
        catch { $blocked = $_.Exception.Message -like '*Production target forbidden*' }
        Assert-Fd07 $blocked "Production host not blocked: $production"
    }
    $invalid = $false
    try { & $gate -SshHost 'host;bad' -SshUser fd07 -DryRun | Out-Null }
    catch { $invalid = $_.Exception.Message -like '*Invalid SSH target*' }
    Assert-Fd07 $invalid 'Invalid target not rejected'
    Assert-Fd07 ($script:sshCalls -eq 0) 'SSH was called'
    Write-Output "FD07 PASS: PowerShell $($PSVersionTable.PSVersion); BOM/parser/SQL/DryRun/host guard/report; SSH calls=0"
} finally {
    $env:CAT_OPS_TEST_MODE = $oldMode
    Remove-Item function:ssh -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $tempReport) { Remove-Item -LiteralPath $tempReport }
}
