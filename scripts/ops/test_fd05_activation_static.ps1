# FD05 운영 진입점 실행 없이 구문·입력 계약·생성 bash만 로컬 검증한다.
$ErrorActionPreference = 'Stop'
$path = Join-Path $PSScriptRoot 'activate_fd05_watchdog_stagec_prod.ps1'
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
Write-Output 'Parser.ParseFile: errors=0'
$count = 0
function Check($Condition, $Message) {
    if (-not $Condition) { throw $Message }
    $script:count++
}
$bytes = [IO.File]::ReadAllBytes($path)
Check ($bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191) 'UTF-8 BOM 누락'
$fn = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'ConvertTo-ExpectedRows' }, $true)
# 운영 진입점은 실행하지 않고 순수 입력 변환 함수만 추출한다.
Invoke-Expression $fn.Extent.Text
Check ((ConvertTo-ExpectedRows @('216','217') @('EMERGENCY_STOPPED','RUNNING') LIVE) -eq "(216,'EMERGENCY_STOPPED'),(217,'RUNNING')") 'ID별 상태 대응 실패'
foreach ($case in @(
    @{Ids=@(); States=@()},
    @{Ids=@('216'); States=@()},
    @{Ids=@('216','217'); States=@('RUNNING')},
    @{Ids=@('216','216'); States=@('RUNNING','RUNNING')},
    @{Ids=@('216;id'); States=@('RUNNING')},
    @{Ids=@('216'); States=@("RUNNING');id")}
)) {
    $rejected = $false
    try { ConvertTo-ExpectedRows $case.Ids $case.States LIVE | Out-Null } catch { $rejected = $true }
    Check $rejected '잘못된 입력을 허용함'
}
$ExpectedComposeSha = '56283f2b32fb13401ebd9b620057802888870d0fac66c3cbe2e4effc7ab9896a'
$ExpectedHead = '2c6ec2ce'
$liveRows = ConvertTo-ExpectedRows @('216') @('EMERGENCY_STOPPED') LIVE
$dynamicRows = ConvertTo-ExpectedRows @('95') @('EMERGENCY_STOPPED') DYNAMIC
foreach ($name in @('sessionAssertions','preflightScript','applyScript')) {
    $assignment = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -eq ('$' + $name) }, $true)
    Invoke-Expression $assignment.Extent.Text
}
$bash = 'C:/Program Files/Git/bin/bash.exe'
foreach ($body in @($preflightScript, $applyScript)) {
    $temp = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($temp, ($body -replace "`r`n", "`n"), (New-Object Text.UTF8Encoding($false)))
        & $bash -n ($temp -replace '\\','/')
        Check ($LASTEXITCODE -eq 0) 'bash -n 실패'
    } finally { Remove-Item -LiteralPath $temp }
}
Check ($applyScript.Contains('WHERE id NOT BETWEEN 522 AND 587')) '보호 PAPER 제외 누락'
Check ($preflightScript.Contains('["git", "diff", "--cached", "--name-only"]')) 'staged 검사 누락'
Check ($applyScript.Contains('if [[ "$BACKEND_PID1" != "java" ]]')) 'PID1 assert 누락'
Check (($applyScript.Split(@('assert_session_states'), [StringSplitOptions]::None).Count - 1) -eq 3) '적용 전후 assert 누락'
Write-Output "로컬 검증 통과: $count, 실패: 0; bash -n: 2/2"
