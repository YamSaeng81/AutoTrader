<#
.SYNOPSIS
    운영 서버(yhpapa.iptime.org) 증분 안전 배포 스크립트 (321ec068 -> 현재 커밋 HEAD)

.DESCRIPTION
    1) 로컬 nerite 작업 트리가 깨끗하고 BaseCommit(기본 be4701d5)의 후손인지 검증 후
       git bundle(BaseCommit..HEAD) 생성
    2) 운영 서버 1차 SSH 연결 — 번들 인라인 업로드(base64) + 읽기 전용 사전 점검:
       - 서버 HEAD가 BaseCommit과 일치하는지 확인
       - 추적 수정 파일이 docker-compose.prod.yml 1개뿐인지 확인
       - docker-compose.prod.yml Stage-C SHA-256(56283f2b... — FD03·FD06 활성화 반영) 확인
       - 실자금 열린 포지션(OPEN/CLOSING) = 0 및 미결 주문(PENDING/INTENT_READY/SUBMITTING/UNKNOWN/SUBMITTED/PARTIAL_FILLED) = 0 강제
       - 미추적/무시 파일(.gitignore 포함)과 신규 커밋 경로 충돌 0건 검증
        - Flyway 최신 버전(V103) 확인
    3) 사용자 최종 승인('YES') 후 2차 SSH 연결(총 SSH 2회로 포트 1822 연속 접속 제한 회피):
       - docker-compose.prod.yml을 docker-compose.prod.yml.bak-inc로 백업
       - bundle 체크아웃 후 Stage-C docker-compose.prod.yml 그대로 복원 (SHA-256 불변 검증)
       - backend, frontend만 빌드 및 재기동 (db/db-backup/redis/prometheus/grafana 무중단, -t 90)
    4) 사후 자동 검증:
       - /actuator/health UP, frontend 3000 응답, backend PID 1 프로세스(java) 확인,
         compose SHA-256, 127.0.0.1 포트 바인딩, LIVE #216 & DYNAMIC #95 RUNNING 유지 및 모의투자 세션 수 확인
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "C:\Users\SangJoon_Lee\orca\workspaces\crypto-auto-trader\nerite",
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$BaseCommit = "538214f6",
    [string]$ExpectedComposeSha = "0c098dbed11fe5a7083a791a3e344358c3a5f7f3af3ebb285811b7019f05c5c8",
    [switch]$FrontendOnly,
    [switch]$SkipUpload
)

$ErrorActionPreference = "Stop"

$remoteBundle = "/tmp/prod_inc.bundle"
$localBundle = Join-Path $env:TEMP "prod_inc.bundle"

function Invoke-RemoteBash {
    param(
        [Parameter(Mandatory = $true)][string]$ScriptText,
        [Parameter(Mandatory = $true)][string]$RemoteTempPath
    )
    $lf = $ScriptText -replace "`r`n", "`n"
    if (-not $lf.EndsWith("`n")) { $lf += "`n" }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($lf))
    $remoteCmd = "tr -d '\r\n' | base64 -d > $RemoteTempPath && bash $RemoteTempPath; rc=`$?; rm -f $RemoteTempPath; exit `$rc"
    $b64 | & ssh -p $SshPort "${SshUser}@${SshHost}" $remoteCmd | Out-Host
    return $LASTEXITCODE
}

