<#
.SYNOPSIS
    Phase 2 병합본(엔진 정합성 + M15 기본화 + 전략 25종 정비 + 581994e6 안전장치 + Flyway V98)
    운영 서버(yhpapa.iptime.org) 안전 배포 스크립트

.DESCRIPTION
    1) 로컬 nerite HEAD가 운영 581994e6의 후손인지 검증 후 git bundle(581994e6..HEAD) 생성·업로드
    2) 운영 서버 읽기 전용 사전 점검:
       - 실자금 열린 포지션(OPEN/CLOSING) = 0 및 미결 주문(PENDING/SUBMITTED/PARTIAL) = 0 강제
       - 추적 수정 파일이 예상 3파일(compose + Dynamic/Live EXCHANGE_DOWN 패치) 이내인지 정확 검증
       - docker-compose.prod.yml Stage-C SHA-256(55f50594...) 확인
       - git bundle 무결성 검증 및 미추적/무시 파일(.gitignore 포함)과 신규 커밋 경로 충돌 0건 검증
    3) 사용자 최종 승인('YES') 후:
       - docker-compose.prod.yml.bak-phase2 및 기존 EXCHANGE_DOWN 패치 diff/테스트를 backups/ 아래에 백업
       - 운영 581994e6 로컬 패치 3파일 정리 후 bundle 체크아웃 (운영 미추적 증거 파일은 절대 삭제 안 함)
       - Stage-C 하드닝(4개 이미지 다이제스트 5곳 + 5432/8080/3001 -> 127.0.0.1) 자동 재적용 및 diff 출력
       - backend, frontend 빌드 후 backend/frontend/db-backup만 재기동 (db/redis/prometheus/grafana 무중단)
    4) 사후 자동 검증:
       - /actuator/health UP, frontend 3000 응답, Flyway V96/V97/V98 성공, Prometheus UP,
         LIVE #216 & DYNAMIC #95 RUNNING, 모의투자 RUNNING 세션 수, 127.0.0.1 포트 바인딩
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "C:\Users\SangJoon_Lee\orca\workspaces\crypto-auto-trader\nerite",
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$BaseCommit = "581994e6",
    [switch]$SkipUpload
)

$ErrorActionPreference = "Stop"

$remoteBundle = "/tmp/phase2_prod.bundle"
$localBundle = Join-Path $env:TEMP "phase2_prod.bundle"

