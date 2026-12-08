<#
.SYNOPSIS
운영 서버 읽기 전용(Read-Only) 실조회 실행 래퍼 (매 세션 ID/PW 대화형 입력).

.EXAMPLE
.\scripts\ops\inspect_prod_readonly.ps1
.\scripts\ops\inspect_prod_readonly.ps1 -Mode ssh
#>
param(
    [ValidateSet("db", "ssh")]
    [string]$Mode = "db",
    [switch]$AllowKey
)

$ErrorActionPreference = "Stop"
$scriptPath = Join-Path $PSScriptRoot "live_readonly_inspect.py"
$pyArgs = @($scriptPath, "--mode", $Mode)
if ($AllowKey) {
    $pyArgs += "--allow-key"
}

& python @pyArgs
exit $LASTEXITCODE