Push-Location $RepoRoot
try {
    $headSha = (git rev-parse HEAD).Trim()
    $headShort = (git rev-parse --short HEAD).Trim()
    $dirtyTracked = git status --short --untracked-files=no
    if ($dirtyTracked) {
        throw "로컬 nerite에 커밋되지 않은 추적 파일 변경이 있습니다. 먼저 커밋한 뒤 실행하세요:`n$dirtyTracked"
    }

    git merge-base --is-ancestor $BaseCommit HEAD
    if ($LASTEXITCODE -ne 0) {
        throw "로컬 HEAD($headShort)가 운영 기준($BaseCommit)의 후손이 아닙니다. 배포를 중단합니다."
    }

    if ($headSha.StartsWith($BaseCommit)) {
        throw "로컬 HEAD($headShort)가 이미 운영 기준($BaseCommit)과 동일합니다. 배포할 새 커밋이 없습니다."
    }

    if ($FrontendOnly) {
        $backendChanged = @(git diff --name-only "${BaseCommit}..HEAD" | Where-Object {
            $_ -match '^(web-api|core-engine|strategy-lib|exchange-adapter)/src/main/' -or
            $_ -match '^web-api/Dockerfile$' -or
            $_ -match '^(build\.gradle|settings\.gradle)$'
        })
        if ($backendChanged.Count -gt 0) {
            throw "-FrontendOnly 모드는 백엔드 프로덕션 변경이 0건일 때만 허용됩니다. 변경된 백엔드 파일:`n$($backendChanged -join "`n")"
        }
        Write-Host "[안전 확인] -FrontendOnly: 백엔드 프로덕션(src/main·Dockerfile·gradle) 변경 0건 확인 → backend 무중단, frontend만 빌드·재기동합니다." -ForegroundColor Green
    }

    Write-Host "=== [1/4] 로컬 git bundle 생성 ($BaseCommit..$headShort) ===" -ForegroundColor Cyan
    $bundleUploadBlock = ""
    if (-not $SkipUpload) {
        if (Test-Path $localBundle) { Remove-Item -Force $localBundle }
        git bundle create $localBundle "${BaseCommit}..HEAD"
        if ($LASTEXITCODE -ne 0) { throw "git bundle create 실패" }
        $bundleBytes = [System.IO.File]::ReadAllBytes($localBundle)
        if ($bundleBytes.Length -gt 5MB) {
            throw "증분 번들 크기($([math]::Round($bundleBytes.Length / 1MB, 2)) MB)가 5MB를 초과합니다. 대용량 파일 포함 여부를 확인하세요."
        }
        $bundleSizeKb = [math]::Round($bundleBytes.Length / 1KB, 1)
        $bundleB64 = [Convert]::ToBase64String($bundleBytes, [System.Base64FormattingOptions]::InsertLineBreaks)
        $bundleUploadBlock = @"
echo "=== 0. 증분 git bundle 인라인 수신 (${bundleSizeKb} KB) ==="
cat <<'__PROD_INC_BUNDLE_B64__' | tr -d '\r\n' | base64 -d > "`$BUNDLE_PATH"
$bundleB64
__PROD_INC_BUNDLE_B64__
ls -lh "`$BUNDLE_PATH"
"@
        Write-Host "번들 생성 완료: $localBundle (${bundleSizeKb} KB, target=$headShort — 사전 점검 SSH 연결에 통합 전송)" -ForegroundColor Green
    } else {
        Write-Host "업로드 생략 (-SkipUpload: 서버 $remoteBundle 재사용)" -ForegroundColor Yellow
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "=== [2/4] 운영 서버 번들 전송 + 사전 안전 점검 (SSH #1/2, DB READ ONLY) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$preflightScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
TARGET_SHA="$headSha"
BASE_COMMIT="$BaseCommit"
EXPECTED_COMPOSE_SHA="$ExpectedComposeSha"
BUNDLE_PATH="$remoteBundle"
$bundleUploadBlock
"@ + @'

echo "=== 1. 서버 git HEAD, 수정 파일 목록, 번들 무결성 확인 ==="
ACTUAL_HEAD=$(git rev-parse --short HEAD)
echo "ACTUAL_HEAD=$ACTUAL_HEAD (expected prefix=$BASE_COMMIT)"
if [[ "$ACTUAL_HEAD" != "$BASE_COMMIT"* ]]; then
  echo "ABORT: 서버 HEAD($ACTUAL_HEAD)가 예상($BASE_COMMIT)과 다릅니다." >&2
  exit 10
fi

UNEXPECTED_MODS=$(python3 - <<'PY'
import subprocess
allowed = {"docker-compose.prod.yml"}
mods = [
    line for line in subprocess.check_output(
        ["git", "diff", "--name-only"], text=True
    ).splitlines() if line.strip()
]
unexpected = [m for m in mods if m not in allowed]
if unexpected:
    print("\n".join(unexpected))
PY
)
if [[ -n "$UNEXPECTED_MODS" ]]; then
  echo "ABORT: 예상(docker-compose.prod.yml) 외 추적 파일 수정 발견:" >&2
  echo "$UNEXPECTED_MODS" >&2
  exit 11
fi
echo "MODIFIED_TRACKED_CHECK=OK"

git bundle verify "$BUNDLE_PATH"

echo ""
echo "=== 2. docker-compose.prod.yml Stage-C SHA-256 확인 ==="
ACTUAL_COMPOSE_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "ACTUAL_COMPOSE_SHA=$ACTUAL_COMPOSE_SHA"
if [[ "$ACTUAL_COMPOSE_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
  echo "ABORT: docker-compose.prod.yml SHA가 예상 Stage-C 값($EXPECTED_COMPOSE_SHA)과 다릅니다." >&2
  exit 12
fi

echo ""
echo "=== 3. 실자금 열린 포지션 및 미결 주문 안전 검사 (READ ONLY) ==="
POS_LINE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F'|' -c "
BEGIN TRANSACTION READ ONLY;
SELECT
  (SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING')),
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED'));
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+$' | head -n 1)
OPEN_POS=$(echo "$POS_LINE" | cut -d'|' -f1)
UNRES_ORD=$(echo "$POS_LINE" | cut -d'|' -f2)
echo "OPEN_POS=$OPEN_POS, UNRESOLVED_ORDERS=$UNRES_ORD"
if [[ "$OPEN_POS" != "0" || "$UNRES_ORD" != "0" ]]; then
  echo "ABORT: 실자금 열린 포지션($OPEN_POS) 또는 미결 주문($UNRES_ORD)이 존재해 배포를 중단합니다." >&2
  exit 13
fi

echo ""
echo "=== 4. 미추적/무시 파일과 신규 커밋 경로 충돌 점검 ==="
git fetch --no-tags "$BUNDLE_PATH" "+HEAD:refs/tmp/inc_preview"
CONFLICTS=$(python3 - <<'PY'
import subprocess
new_files = set(subprocess.check_output(
    ["git", "diff", "--name-only", "--diff-filter=A", "HEAD", "refs/tmp/inc_preview"],
    text=True
).splitlines())
untracked = set(subprocess.check_output(
    ["git", "ls-files", "--others"], text=True
).splitlines())
overlap = sorted(new_files & untracked)
if overlap:
    print("\n".join(overlap))
PY
)
git update-ref -d refs/tmp/inc_preview
if [[ -n "$CONFLICTS" ]]; then
  echo "ABORT: 미추적/무시 파일과 신규 커밋 경로 충돌:" >&2
  echo "$CONFLICTS" >&2
  exit 14
fi
echo "UNTRACKED_CONFLICTS=0"

echo ""
echo "=== 5. Flyway 최신 버전 및 진행 중인 백테스트 Job 확인 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT installed_rank, version, description, success
  FROM flyway_schema_history ORDER BY installed_rank DESC LIMIT 3;
SELECT id, job_type, status, timeframe, completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress
  FROM backtest_job WHERE status IN ('RUNNING','PENDING') ORDER BY id DESC;
COMMIT;
SQL

echo "PREFLIGHT_OK"
'@

$tmpPre = "/tmp/inc_preflight_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rcPre = Invoke-RemoteBash -ScriptText $preflightScript -RemoteTempPath $tmpPre
if ($rcPre -ne 0) {
    throw "사전 점검에서 중단되었습니다 (exit=$rcPre). 서버 파일과 DB는 변경되지 않았습니다."
}

Write-Host ""
Write-Host "사전 안전 점검(포지션 0 / 미결 0 / Stage-C SHA 일치 / 충돌 0) 통과!" -ForegroundColor Green
$confirmTarget = if ($FrontendOnly) { "frontend만 재빌드·재기동(backend 무중단)" } else { "backend/frontend를 재빌드·재기동" }
$confirm = Read-Host "운영 서버를 $BaseCommit -> $headShort 으로 전환하고 $confirmTarget 할까요? (진행하려면 YES 입력)"
if ($confirm -ne "YES") {
    Write-Host "사용자가 배포를 취소했습니다. 서버 상태는 변경되지 않았습니다." -ForegroundColor Yellow
    exit 0
}

Write-Host "SSH 연속 접속 제한 회피를 위해 20초 대기..." -ForegroundColor DarkGray
Start-Sleep -Seconds 20

Write-Host ""
Write-Host "=== [3/4] 운영 서버 코드 전환 + Stage-C compose 보존 + backend/frontend 재빌드·재기동 (SSH #2/2) ===" -ForegroundColor Cyan
Write-Host "※ 빌드(backend Gradle + frontend Next.js)에 약 3~5분 걸릴 수 있습니다." -ForegroundColor Yellow
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다." -ForegroundColor Yellow

$deployServices = if ($FrontendOnly) { "frontend" } else { "backend frontend" }
$deployScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
TARGET_SHA="$headSha"
EXPECTED_COMPOSE_SHA="$ExpectedComposeSha"
BUNDLE_PATH="$remoteBundle"
DEPLOY_SERVICES="$deployServices"
"@ + @'

echo "=== 1. 직전 실자금 포지션/미결 최종 재확인 ==="
POS_LINE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F'|' -c "
BEGIN TRANSACTION READ ONLY;
SELECT
  (SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING')),
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED'));
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+$' | head -n 1)
if [[ "$POS_LINE" != "0|0" ]]; then
  echo "ABORT: 배포 직전 재확인에서 포지션/미결($POS_LINE) 발생. 중단합니다." >&2
  exit 21
fi

echo "=== 2. Stage-C compose 백업 후 신규 HEAD 체크아웃 ==="
cp -p docker-compose.prod.yml docker-compose.prod.yml.bak-inc
git checkout -- docker-compose.prod.yml
git fetch --no-tags "$BUNDLE_PATH" "+HEAD:refs/tmp/inc_target"
git checkout "$TARGET_SHA"
git update-ref -d refs/tmp/inc_target
rm -f "$BUNDLE_PATH"

echo "=== 3. Stage-C docker-compose.prod.yml 그대로 복원 및 SHA 검증 ==="
cp -p docker-compose.prod.yml.bak-inc docker-compose.prod.yml
RESTORED_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "RESTORED_COMPOSE_SHA=$RESTORED_SHA"
if [[ "$RESTORED_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
  echo "ABORT: 복원된 compose SHA가 예상값과 다릅니다!" >&2
  exit 22
fi

echo "=== 4. Docker 이미지 빌드 ($DEPLOY_SERVICES) ==="
docker compose -f docker-compose.prod.yml build $DEPLOY_SERVICES

echo "=== 5. 재기동 ($DEPLOY_SERVICES — 나머지 컨테이너 무중단, graceful 90s) ==="
docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 $DEPLOY_SERVICES

echo "=== 6. backend /actuator/health 기동 대기 (최대 120초) ==="
HEALTH_OK=0
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8080/actuator/health 2>/dev/null | grep -q '"UP"'; then
    HEALTH_OK=1
    echo "Backend UP (${i}회차 확인)"
    break
  fi
  sleep 3
done
if [[ "$HEALTH_OK" != "1" ]]; then
  echo "ERROR: Backend가 120초 내 UP이 되지 않았습니다. 최근 로그:" >&2
  docker compose -f docker-compose.prod.yml logs --tail=60 backend >&2
  exit 23
fi

echo "=== 7. 사후 검증 (HEAD / compose SHA / PID 1 / 포트 / 실거래·모의 세션) ==="
echo "NEW_HEAD=$(git rev-parse --short HEAD)"
echo "BACKEND_PID1=$(docker compose -f docker-compose.prod.yml exec -T backend cat /proc/1/comm 2>/dev/null | tr -d '\r\n' || echo unknown)"
sha256sum docker-compose.prod.yml
docker compose -f docker-compose.prod.yml ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"
FRONTEND_OK=0
FRONTEND_CODE="000"
for i in $(seq 1 15); do
  FRONTEND_CODE=$(curl -sS -o /dev/null -w "%{http_code}" http://127.0.0.1:3000/ 2>/dev/null || echo "000")
  if [[ "$FRONTEND_CODE" =~ ^(200|301|302|307|308)$ ]]; then
    FRONTEND_OK=1
    echo "FRONTEND_HTTP=$FRONTEND_CODE (${i}회차 확인)"
    break
  fi
  sleep 2
done
if [[ "$FRONTEND_OK" != "1" ]]; then
  echo "ERROR: Frontend가 30초 내 정상 응답하지 않았습니다 (last=$FRONTEND_CODE)." >&2
  docker compose -f docker-compose.prod.yml logs --tail=40 frontend >&2
  exit 24
fi

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;
SELECT count(*) AS paper_running FROM paper_trading.virtual_balance WHERE status = 'RUNNING';
COMMIT;
SQL

echo "=== 증분 운영 배포 및 검증 완료! ==="
'@

$tmpDep = "/tmp/inc_deploy_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rcDep = Invoke-RemoteBash -ScriptText $deployScript -RemoteTempPath $tmpDep
if ($rcDep -ne 0) {
    Write-Host ""
    Write-Host "배포 중 오류 발생! 필요 시 서버 롤백 명령:" -ForegroundColor Red
    Write-Host "  cd ~/crypto_trader/AutoTrader && git checkout -- docker-compose.prod.yml && git checkout $BaseCommit && cp -p docker-compose.prod.yml.bak-inc docker-compose.prod.yml && docker compose -f docker-compose.prod.yml build backend frontend && docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend frontend" -ForegroundColor Yellow
    throw "운영 배포 실패 (exit=$rcDep)"
}

Write-Host ""
Write-Host "=== [4/4] 전체 배포 완료! ($BaseCommit -> $headShort) ===" -ForegroundColor Green
