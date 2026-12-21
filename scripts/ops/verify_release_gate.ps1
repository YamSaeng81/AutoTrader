<#
.SYNOPSIS
    FD09 원커맨드 릴리즈 게이트 자동 검증 스크립트 (읽기 전용 검증, 운영 접속·환경 변경 없음)

.DESCRIPTION
    운영 증분 배포 또는 커밋 전 아래 릴리즈 게이트를 자동으로 점검하고 요약(선택 시 JSON 리포트)을 출력한다.
      G1. Git 작업 트리 · 금지 산출물(.env/백업/키/번들/캐시 노출) 점검
      G2. 변경 텍스트 민감정보(시크릿·개인키·실제 토큰) 정적 스캔
      G3. 서버 쉘 스크립트(scripts/ops/*.sh) 순수 LF 줄바꿈 + PowerShell(*.ps1) AST 구문 검증
      G4. Stage-C Compose SHA 교차 일관성(deploy_incremental ↔ activate_fd05) 및 N03 체크섬 기록
      G5. Grafana 대시보드 JSON 유효성 · 패널 ID 유일성 · gridPos 비겹침 검증
      G6. Python 오프라인 연구 테스트(pytest, 외부 네트워크 0건)
      G7. Backend 핵심 회귀 스위트(Gradle) + Frontend(vitest · tsc · build)
      G8. 운영 실행 경계·전체 PS1 BOM·PS5.1 파서·롤백 계약 (실제 SSH 0회)
      G9. Git 전체 추적 파일 금지 산출물·민감정보·운영 셸 LF
    -OnlyOpsGate는 G8/G9만 실행한다. 기존 SkipGradle/SkipFrontend/SkipPython은 유지한다.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "",
    [string]$BaseRef = "HEAD~1",
    [switch]$SkipGradle,
    [switch]$SkipFrontend,
    [switch]$SkipPython,
    [switch]$OnlyOpsGate,
    [string]$ReportPath = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $scriptDir = if (-not [string]::IsNullOrWhiteSpace($PSScriptRoot)) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
    $RepoRoot = (Resolve-Path (Join-Path $scriptDir "..\..")).Path
}

$gates = New-Object System.Collections.Generic.List[object]

function Add-GateResult {
    param(
        [string]$Id,
        [string]$Name,
        [bool]$Passed,
        [string]$Detail,
        [double]$DurationSec
    )
    $status = if ($Passed) { "PASS" } else { "FAIL" }
    $color = if ($Passed) { "Green" } else { "Red" }
    Write-Host ("[{0}] {1} - {2} ({3:N1}s): {4}" -f $status, $Id, $Name, $DurationSec, $Detail) -ForegroundColor $color
    $gates.Add([PSCustomObject]@{
        id = $Id
        name = $Name
        status = $status
        passed = $Passed
        durationSec = [math]::Round($DurationSec, 2)
        detail = $Detail
    })
}

Push-Location $RepoRoot
try {
    $headSha = (git rev-parse --short HEAD).Trim()
    $branch = (git rev-parse --abbrev-ref HEAD).Trim()
    Write-Host "=== FD09 릴리즈 게이트 검증 시작 (HEAD=$headSha, branch=$branch) ===" -ForegroundColor Cyan

    if (-not $OnlyOpsGate) {
    # G1: 금지 산출물 점검
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $statusLines = @(git status --porcelain)
    $forbiddenPatterns = @(
        '(^|/)\.env($|\.)',
        '\.pem$',
        '\.key$',
        '\.p12$',
        '\.bundle$',
        'docker-compose\.prod\.yml\.stagec-',
        'scripts/[^/]+/cache/'
    )
    $forbiddenHits = @()
    foreach ($line in $statusLines) {
        if ($line.Length -lt 4) { continue }
        $rel = $line.Substring(3).Trim()
        if ($rel -match '(^|/)\.env\.example$') { continue }
        foreach ($pat in $forbiddenPatterns) {
            if ($rel -match $pat) {
                $forbiddenHits += $rel
                break
            }
        }
    }
    $sw.Stop()
    Add-GateResult -Id "G1" -Name "금지 산출물·시크릿 파일 노출 차단" `
        -Passed ($forbiddenHits.Count -eq 0) `
        -Detail $(if ($forbiddenHits.Count -eq 0) { "위반 0건 (변경 항목 $($statusLines.Count)건)" } else { "금지 파일 감지: $($forbiddenHits -join ', ')" }) `
        -DurationSec $sw.Elapsed.TotalSeconds

    # G2: 변경 텍스트 + 미추적 신규 텍스트 파일 민감정보 정적 스캔
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $diffText = (git diff HEAD) -join "`n"
    $untrackedFiles = @(git ls-files --others --exclude-standard)
    $untrackedSnippets = New-Object System.Collections.Generic.List[string]
    foreach ($uf in $untrackedFiles) {
        if (Test-Path $uf -PathType Leaf) {
            $fi = Get-Item $uf
            if ($fi.Length -le 512KB -and $uf -notmatch '\.(png|jpg|jpeg|gif|ico|gz|zip|jar|pdf)$') {
                $untrackedSnippets.Add((Get-Content $uf -Raw -Encoding UTF8 -ErrorAction SilentlyContinue))
            }
        }
    }
    $scanCorpus = $diffText + "`n" + ($untrackedSnippets -join "`n")
    $secretPatterns = @(
        '-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----',
        'ghp_[A-Za-z0-9]{30,}',
        'sk-[A-Za-z0-9]{32,}',
        'AIza[0-9A-Za-z\-_]{35}'
    )
    $secretHits = @()
    foreach ($pat in $secretPatterns) {
        if ($scanCorpus -match $pat) {
            $secretHits += $pat
        }
    }
    $sw.Stop()
    Add-GateResult -Id "G2" -Name "민감정보(개인키·API 토큰) 정적 스캔" `
        -Passed ($secretHits.Count -eq 0) `
        -Detail $(if ($secretHits.Count -eq 0) { "민감 패턴 0건" } else { "패턴 감지: $($secretHits -join ', ')" }) `
        -DurationSec $sw.Elapsed.TotalSeconds

    # G2B: 변경·신규·최근 커밋($BaseRef..HEAD) 소스/문서의 한글 인코딩 손상(U+FFFD 또는 연속 '?' 문장 깨짐) 정적 점검
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $corruptHits = @()
    $recentCommitFiles = @(git diff --name-only $BaseRef HEAD 2>$null)
    $checkPaths = @(
        $recentCommitFiles + @(git diff --name-only HEAD) + @(git ls-files --others --exclude-standard)
    ) | Sort-Object -Unique | Where-Object {
        $_ -match '\.(ts|tsx|mjs|js|java|py|ps1|md|json)$' -and $_ -ne 'scripts/ops/verify_release_gate.ps1'
    }
    foreach ($cp in $checkPaths) {
        if (-not (Test-Path $cp -PathType Leaf)) { continue }
        $txt = Get-Content $cp -Raw -Encoding UTF8 -ErrorAction SilentlyContinue
        if ($null -ne $txt -and ($txt.Contains([char]0xFFFD) -or $txt -match '(\?{2,}\s+\?{2,}|[가-힣]\?{2,}|\?{2,}[가-힣])')) {
            $corruptHits += $cp
        }
    }
    $sw.Stop()
    Add-GateResult -Id "G2B" -Name "소스·문서 한글 인코딩 손상(깨짐) 차단" `
        -Passed ($corruptHits.Count -eq 0) `
        -Detail $(if ($corruptHits.Count -eq 0) { "인코딩 손상 0건 (점검 $($checkPaths.Count)파일)" } else { "손상 의심 파일: $($corruptHits -join ', ')" }) `
        -DurationSec $sw.Elapsed.TotalSeconds

    # G3: Git 인덱스 기준 쉘 스크립트 순수 LF 및 PowerShell AST 구문 검증
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $crlfShells = @()
    $eolLines = @(git ls-files --eol -- "scripts/ops/*.sh")
    foreach ($line in $eolLines) {
        if ($line -match 'i/crlf') {
            $crlfShells += ($line -split "`t")[-1]
        }
    }
    $psErrors = @()
    Get-ChildItem -Path "scripts\ops" -Filter "*.ps1" -ErrorAction SilentlyContinue | ForEach-Object {
        $tokens = $null
        $errs = $null
        [System.Management.Automation.Language.Parser]::ParseFile($_.FullName, [ref]$tokens, [ref]$errs) | Out-Null
        if ($errs.Count -gt 0) {
            $psErrors += "$($_.Name)($($errs.Count)건)"
        }
    }
    $sw.Stop()
    $g3Ok = ($crlfShells.Count -eq 0 -and $psErrors.Count -eq 0)
    Add-GateResult -Id "G3" -Name "운영 스크립트 Git LF·PowerShell 구문 검증" `
        -Passed $g3Ok `
        -Detail $(if ($g3Ok) { "*.sh 인덱스 LF 및 *.ps1 구문 오류 0건" } else { "CRLF=[$($crlfShells -join ',')] PS1오류=[$($psErrors -join ',')]" }) `
        -DurationSec $sw.Elapsed.TotalSeconds

    # G4: Stage-C Compose SHA 교차 일관성 및 N03 체크섬 기록
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $deployContent = Get-Content "scripts\ops\deploy_incremental_to_prod.ps1" -Raw -Encoding UTF8
    $wdContent = if (Test-Path "scripts\ops\activate_fd05_watchdog_stagec_prod.ps1") {
        Get-Content "scripts\ops\activate_fd05_watchdog_stagec_prod.ps1" -Raw -Encoding UTF8
    } else { "" }
    $deploySha = if ($deployContent -match 'ExpectedComposeSha\s*=\s*"([0-9a-f]{64})"') { $Matches[1] } else { "" }
    $wdSha = if ($wdContent -match 'ExpectedComposeSha\s*=\s*"([0-9a-f]{64})"') { $Matches[1] } else { "" }
    $n03ShHash = if (Test-Path "scripts\ops\daily_check.sh") { (Get-FileHash "scripts\ops\daily_check.sh" -Algorithm SHA256).Hash.Substring(0, 12).ToLower() } else { "missing" }
    $n03SqlHash = if (Test-Path "scripts\ops\daily_checks.sql") { (Get-FileHash "scripts\ops\daily_checks.sql" -Algorithm SHA256).Hash.Substring(0, 12).ToLower() } else { "missing" }
    # 12-18 FD05 활성화 완료 이후 운영 Stage-C compose(0c098dbe...)와 활성화 직전 백업 기준(56283f2b...)을 각각 고정 검증한다.
    $expectedActiveComposeSha = "0c098dbed11fe5a7083a791a3e344358c3a5f7f3af3ebb285811b7019f05c5c8"
    $expectedPreFd05ComposeSha = "56283f2b32fb13401ebd9b620057802888870d0fac66c3cbe2e4effc7ab9896a"
    $g4Ok = ($deploySha -eq $expectedActiveComposeSha) -and ($wdSha -eq $expectedPreFd05ComposeSha) -and ($n03ShHash -ne "missing") -and ($n03SqlHash -ne "missing")
    $sw.Stop()
    Add-GateResult -Id "G4" -Name "Stage-C Compose SHA 일관성 및 N03 해시" `
        -Passed $g4Ok `
        -Detail "active=$($deploySha.Substring(0, [Math]::Min(8, $deploySha.Length)))..., preFd05=$($wdSha.Substring(0, [Math]::Min(8, $wdSha.Length)))..., N03(sh=$n03ShHash, sql=$n03SqlHash)" `
        -DurationSec $sw.Elapsed.TotalSeconds
    # G5: Grafana 대시보드 JSON 및 gridPos 비겹침 검증
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $pyGrafana = @'
import glob, json, sys
def iter_panels(items):
    for p in items or []:
        yield p
        if isinstance(p.get('panels'), list):
            yield from iter_panels(p['panels'])
files = sorted(glob.glob('monitoring/grafana/provisioning/dashboards/*.json'))
if not files:
    print('NO_DASHBOARD_FILES'); sys.exit(1)
total_panels = 0
for f in files:
    data = json.load(open(f, encoding='utf-8'))
    panels = list(iter_panels(data.get('panels', [])))
    ids = [p.get('id') for p in panels]
    if len(ids) != len(set(ids)):
        dups = sorted({i for i in ids if ids.count(i) > 1})
        print(f'DUPLICATE_PANEL_ID in {f}: {dups}'); sys.exit(2)
    occ = {}
    for p in panels:
        gp = p.get('gridPos') or {}
        x, y, w, h = gp.get('x', 0), gp.get('y', 0), gp.get('w', 0), gp.get('h', 0)
        for gx in range(x, x + w):
            for gy in range(y, y + h):
                if (gx, gy) in occ:
                    pid = p.get('id')
                    print(f'OVERLAP in {f}: panel {pid} vs {occ[(gx, gy)]} at ({gx},{gy})')
                    sys.exit(3)
                occ[(gx, gy)] = p.get('id')
    total_panels += len(panels)
print(f'files={len(files)}, panels={total_panels}, overlaps=0')
'@
    $grafanaCheck = $pyGrafana | python -B - 2>&1
    $g5Ok = ($LASTEXITCODE -eq 0)
    $sw.Stop()
    Add-GateResult -Id "G5" -Name "Grafana JSON·ID·gridPos 비겹침 검증" `
        -Passed $g5Ok `
        -Detail (($grafanaCheck | Out-String).Trim()) `
        -DurationSec $sw.Elapsed.TotalSeconds

    # G6: Python 오프라인 연구 테스트
    if (-not $SkipPython) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $pyDirs = @("scripts/d1_trend_study", "scripts/alpha4_tsmom_study", "scripts/alpha5_panic_reversal", "scripts/alpha6_h4_trend", "scripts/alpha7_h4_rs", "scripts/alpha8_h4_pullback", "scripts/alpha9_h4_breadth", "scripts/alpha10_h4_breadth_trail", "scripts/fd14_selector_study") | Where-Object { Test-Path $_ }
        if ($pyDirs.Count -gt 0) {
            $pyOut = & python -B -m pytest -p no:cacheprovider $pyDirs -q 2>&1
            $g6Ok = ($LASTEXITCODE -eq 0)
            $summaryLine = ($pyOut | Select-Object -Last 1)
        } else {
            $g6Ok = $true
            $summaryLine = "대상 디렉터리 없음"
        }
        $sw.Stop()
        Add-GateResult -Id "G6" -Name "Python 오프라인 연구 pytest" `
            -Passed $g6Ok `
            -Detail "$summaryLine" `
            -DurationSec $sw.Elapsed.TotalSeconds
    }

    # G7-A: Backend 핵심 회귀 스위트
    if (-not $SkipGradle) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $gradleCmd = @(
            ":strategy-lib:test",
            "--tests", "com.cryptoautotrader.strategy.h4trend.*",
            ":core-engine:test",
            "--tests", "com.cryptoautotrader.core.risk.CoreEngineNumericalSafetyTest",
            ":exchange-adapter:test",
            "--tests", "com.cryptoautotrader.exchange.upbit.UpbitCandleCollectorInterruptTest",
            "--tests", "com.cryptoautotrader.exchange.upbit.UpbitWebSocketClientReconnectTest",
            "--tests", "com.cryptoautotrader.exchange.upbit.UpbitRestClientRetryTest",
            ":web-api:test",
            "--tests", "com.cryptoautotrader.api.config.SecurityAccessMatrixTest",
            "--tests", "com.cryptoautotrader.api.controller.GlobalExceptionHandlerQueueTest",
            "--tests", "com.cryptoautotrader.api.controller.BacktestAndCsvInputGuardTest",
            "--tests", "com.cryptoautotrader.api.observability.*",
            "--tests", "com.cryptoautotrader.api.service.Fd05HealthBriefingWatchdogTest",
            "--tests", "com.cryptoautotrader.api.service.Fd13ExecutionDriftAndApiTest",
            "--tests", "com.cryptoautotrader.api.service.EngineParityTest",
            "--tests", "com.cryptoautotrader.api.service.EngineBehaviorParityTest",
            "--tests", "com.cryptoautotrader.api.service.Fd12EngineContractParityTest",
            "--tests", "com.cryptoautotrader.api.service.StrategyStrictDeprecatedAndListStatusTest",
            "--tests", "com.cryptoautotrader.api.service.H4TrendExpansionPaperIsolationTest",
            "--tests", "com.cryptoautotrader.api.service.H4TrendExpansionEndToEndFlowTest",
            "--tests", "com.cryptoautotrader.api.repository.BacktestJobRepositoryUpdateQueryTest",
            "--tests", "com.cryptoautotrader.api.service.PaperSessionPromotionServiceTest",
            "--tests", "com.cryptoautotrader.api.service.PaperProtectedSessionStopGuardTest",
            "--tests", "com.cryptoautotrader.api.service.BacktestJobStabilityTest",
            "--tests", "com.cryptoautotrader.api.service.DataCollectionServiceConcurrencyTest",
            "--tests", "com.cryptoautotrader.api.service.StrategyWeightOptimizerEncodingTest"
        )
        & .\gradlew.bat @gradleCmd | Out-Host
        $g7aOk = ($LASTEXITCODE -eq 0)
        $sw.Stop()
        Add-GateResult -Id "G7A" -Name "Backend 핵심 관측·안전·동등성 Gradle 테스트" `
            -Passed $g7aOk `
            -Detail $(if ($g7aOk) { "BUILD SUCCESSFUL" } else { "Gradle exit=$LASTEXITCODE" }) `
            -DurationSec $sw.Elapsed.TotalSeconds
    }

    # G7-B: Frontend node --test + tsc + build
    if (-not $SkipFrontend) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        Push-Location "crypto-trader-frontend"
        try {
            $testFiles = @(
                Get-ChildItem -Path "tests" -Filter "*.test.mjs" -ErrorAction SilentlyContinue
                Get-ChildItem -Path "src\lib" -Filter "*.test.mjs" -ErrorAction SilentlyContinue
            ) | ForEach-Object { $_.FullName }
            & node --test @testFiles | Out-Host
            $rcUnit = $LASTEXITCODE
            & npx tsc --noEmit | Out-Host
            $rcTsc = $LASTEXITCODE
            & npm run build | Out-Host
            $rcBuild = $LASTEXITCODE
            $g7bOk = ($rcUnit -eq 0 -and $rcTsc -eq 0 -and $rcBuild -eq 0)
        } finally {
            Pop-Location
        }
        $sw.Stop()
        Add-GateResult -Id "G7B" -Name "Frontend node --test·tsc·build" `
            -Passed $g7bOk `
            -Detail "unit=$rcUnit, tsc=$rcTsc, build=$rcBuild" `
            -DurationSec $sw.Elapsed.TotalSeconds
    }

    } # Existing G1-G7B remain unchanged in the default mode.

    # G8: Run only local self-tests in a fresh Windows PowerShell 5.1 process.
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $opsIssues = @()
    $ps51 = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if (-not (Test-Path $ps51)) { throw 'G8 requires Windows PowerShell 5.1' }
    if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) {
        throw 'Run this gate with Windows PowerShell 5.1 to validate its parser contract'
    }
    $strictUtf8 = New-Object System.Text.UTF8Encoding($false, $true)
    $opsFiles = @(Get-ChildItem scripts/ops -Filter '*.ps1' -File -Recurse)
    foreach ($file in $opsFiles) {
        $bytes = [IO.File]::ReadAllBytes($file.FullName)
        if ($bytes.Length -lt 3 -or $bytes[0] -ne 239 -or $bytes[1] -ne 187 -or $bytes[2] -ne 191) {
            $opsIssues += "$($file.Name): missing BOM"
        }
        try { $text = $strictUtf8.GetString($bytes) } catch { $opsIssues += "$($file.Name): invalid UTF8"; continue }
        $tokens = $null; $errors = $null
        $null = [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
        if ($errors.Count) { $opsIssues += "$($file.Name): parser errors=$($errors.Count)" }
        if ($text -match '(?im)^\s*\$OutputEncoding\s*=\s*\[System\.Text\.Encoding\]\s*::\s*UTF8\b') {
            $opsIssues += "$($file.Name): prohibited OutputEncoding assignment"
        }
    }
    foreach ($test in @('test_ops_exec_guard.ps1', 'test_fd07_rollback_compat.ps1', 'test_fd16_restore_drill.ps1', 'test_december_evaluation_report.ps1', 'test_ops_readonly_scripts_fd08.ps1', 'test_december_reconciliation_alerts.ps1')) {
        & $ps51 -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "scripts/ops/$test") | Out-Host
        if ($LASTEXITCODE -ne 0) { $opsIssues += "${test}: exit=$LASTEXITCODE" }
    }
    $sw.Stop()
    Add-GateResult 'G8' '운영 실행 경계·BOM·PS5.1 파서·롤백 계약' ($opsIssues.Count -eq 0) `
        $(if ($opsIssues.Count) { $opsIssues -join '; ' } else { "$($opsFiles.Count) ps1 BOM/parser/encoding PASS; local self-tests PASS (real SSH=0)" }) $sw.Elapsed.TotalSeconds

    # G9: Scan every tracked file, including unchanged files. Never print secret values.
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $trackedIssues = @()
    $workingShellCr = 0
    $trackedPaths = @(git -c core.quotepath=false ls-files)
    if ($LASTEXITCODE -ne 0) { throw 'git ls-files failed' }
    foreach ($path in $trackedPaths) {
        if ($path -match '(^|/)\.env($|\.)' -and $path -notmatch '\.(example|sample|template)$' -or
            $path -match '\.(pem|key|p12|pfx)$' -or $path -match '(^|/)(id_rsa|id_ed25519)$') {
            $trackedIssues += "${path}: forbidden artifact"
        }
        if ($path -match '^scripts/ops/.*\.sh$') {
            if (Test-Path -LiteralPath $path -PathType Leaf) {
                $shBytes = [IO.File]::ReadAllBytes((Join-Path $RepoRoot $path))
                if ([Array]::IndexOf($shBytes, [byte]13) -ge 0) { $workingShellCr++ }
            }
        }
        if ($path -match '\.bundle$') {
            if (Test-Path -LiteralPath $path -PathType Leaf) {
                $bText = [Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes((Join-Path $RepoRoot $path)))
                $isChecksumManifest = (Split-Path -Leaf $path) -eq 'SHA256SUMS.bundle' -and
                    $bText.Trim() -match '\A[0-9a-fA-F]{64} [ *][^\r\n]+(?:\r?\n[0-9a-fA-F]{64} [ *][^\r\n]+)*\z'
                if (-not $isChecksumManifest) { $trackedIssues += "${path}: forbidden bundle" }
            }
        }
    }
    $secretPattern = '-----BEGIN (RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{60,}|sk-[A-Za-z0-9]{32,}|AIza[0-9A-Za-z_-]{35}|(UPBIT|BITHUMB|BINANCE)_(ACCESS_KEY|SECRET_KEY|API_KEY|API_SECRET)[[:space:]]*='
    $prevEapG9 = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $candidateFiles = @(git -c core.quotepath=false grep -I -i -l -E -e $secretPattern 2>$null)
    $grepExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEapG9
    if ($grepExit -gt 1) { throw "git grep secret scan failed (exit=$grepExit)" }
    foreach ($path in $candidateFiles) {
        if (-not $path -or -not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        $bytes = [IO.File]::ReadAllBytes((Join-Path $RepoRoot $path))
        $text = [Text.Encoding]::UTF8.GetString($bytes)
        if ($text.IndexOf([char]0) -ge 0) { continue }
        if ($text -match '-----BEGIN (RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----' -or
            $text -match '(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{60,}|sk-[A-Za-z0-9]{32,}|AIza[0-9A-Za-z_-]{35})') {
            $trackedIssues += "${path}: private key/token pattern"
        }
        foreach ($match in [regex]::Matches($text, '(?im)\b(?:UPBIT|BITHUMB|BINANCE)_(?:ACCESS_KEY|SECRET_KEY|API_KEY|API_SECRET)\s*=\s*(?:"([^"\r\n]*)"|''([^''\r\n]*)''|([^\s,#;''"]+))')) {
            $value = ($match.Groups[1].Value + $match.Groups[2].Value + $match.Groups[3].Value).Trim()
            $knownFixture = $value -cin @('rt-access-key', 'rt-secret-key-0123456789abcdef0123456789abcdef',
                'ob-access-key', 'ob-secret-key-0123456789abcdef0123456789abcdef')
            $knownFixture = $knownFixture -or ($path -eq 'docs/evidence/broker-smoke-now2-20261128/test_boundaries.py' -and $value -ceq 'OTHER')
            $scannerExpression = $path -eq 'scripts/security-check.sh' -and $value -ceq '[A-Za-z0-9+/]{20'
            if ($value -and -not $knownFixture -and -not $scannerExpression -and $value -notmatch '^(#|\$|<|\{|your[_ -]|replace|example|sample|dummy|test|fake|changeme|placeholder|xxx)') {
                $trackedIssues += "${path}: exchange credential assignment"
            }
        }
    }
    $indexEol = @(git ls-files --eol -- 'scripts/ops/*.sh')
    if ($LASTEXITCODE -ne 0) { throw 'git EOL scan failed' }
    foreach ($line in $indexEol) {
        if ($line -match 'i/(crlf|mixed)') { $trackedIssues += "$(($line -split "`t")[-1]): index CRLF/mixed" }
    }
    $sw.Stop()
    Add-GateResult 'G9' '추적 파일 금지 산출물·민감정보·셸 Git LF' ($trackedIssues.Count -eq 0) `
        $(if ($trackedIssues.Count) { $trackedIssues -join '; ' } else { "$($trackedPaths.Count) tracked files scanned; violations=0; index shell LF; checkout CR=$workingShellCr" }) $sw.Elapsed.TotalSeconds

    $allPassed = ($gates | Where-Object { -not $_.passed }).Count -eq 0
    $report = [PSCustomObject]@{
        checkedAt = (Get-Date).ToString("o")
        head = $headSha
        branch = $branch
        allPassed = $allPassed
        gates = $gates
    }

    if ($ReportPath) {
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($ReportPath, ($report | ConvertTo-Json -Depth 6) + "`n", $utf8NoBom)
        Write-Host "JSON 리포트 저장: $ReportPath" -ForegroundColor DarkCyan
    }

    if (-not $allPassed) {
        throw "FD09 릴리즈 게이트 실패 항목이 있습니다."
    }
    Write-Host "=== FD09 릴리즈 게이트 전체 PASS! ===" -ForegroundColor Green
} finally {
    Pop-Location
}
