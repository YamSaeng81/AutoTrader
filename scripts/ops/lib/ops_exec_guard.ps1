# 공통 운영 실행 경계 (Windows PowerShell 5.1).
function Initialize-OpsUtf8Console {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
}

# 입력 검증과 시험 중 운영 대상 차단은 DryRun에서도 생략하지 않는다.
function Assert-OpsTargetSafe {
    param([string]$SshHost, [string]$SshUser, [int]$SshPort, [switch]$TestMode)
    if ($SshHost -notmatch '^[a-zA-Z0-9._-]+$' -or $SshUser -notmatch '^[a-zA-Z0-9._-]+$' -or $SshPort -lt 1 -or $SshPort -gt 65535) { throw 'Invalid SSH target' }
    if ($TestMode -or $env:CAT_OPS_TEST_MODE -eq '1') {
        $blocked = @('yhpapa.iptime.org', 'cat-prod', $env:PROD_SSH_HOST) | Where-Object { $_ }
        if ($blocked -contains $SshHost.TrimEnd('.')) { throw 'Production target forbidden in test mode' }
    }
}

# 시험 바이너리는 명시한 가짜 디렉터리의 Application만 허용한다.
# 시스템 경로 denylist와 별도로 디렉터리 allowlist를 강제하여 다른 설치 경로도 차단한다.
function Assert-OpsFakeBinaryInPath {
    param([ValidateSet('ssh','docker')][string]$Binary = 'ssh', [string]$ExpectedDirectory = $env:CAT_OPS_TEST_BIN_DIR, [switch]$TestMode)
    if (-not ($TestMode -or $env:CAT_OPS_TEST_MODE -eq '1')) { return }
    $command = Get-Command $Binary -ErrorAction Stop
    $path = $command.Source
    if ($command.CommandType -ne 'Application' -or -not $path -or $path -match '(?i)([\\/]System32[\\/]|[\\/](usr|bin|sbin)[\\/]bin[\\/]|^/(usr/)?(local/)?s?bin/|[\\/]Git[\\/]usr[\\/]bin[\\/]|[\\/]Docker[\\/](Docker[\\/])?resources[\\/]bin[\\/])') { throw "Real or untrusted $Binary resolved: $path" }
    if (-not $ExpectedDirectory) { throw 'Test binary directory required' }
    $root = [IO.Path]::GetFullPath($ExpectedDirectory).TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
    if (-not [IO.Path]::GetFullPath($path).StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { throw "Binary outside test directory: $path" }
}

# 한 SSH 안에서 no-BOM UTF-8 본문을 복원하고 임시 파일을 실행/정리한다.
# ReadOnly는 호출 계약의 기록이며 임의 Bash 코드의 의미를 정적으로 검증하지 않는다.
function Invoke-OpsRemoteBashReadOnly {
    [CmdletBinding()]
    param([Parameter(Mandatory=$true)][string]$ScriptText,
          [string]$RemoteTempPath = ('/tmp/ops_report_' + [Guid]::NewGuid().ToString('N') + '.sh'),
          [string]$SshHost, [string]$SshUser, [int]$SshPort = 22, [switch]$DryRun, [switch]$TestMode)
    Assert-OpsTargetSafe -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -TestMode:$TestMode
    if ($RemoteTempPath -notmatch '^/tmp/[a-zA-Z0-9._-]+$') { throw 'Unsafe remote temporary path' }
    $lf = $ScriptText -replace "`r`n", "`n"
    if (-not $lf.EndsWith("`n")) { $lf += "`n" }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $b64 = [Convert]::ToBase64String($utf8.GetBytes($lf))
    $remoteCmd = "tr -d '\r\n' | base64 -d > $RemoteTempPath && bash $RemoteTempPath; rc=`$?; rm -f $RemoteTempPath; exit `$rc"
    $result = [pscustomobject]@{ ExitCode=0; Output=''; ExecutedAtKst=([DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(9)).ToString('yyyy-MM-dd HH:mm:ss zzz')); Host=$SshHost; ReadOnly=$true; DryRun=[bool]$DryRun; RemoteCommand=$remoteCmd; ScriptText=$lf }
    if ($DryRun) { return $result }
    Assert-OpsFakeBinaryInPath -Binary ssh -TestMode:$TestMode
    Initialize-OpsUtf8Console
    $previous = $ErrorActionPreference
    $previousEncoding = $OutputEncoding
    try {
        $OutputEncoding = $utf8
        $ErrorActionPreference = 'Continue'
        $output = $b64 | & ssh -p $SshPort "${SshUser}@${SshHost}" $remoteCmd 2>&1
        $result.ExitCode = $LASTEXITCODE
        $result.Output = (($output | ForEach-Object { $_.ToString() }) -join "`n")
    } finally { $ErrorActionPreference = $previous; $OutputEncoding = $previousEncoding }
    return $result
}

# PS provider 문맥에서 상대경로를 해석하고 파일시스템에 no-BOM UTF-8로 저장한다.
function Save-OpsReportUtf8 {
    param([Parameter(Mandatory=$true)][string]$Path, [AllowEmptyString()][string]$Text)
    $resolved = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    $parent = Split-Path -Parent $resolved
    if ($parent -and -not (Test-Path -LiteralPath $parent)) { [IO.Directory]::CreateDirectory($parent) | Out-Null }
    [IO.File]::WriteAllText($resolved, $Text, (New-Object System.Text.UTF8Encoding($false)))
    return $resolved
}