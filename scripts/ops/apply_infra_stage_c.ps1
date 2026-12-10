<#
.SYNOPSIS
    운영 기반 정비(인프라 단계 C) 원샷 안전 실행 스크립트 (2026-12-08)

.DESCRIPTION
    1) 로컬 nerite 저장소 pytest 검증 및 보완 문서/테스트 5개 파일 git commit
    2) SSH(yhpapa.iptime.org:1822, OpenSSH 대화형 인증·비밀번호 무저장)로 서버 접속 후:
       - 사전 안전 검사: 실자금 LIVE/DYNAMIC RUNNING 세션 0건, 보유/미결 0건 확인 (위반 시 즉시 중단)
       - docker-compose.prod.yml SHA-256(338d8a15...15bf) 일치 확인 및 bak-20261208 백업
       - image 5줄(실측 RepoDigests) + ports 3줄(5432/8080/3001 -> 127.0.0.1)만 최소 수정
       - docker compose config --quiet 및 diff -u 출력 후 최종 승인(y/N)
       - 승인 시 저위험 순 컨테이너 재기동(--no-deps --no-build) 및 헬스/Prometheus 검증
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "C:\Users\SangJoon_Lee\orca\workspaces\crypto-auto-trader\nerite",
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$RemoteRepoDir = "crypto_trader/AutoTrader",
    [switch]$SkipLocalCommit,
    [switch]$StopDynamic95
)

$ErrorActionPreference = "Stop"

Write-Host "=== [1/3] 로컬 테스트 및 보완 파일 커밋 ===" -ForegroundColor Cyan
if (-not $SkipLocalCommit) {
    Push-Location $RepoRoot
    try {
        python -m pytest scripts/exit_study/tests/ -q
        if ($LASTEXITCODE -ne 0) { throw "pytest 실패 — 중단합니다." }

        $filesToAdd = @(
            ".gitattributes",
            "docs/INFRA_HARDENING_PLAN_20261208.md",
            "docs/DAILY_SMA20_LARGECAP_REPORT_20261208.md",
            "scripts/exit_study/collect_largecap_unseen.py",
            "scripts/exit_study/tests/test_collect_largecap_unseen.py",
            "scripts/ops/apply_infra_stage_c.ps1"
        )
        git add -- $filesToAdd
        $staged = git diff --cached --name-only
        if ($staged) {
            git commit -m "ops: 인프라 단계 C 원샷 안전 실행 스크립트 및 교차검증 보완 반영"
            Write-Host "로컬 커밋 완료." -ForegroundColor Green
        } else {
            Write-Host "커밋할 변경 사항이 없습니다 (이미 커밋됨)." -ForegroundColor Yellow
        }
    } finally {
        Pop-Location
    }
}

Write-Host ""
Write-Host "=== [2/3] 서버 사전 점검 및 docker-compose.prod.yml 최소 패치 미리보기 ===" -ForegroundColor Cyan
Write-Host "※ 주의: 웹 UI에서 DYNAMIC #95를 먼저 STOP 하셨어야 합니다. (RUNNING이면 자동 중단됩니다)" -ForegroundColor Yellow
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$stopFlag = if ($StopDynamic95) { "1" } else { "0" }
$remotePreviewScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
STOP_DYN_95="$stopFlag"
"@ + @'

if [ "$STOP_DYN_95" = "1" ]; then
  echo "=== 0. DYNAMIC #95 정상 종료 (API 호출) ==="
  TOKEN=$(grep -E '^API_TOKEN=' .env | head -n1 | cut -d= -f2- | tr -d '\r"' || true)
  if [ -n "$TOKEN" ]; then
    curl -fsS -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8080/api/v1/dynamic-sessions/95/stop > /dev/null
  else
    curl -fsS -X POST http://127.0.0.1:8080/api/v1/dynamic-sessions/95/stop > /dev/null
  fi
  echo "DYNAMIC #95 STOP 요청 완료."
  sleep 2
fi

echo "=== 1. 실자금 RUNNING 세션 / 보유 / 미결 안전 검사 ==="
RUNNING_LIVE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -Atc "SELECT count(*) FROM live_trading_session WHERE status='RUNNING' AND session_type='REAL';" < /dev/null)
RUNNING_DYN=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -Atc "SELECT count(*) FROM dynamic_session WHERE status='RUNNING' AND trading_mode='REAL';" < /dev/null)
OPEN_POS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -Atc "SELECT count(*) FROM position p LEFT JOIN live_trading_session l ON p.session_kind='LIVE' AND l.id=p.session_id LEFT JOIN dynamic_session d ON p.session_kind='DYNAMIC' AND d.id=p.session_id WHERE p.status IN ('OPEN','CLOSING') AND (l.session_type='REAL' OR d.trading_mode='REAL');" < /dev/null)
echo "RUNNING_LIVE=$RUNNING_LIVE, RUNNING_DYN_REAL=$RUNNING_DYN, OPEN_POS=$OPEN_POS"
if [ "$RUNNING_LIVE" != "0" ] || [ "$RUNNING_DYN" != "0" ] || [ "$OPEN_POS" != "0" ]; then
  echo "ABORT: 실자금 RUNNING 세션 또는 열린 포지션이 남아 있습니다. #95를 먼저 STOP한 뒤 재실행하세요." >&2
  exit 10