function Invoke-RemoteBash {
    <#
    .SYNOPSIS
        UTF-8(BOM 없음) + LF 스크립트를 순수 ASCII base64로 인코딩해 stdin 파이프로 전송하고
        원격 임시 파일로 디코딩 후 실행한다. (PowerShell \r\n·BOM 주입 및 ssh 명령줄 길이 제한 원천 차단)
    #>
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

    Write-Host "=== [1/4] 로컬 git bundle 생성 및 업로드 ($BaseCommit..$headShort) ===" -ForegroundColor Cyan
    if (-not $SkipUpload) {
        if (Test-Path $localBundle) { Remove-Item -Force $localBundle }
        git bundle create $localBundle "${BaseCommit}..HEAD"
        if ($LASTEXITCODE -ne 0) { throw "git bundle create 실패" }
        $bundleSizeMb = [math]::Round((Get-Item $localBundle).Length / 1MB, 2)
        Write-Host "번들 생성 완료: $localBundle (${bundleSizeMb} MB, target=$headShort)" -ForegroundColor Green
        Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow
        & scp -P $SshPort $localBundle "${SshUser}@${SshHost}:${remoteBundle}"
        if ($LASTEXITCODE -ne 0) { throw "scp 업로드 실패 (exit=$LASTEXITCODE)" }
        Write-Host "SSH 연속 접속 제한 회피를 위해 5초 대기..." -ForegroundColor DarkGray
        Start-Sleep -Seconds 5
    } else {
        Write-Host "업로드 생략 (-SkipUpload: 서버 $remoteBundle 재사용)" -ForegroundColor Yellow
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "=== [2/4] 운영 서버 사전 안전 점검 및 드라이런 (파일/DB 변경 없음) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다." -ForegroundColor Yellow

$preflightScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
TARGET_SHA="$headSha"
BASE_COMMIT="$BaseCommit"
BUNDLE_PATH="$remoteBundle"
"@ + @'

echo "=== 1. 서버 git HEAD, 수정 파일 목록, 번들 무결성 확인 ==="
ACTUAL_HEAD=$(git rev-parse --short HEAD)
echo "ACTUAL_HEAD=$ACTUAL_HEAD (expected prefix=$BASE_COMMIT)"
if [[ "$ACTUAL_HEAD" != "$BASE_COMMIT"* ]]; then
  echo "ABORT: 서버 HEAD($ACTUAL_HEAD)가 예상($BASE_COMMIT)과 다릅니다." >&2
  exit 10
fi

# 추적 수정 파일이 예상 3파일(compose + EXCHANGE_DOWN 패치 2파일) 이내인지 정확 검증
UNEXPECTED_MODS=$(python3 - <<'PY'
import subprocess
allowed = {
    "docker-compose.prod.yml",
    "web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java",
    "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java",
}
mods = [
    line for line in subprocess.check_output(
        ["git", "diff", "--name-only"], text=True
    ).splitlines() if line.strip()
]
staged = [
    line for line in subprocess.check_output(
        ["git", "diff", "--cached", "--name-only"], text=True
    ).splitlines() if line.strip()
]
unexpected = sorted((set(mods) | set(staged)) - allowed)
for f in unexpected:
    print(f)
PY
)
if [ -n "$UNEXPECTED_MODS" ]; then
  echo "ABORT: 예상하지 못한 추적 파일 수정이 발견되었습니다:" >&2
  echo "$UNEXPECTED_MODS" >&2
  exit 15
fi
echo "MODIFIED_TRACKED_CHECK=OK (예상 3파일 이내)"

if [ ! -f "$BUNDLE_PATH" ]; then
  echo "ABORT: 번들 파일 없음: $BUNDLE_PATH" >&2
  exit 11
fi
git bundle verify "$BUNDLE_PATH"

echo "=== 2. docker-compose.prod.yml Stage-C SHA-256 확인 ==="
EXPECTED_COMPOSE_SHA="55f5059421341182b3c73d7ee9ac366102b89379f29f50eb143e6db1f2920cb0"
ACTUAL_COMPOSE_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "ACTUAL_COMPOSE_SHA=$ACTUAL_COMPOSE_SHA"
if [ "$ACTUAL_COMPOSE_SHA" != "$EXPECTED_COMPOSE_SHA" ]; then
  echo "ABORT: docker-compose.prod.yml SHA-256 불일치 (expected=$EXPECTED_COMPOSE_SHA)" >&2
  exit 12
fi

echo "=== 3. 실자금 열린 포지션 및 미결 주문 안전 검사 (READ ONLY) ==="
COUNTS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -Atc "
SELECT
  (SELECT count(*) FROM position WHERE status IN ('OPEN','CLOSING') AND session_kind IN ('LIVE','DYNAMIC')) || ',' ||
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','SUBMITTED','PARTIAL'));
" < /dev/null)
OPEN_POS="${COUNTS%,*}"
UNRESOLVED="${COUNTS#*,}"
echo "OPEN_POS=$OPEN_POS, UNRESOLVED_ORDERS=$UNRESOLVED"
if [ "$OPEN_POS" != "0" ] || [ "$UNRESOLVED" != "0" ]; then
  echo "ABORT: 실자금 열린 포지션 또는 미결 주문이 있어 배포를 중단합니다." >&2
  exit 13
fi

echo "=== 4. 미추적·무시 파일(.gitignore 포함)과 신규 커밋 경로 충돌 여부 점검 ==="
git fetch --no-tags "$BUNDLE_PATH" HEAD:refs/tmp/phase2_preview 2>&1
CONFLICTS=$(python3 - <<'PY'
import subprocess
# --exclude-standard 를 빼서 .gitignore 대상(*.log 등)까지 모두 충돌 검사
untracked_all = set(subprocess.check_output(
    ["git", "ls-files", "--others"], text=True
).splitlines())
# 기존 운영 패치 1파일(DynamicExchangeDownTest.java)은 Phase 2에 100% 포함되어 의도적으로 교체됨
untracked_all.discard("web-api/src/test/java/com/cryptoautotrader/api/service/DynamicExchangeDownTest.java")
target_files = set(subprocess.check_output(
    ["git", "ls-tree", "-r", "--name-only", "refs/tmp/phase2_preview"], text=True
).splitlines())
overlap = sorted(untracked_all & target_files)
for f in overlap:
    print(f)
PY
)
git update-ref -d refs/tmp/phase2_preview
if [ -n "$CONFLICTS" ]; then
  echo "ABORT: 운영 미추적/무시 파일이 신규 커밋 추적 경로와 겹칩니다:" >&2
  echo "$CONFLICTS" >&2
  exit 14
fi
echo "UNTRACKED_CONFLICTS=0 (운영 scripts/prospective/·backups/ 안전 보존 확인)"

echo "=== 5. Flyway 현재 최신 버전 확인 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -c "
SELECT installed_rank, version, description, success
FROM flyway_schema_history
WHERE version ~ '^[0-9]+$' AND version::int >= 94
ORDER BY installed_rank DESC;
" < /dev/null
echo "PREFLIGHT_OK"
'@

$ecPre = Invoke-RemoteBash -ScriptText $preflightScript -RemoteTempPath "/tmp/phase2_preflight.sh"
if ($ecPre -ne 0) {
    throw "사전 점검에서 중단되었습니다 (exit=$ecPre). 서버 파일과 DB는 변경되지 않았습니다."
}

Write-Host ""
Write-Host "=== 배포 요약 ===" -ForegroundColor Yellow
Write-Host "  - 대상 커밋      : $headShort (Phase 2 병합본, $BaseCommit 안전장치 + 엔진정합성 + M15 + 전략25종 + Flyway V98)"
Write-Host "  - 재빌드/재기동  : backend, frontend, db-backup (db/redis/prometheus/grafana 무중단 유지)"
Write-Host "  - 하드닝 보존    : Stage-C 이미지 다이제스트 5곳 + 5432/8080/3001 -> 127.0.0.1 자동 재적용"
Write-Host "  - 패치 백업      : ~/phase2_patch_bak_581994e6/ 에 기존 EXCHANGE_DOWN diff·테스트 저장"
Write-Host "  - 보존 대상      : LIVE #216, DYNAMIC #95, 모의투자 66세션(522~587), scripts/prospective/, backups/"
Write-Host ""
$confirm = Read-Host "위 내용으로 운영 서버 배포(체크아웃 + 빌드 + 재기동)를 진행하려면 'YES'를 입력하세요"
if ($confirm -ne "YES") {
    Write-Host "사용자 취소 — 서버는 변경되지 않았습니다." -ForegroundColor Yellow
    exit 0
}

Write-Host ""
Write-Host "=== [3/4] 운영 서버 코드 전환 + Stage-C compose 재적용 + 빌드/재기동 ===" -ForegroundColor Cyan
Write-Host "※ 빌드(backend Gradle + frontend Next.js)에 약 3~5분 걸릴 수 있습니다." -ForegroundColor Yellow

$deployScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
TARGET_SHA="$headSha"
BUNDLE_PATH="$remoteBundle"
"@ + @'

echo "=== 1. 직전 실자금 포지션/미결 최종 재확인 ==="
COUNTS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -Atc "
SELECT
  (SELECT count(*) FROM position WHERE status IN ('OPEN','CLOSING') AND session_kind IN ('LIVE','DYNAMIC')) || ',' ||
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','SUBMITTED','PARTIAL'));
" < /dev/null)
if [ "$COUNTS" != "0,0" ]; then
  echo "ABORT: 직전 재확인에서 포지션/미결 감지($COUNTS). 중단합니다." >&2
  exit 20
fi

echo "=== 2. compose 및 기존 EXCHANGE_DOWN 패치 백업 후 Phase 2 체크아웃 ==="
cp -p docker-compose.prod.yml docker-compose.prod.yml.bak-phase2
PATCH_BAK_DIR="$HOME/phase2_patch_bak_581994e6"
mkdir -p "$PATCH_BAK_DIR"
git diff -- web-api/ > "$PATCH_BAK_DIR/exchange_down_web_api.diff"
if [ -f web-api/src/test/java/com/cryptoautotrader/api/service/DynamicExchangeDownTest.java ]; then
  cp -p web-api/src/test/java/com/cryptoautotrader/api/service/DynamicExchangeDownTest.java \
        "$PATCH_BAK_DIR/DynamicExchangeDownTest.java"
fi
echo "PATCH_BACKUP_SAVED=$PATCH_BAK_DIR/"

# 581994e6 로컬 패치 3파일은 Phase 2 병합본에 100% 포함되어 있으므로 정리 후 체크아웃
git checkout -- docker-compose.prod.yml \
  web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java \
  web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java
rm -f web-api/src/test/java/com/cryptoautotrader/api/service/DynamicExchangeDownTest.java

git fetch --no-tags "$BUNDLE_PATH" HEAD
git checkout FETCH_HEAD
NEW_HEAD=$(git rev-parse HEAD)
echo "CHECKED_OUT_HEAD=$NEW_HEAD"
if [ "$NEW_HEAD" != "$TARGET_SHA" ]; then
  echo "ABORT: 체크아웃된 커밋($NEW_HEAD)이 대상($TARGET_SHA)과 다릅니다." >&2
  exit 21
fi

echo "=== 3. docker-compose.prod.yml Stage-C 하드닝(다이제스트 5곳 + 127.0.0.1 포트 3곳) 재적용 ==="
python3 - <<'PYEOF'
import re
from pathlib import Path

p = Path("docker-compose.prod.yml")
src = p.read_text(encoding="utf-8")

image_replacements = [
    ("timescale/timescaledb:latest-pg15", "timescale/timescaledb@sha256:b26180320dea45a27190318903f63cc2839f190315663a53b6429a937dd02196"),
    ("grafana/grafana:latest", "grafana/grafana@sha256:83749231c3835e390a3144e5e940203e42b9589761f20ef3169c716e734ad505"),
    ("prom/prometheus:latest", "prom/prometheus@sha256:5550dc63da361dc30f6fe02ac0e4dfc736ededfef3c8d12a634db04a67824d78"),
    ("redis:7-alpine", "redis@sha256:8b81dd37ff027bec4e516d41acfbe9fe2460070dc6d4a4570a2ac5b9d59df065"),
]

out = src
for old, new in image_replacements:
    cnt = out.count(old)
    if cnt == 0:
        raise SystemExit(f"ABORT: 이미지 태그 미발견: {old}")
    out = out.replace(old, new)
    print(f"[IMAGE] {old} -> digest ({cnt}곳)")

port_patterns = [
    ("5432", r'([-\s]+)["\']?(?:0\.0\.0\.0:)?5432:5432["\']?', r'\1"127.0.0.1:5432:5432"'),
    ("8080", r'([-\s]+)["\']?(?:0\.0\.0\.0:)?8080:8080["\']?', r'\1"127.0.0.1:8080:8080"'),
    ("3001", r'([-\s]+)["\']?(?:0\.0\.0\.0:3001|\$\{GRAFANA_BIND[^}]*\}|3001):3000["\']?', r'\1"127.0.0.1:3001:3000"'),
]

for label, pat, repl in port_patterns:
    out, n = re.subn(pat, repl, out)
    if n == 0:
        raise SystemExit(f"ABORT: 포트 매핑 미발견: {label}")
    print(f"[PORT] {label} -> 127.0.0.1 축소 ({n}곳)")

p.write_text(out, encoding="utf-8")
PYEOF

docker compose -f docker-compose.prod.yml config --quiet
echo "=== docker-compose.prod.yml DIFF (bak-phase2 vs new) ==="
diff -u docker-compose.prod.yml.bak-phase2 docker-compose.prod.yml || true

echo "=== 4. backend + frontend 이미지 빌드 ==="
docker compose -f docker-compose.prod.yml build backend frontend

echo "=== 5. backend + frontend + db-backup 재기동 (KST: $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')) ==="
docker compose -f docker-compose.prod.yml up -d --no-deps backend frontend db-backup

echo "=== 6. backend 헬스 체크 대기 (최대 120초) ==="
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8080/actuator/health 2>/dev/null | grep -q '"status":"UP"'; then
    curl -fsS http://127.0.0.1:8080/actuator/health
    echo ""
    break
  fi
  if [ "$i" -eq 40 ]; then
    echo "ERROR: backend 헬스 체크 타임아웃" >&2
    docker compose -f docker-compose.prod.yml logs --tail=80 backend
    exit 22
  fi
  sleep 3
done

echo "=== 7. frontend 응답 확인 ==="
FE_CODE=$(curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:3000/ || echo "000")
echo "FRONTEND_HTTP_CODE=$FE_CODE"

echo "=== 8. [4/4] 사후 자동 검증 (컨테이너/포트/Flyway/Prometheus/세션) ==="
docker compose -f docker-compose.prod.yml ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"

echo "--- docker-compose.prod.yml 새 SHA-256 ---"
sha256sum docker-compose.prod.yml

echo "--- Prometheus 타겟 상태 ---"
curl -fsS http://127.0.0.1:9091/api/v1/targets 2>/dev/null | grep -oE '"health":"[^"]+"' | head -n 5 || true

echo "--- Flyway V94~V98 이력 ---"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -c "
SELECT installed_rank, version, description, success
FROM flyway_schema_history
WHERE version ~ '^[0-9]+$' AND version::int >= 94
ORDER BY installed_rank DESC;
" < /dev/null

echo "--- 실자금 및 모의투자 RUNNING 세션 현황 ---"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -c "
BEGIN TRANSACTION READ ONLY;
SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, '-', timeframe
FROM dynamic_session WHERE status = 'RUNNING' AND trading_mode = 'REAL';

SELECT count(*) AS paper_running_cnt
FROM paper_trading.virtual_balance
WHERE status = 'RUNNING';
COMMIT;
" < /dev/null

rm -f "$BUNDLE_PATH"
echo "=== Phase 2 운영 배포 및 검증 완료! ==="
'@

$ecDep = Invoke-RemoteBash -ScriptText $deployScript -RemoteTempPath "/tmp/phase2_deploy.sh"
if ($ecDep -ne 0) {
    Write-Host ""
    Write-Host "배포 중 오류 발생! 필요 시 서버에서 롤백 절차(기존 EXCHANGE_DOWN 패치 포함 복원):" -ForegroundColor Red
    Write-Host "  cd ~/crypto_trader/AutoTrader && git checkout -- docker-compose.prod.yml && git checkout $BaseCommit && git apply ~/phase2_patch_bak_581994e6/exchange_down_web_api.diff && cp -p ~/phase2_patch_bak_581994e6/DynamicExchangeDownTest.java web-api/src/test/java/com/cryptoautotrader/api/service/ && cp -p docker-compose.prod.yml.bak-phase2 docker-compose.prod.yml && docker compose -f docker-compose.prod.yml build backend frontend && docker compose -f docker-compose.prod.yml up -d --no-deps backend frontend db-backup" -ForegroundColor Yellow
    throw "운영 배포 실패 (exit=$ecDep)"
}

Write-Host ""
Write-Host "=== 전체 완료! 출력된 Flyway V98 상태, 포트 바인딩, LIVE #216 / DYNAMIC #95 / PAPER 66세션을 확인하세요 ===" -ForegroundColor Green