fi

echo "=== 2. docker-compose.prod.yml SHA-256 검증 및 백업 ==="
EXPECTED_SHA="338d8a1564f80eef85032d2af770615ba826b5aebf86acb2f267f956964c15bf"
ACTUAL_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "ACTUAL_SHA=$ACTUAL_SHA"
if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
  echo "ABORT: docker-compose.prod.yml 해시가 실측 원본($EXPECTED_SHA)과 다릅니다." >&2
  exit 11
fi
if [ ! -f docker-compose.prod.yml.bak-20261208 ]; then
  cp -p docker-compose.prod.yml docker-compose.prod.yml.bak-20261208
fi

echo "=== 3. 후보 파일(.staged-20261208) 생성 및 diff 검증 ==="
python3 - <<'PYEOF'
import re
from pathlib import Path

src = Path("docker-compose.prod.yml").read_text(encoding="utf-8")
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

Path("docker-compose.prod.yml.staged-20261208").write_text(out, encoding="utf-8")
PYEOF

docker compose -f docker-compose.prod.yml.staged-20261208 config --quiet
echo "=== DIFF (bak-20261208 vs staged-20261208) ==="
diff -u docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml.staged-20261208 || true

echo "=== 4. backend 로컬 이미지 태그 사전 확인 (U-8) ==="
docker compose -f docker-compose.prod.yml images backend
'@

$remotePreviewScriptUnix = $remotePreviewScript -replace "`r`n", "`n"
$previewB64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($remotePreviewScriptUnix))
ssh -p $SshPort "$SshUser@$SshHost" "echo '$previewB64' | base64 -d > /tmp/stage_c_preview.sh && bash /tmp/stage_c_preview.sh; rc=`$?; rm -f /tmp/stage_c_preview.sh; exit `$rc"
if ($LASTEXITCODE -ne 0) {
    throw "사전 점검 또는 패치 생성 단계에서 중단되었습니다 (exit=$LASTEXITCODE). 서버 설정은 변경되지 않았습니다."
}

Write-Host ""
$confirm = Read-Host "위 diff(image 5줄 + ports 3줄)가 정확합니까? 실제 적용 및 컨테이너 재기동을 진행하려면 'YES'를 입력하세요"
if ($confirm -ne "YES") {
    Write-Host "사용자 취소 — 서버 설정은 변경되지 않았습니다." -ForegroundColor Yellow
    exit 0
}

Write-Host ""
Write-Host "=== [3/3] 단계 C 적용 및 최종 검증 ===" -ForegroundColor Cyan

$remoteApplyScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

mv docker-compose.prod.yml.staged-20261208 docker-compose.prod.yml
docker compose -f docker-compose.prod.yml config --quiet

echo "=== 저위험 순 적용 시작 ==="
docker compose -f docker-compose.prod.yml up -d --no-deps prometheus
docker compose -f docker-compose.prod.yml up -d --no-deps grafana
docker compose -f docker-compose.prod.yml up -d --no-deps db-backup
docker compose -f docker-compose.prod.yml up -d --no-deps redis
docker compose -f docker-compose.prod.yml up -d --no-deps db
sleep 5
echo "=== backend 재기동 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S %Z') ==="
docker compose -f docker-compose.prod.yml up -d --no-deps --no-build backend

echo "=== 헬스 체크 대기 (최대 60초) ==="
for i in $(seq 1 12); do
  if curl -fsS http://127.0.0.1:8080/actuator/health 2>/dev/null; then
    echo ""
    break
  fi
  sleep 5
done

echo "=== 최종 컨테이너 및 포트 상태 ==="
docker compose -f docker-compose.prod.yml ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
echo "=== Prometheus 타겟 상태 ==="
curl -fsS http://127.0.0.1:9091/api/v1/targets | grep -o '"health":"[^"]*"' || true
echo "=== 적용 완료 (새 SHA-256) ==="
sha256sum docker-compose.prod.yml
'@

$remoteApplyScriptUnix = $remoteApplyScript -replace "`r`n", "`n"
$applyB64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($remoteApplyScriptUnix))
ssh -p $SshPort "$SshUser@$SshHost" "echo '$applyB64' | base64 -d > /tmp/stage_c_apply.sh && bash /tmp/stage_c_apply.sh; rc=`$?; rm -f /tmp/stage_c_apply.sh; exit `$rc"
if ($LASTEXITCODE -ne 0) {
    Write-Host "적용 중 오류 발생! 필요 시 서버에서 아래 롤백 명령을 실행하세요:" -ForegroundColor Red
    Write-Host "  cd ~/crypto_trader/AutoTrader && cp -p docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml && docker compose -f docker-compose.prod.yml up -d --no-deps --no-build db backend grafana prometheus db-backup redis" -ForegroundColor Yellow
    exit 1
}

Write-Host ""
Write-Host "=== 단계 C 완료! 출력된 'backend 재기동 시각(KST)'과 포트 표를 기록해 주세요. ===" -ForegroundColor Green
