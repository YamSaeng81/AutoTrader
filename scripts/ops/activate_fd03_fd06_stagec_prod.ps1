<#
.SYNOPSIS
    운영 서버(yhpapa.iptime.org) Stage-C docker-compose.prod.yml에 FD03·FD06 환경변수 2줄 안전 활성화 스크립트

.DESCRIPTION
    1) 사전 점검 (SSH #1/2, 완전 읽기 전용):
       - 서버 코드에 FD03(equity-snapshot) 및 FD06(ignored-currencies) 바인딩이 배포되어 있는지 확인
       - 추적 수정 파일이 docker-compose.prod.yml 1개뿐인지 확인
       - docker-compose.prod.yml SHA-256이 Stage-C 기준값(f4c40a97...)과 일치하는지 확인
       - 추가 대상 2개 키가 아직 없으며 삽입 앵커(SHARED_UNIVERSE_TIMEFRAME)가 정확히 1줄 존재하는지 확인
       - 실자금 열린 포지션(OPEN/CLOSING) = 0, 미결 주문(6종) = 0, 정산 대기(fill_accounting_pending) = 0 강제
       - Flyway V100(session_equity_snapshot)·V101(capital_ledger_event) 적용 확인
    2) 사용자 최종 승인('YES') 후 20초 쿨다운 + 2차 SSH 연결:
       - 직전 포지션/미결/정산대기 0|0|0 최종 재확인
       - 영구 백업 docker-compose.prod.yml.stagec-f4c40a97 생성(기존 존재 시 보존)
       - SHARED_UNIVERSE_TIMEFRAME 바로 아래에 6칸 들여쓰기로 2줄 삽입:
           SESSION_EQUITY_SNAPSHOT_ENABLED: "true"
           ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES: "APENFT"
       - diff가 정확히 +2줄 / -0줄인지 자동 검증 + `docker compose config --quiet` 구문 검증(비밀값 미출력)
       - 검증 실패 시 백업에서 즉시 원복 후 중단
       - 새 Stage-C SHA-256 출력 후 재빌드 없이 backend만 `-t 90`으로 1회 재기동
    3) 사후 자동 검증:
       - /actuator/health UP, backend PID 1 = java 확인
       - `printenv`로 활성화 대상 2개 변수 값만 제한 확인(기타 환경변수/비밀값 절대 미출력)
       - LIVE #216 & DYNAMIC #95 RUNNING 및 모의투자 RUNNING 수 확인
       - FD03 스케줄러 초기 수집 대기(실자금 M1 40초, 선택 시 모의 H1 100초) 후
         session_equity_snapshot 행 생성 확인 및 보호 66세션(PAPER #522..587) 0건 강제 검증
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ExpectedComposeSha = "f4c40a978b05f12fa63a5e082421e22fd2a84d74dda53256f83686249064826e",
    [string]$IgnoredCurrencies = "APENFT",
    [switch]$SkipPaperH1Wait
)

$ErrorActionPreference = "Stop"

# 통화 CSV 입력값 엄격 검증 (영대문자·숫자·쉼표만 허용, KRW 단독/포함 차단)
$normalizedCurrencies = ($IgnoredCurrencies.ToUpperInvariant() -replace '\s+', '')
if ($normalizedCurrencies -notmatch '^[A-Z0-9]+(,[A-Z0-9]+)*$') {
    throw "IgnoredCurrencies 형식이 올바르지 않습니다('$IgnoredCurrencies'). 영대문자·숫자·쉼표만 허용됩니다(예: APENFT)."
}
if (($normalizedCurrencies -split ',') -contains 'KRW') {
    throw "KRW는 무시 통화 목록에 포함할 수 없습니다."
}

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

Write-Host "=== [1/3] 운영 서버 FD03·FD06 활성화 사전 안전 점검 (SSH #1/2, READ ONLY) ===" -ForegroundColor Cyan
Write-Host "대상 설정: SESSION_EQUITY_SNAPSHOT_ENABLED=`"true`", ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES=`"$normalizedCurrencies`"" -ForegroundColor DarkCyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$preflightScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
EXPECTED_COMPOSE_SHA="$ExpectedComposeSha"
"@ + @'

echo "=== 1. 서버 HEAD · 코드 배포 여부 · 수정 파일 확인 ==="
ACTUAL_HEAD=$(git rev-parse --short HEAD)
echo "ACTUAL_HEAD=$ACTUAL_HEAD"

if ! grep -q "SESSION_EQUITY_SNAPSHOT_ENABLED" web-api/src/main/resources/application.yml; then
  echo "ABORT: 서버 application.yml에 SESSION_EQUITY_SNAPSHOT_ENABLED 바인딩이 없습니다. 코드 배포를 먼저 완료하세요." >&2
  exit 10
fi
if ! grep -q "ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES" web-api/src/main/resources/application.yml; then
  echo "ABORT: 서버 application.yml에 ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES 바인딩이 없습니다. FD06 백엔드 코드 배포를 먼저 완료하세요." >&2
  exit 11
fi
echo "APP_YML_BINDING_CHECK=OK"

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
  exit 12
fi
echo "MODIFIED_TRACKED_CHECK=OK"

echo ""
echo "=== 2. Stage-C docker-compose.prod.yml SHA-256 및 삽입 앵커 확인 ==="
ACTUAL_COMPOSE_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "ACTUAL_COMPOSE_SHA=$ACTUAL_COMPOSE_SHA"
if [[ "$ACTUAL_COMPOSE_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
  echo "ABORT: docker-compose.prod.yml SHA가 예상 Stage-C 값($EXPECTED_COMPOSE_SHA)과 다릅니다." >&2
  exit 13
fi

python3 - <<'PY'
from pathlib import Path
import sys

text = Path("docker-compose.prod.yml").read_text(encoding="utf-8")
lines = text.splitlines()

for key in ("SESSION_EQUITY_SNAPSHOT_ENABLED", "ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES"):
    if any(key in line for line in lines):
        print(f"ABORT: docker-compose.prod.yml에 이미 {key} 항목이 존재합니다.", file=sys.stderr)
        sys.exit(14)

anchors = [(idx + 1, line) for idx, line in enumerate(lines) if "SHARED_UNIVERSE_TIMEFRAME" in line]
if len(anchors) != 1:
    print(f"ABORT: SHARED_UNIVERSE_TIMEFRAME 앵커 줄이 1개가 아닙니다(발견={len(anchors)}).", file=sys.stderr)
    sys.exit(15)

lineno, anchor_line = anchors[0]
indent = len(anchor_line) - len(anchor_line.lstrip(" "))
if indent != 6:
    print(f"ABORT: 앵커 줄({lineno}) 들여쓰기가 6칸이 아닙니다(실제={indent}).", file=sys.stderr)
    sys.exit(16)

print(f"ANCHOR_CHECK=OK (line={lineno}, indent={indent})")
PY

echo ""
echo "=== 3. 실자금 포지션 · 미결 주문(6종) · 정산대기 · Flyway V100/V101 검사 (READ ONLY) ==="
GUARD_LINE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F'|' -c "
BEGIN TRANSACTION READ ONLY;
SELECT
  (SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING')),
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
  (SELECT count(*) FROM \"order\" WHERE session_kind IN ('LIVE','DYNAMIC') AND fill_accounting_pending = TRUE);
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+\|[0-9]+$' | head -n 1)

OPEN_POS=$(echo "$GUARD_LINE" | cut -d'|' -f1)
UNRES_ORD=$(echo "$GUARD_LINE" | cut -d'|' -f2)
PEND_FILL=$(echo "$GUARD_LINE" | cut -d'|' -f3)
echo "OPEN_POS=$OPEN_POS, UNRESOLVED_ORDERS=$UNRES_ORD, PENDING_FILL_ACCOUNTING=$PEND_FILL"
if [[ "$GUARD_LINE" != "0|0|0" ]]; then
  echo "ABORT: 실자금 열린 포지션/미결 주문/정산 대기가 남아 있어 중단합니다($GUARD_LINE)." >&2
  exit 17
fi

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT installed_rank, version, description, success
  FROM flyway_schema_history WHERE version IN ('100', '101') ORDER BY installed_rank;
SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;
COMMIT;
SQL

echo "ACTIVATION_PREFLIGHT_OK"
'@

$tmpPre = "/tmp/fd03_fd06_pre_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rcPre = Invoke-RemoteBash -ScriptText $preflightScript -RemoteTempPath $tmpPre
if ($rcPre -ne 0) {
    throw "사전 점검에서 중단되었습니다 (exit=$rcPre). 서버 파일과 컨테이너는 변경되지 않았습니다."
}

Write-Host ""
Write-Host "사전 안전 점검(바인딩·SHA·앵커·포지션 0 / 미결 0 / 정산대기 0) 통과!" -ForegroundColor Green
Write-Host "※ 진행 시 docker-compose.prod.yml에 환경변수 2줄을 추가하고 backend 컨테이너를 1회 재기동합니다(LIVE #216·DYNAMIC #95 포함, db/redis/frontend 무중단)." -ForegroundColor Yellow
$confirm = Read-Host "FD03 스냅숏(true) + FD06 외부제외($normalizedCurrencies)를 운영 서버에 활성화할까요? (진행하려면 YES 입력)"
if ($confirm -ne "YES") {
    Write-Host "사용자가 활성화를 취소했습니다. 서버 상태는 변경되지 않았습니다." -ForegroundColor Yellow
    exit 0
}

Write-Host "SSH 연속 접속 제한 회피를 위해 20초 대기..." -ForegroundColor DarkGray
Start-Sleep -Seconds 20

$waitPaperFlag = if ($SkipPaperH1Wait) { "0" } else { "1" }

Write-Host ""
Write-Host "=== [2/3] Stage-C compose 2줄 추가 · 검증 · backend 재기동 · 사후 검증 (SSH #2/2) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다." -ForegroundColor Yellow

$applyScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
EXPECTED_COMPOSE_SHA="$ExpectedComposeSha"
IGNORED_CURRENCIES="$normalizedCurrencies"
WAIT_PAPER_H1="$waitPaperFlag"
"@ + @'

BACKUP_FILE="docker-compose.prod.yml.stagec-f4c40a97"

echo "=== 1. 직전 실자금 포지션 · 미결 주문 · 정산대기 최종 재확인 ==="
GUARD_LINE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F'|' -c "
BEGIN TRANSACTION READ ONLY;
SELECT
  (SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING')),
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
  (SELECT count(*) FROM \"order\" WHERE session_kind IN ('LIVE','DYNAMIC') AND fill_accounting_pending = TRUE);
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+\|[0-9]+$' | head -n 1)
if [[ "$GUARD_LINE" != "0|0|0" ]]; then
  echo "ABORT: 적용 직전 재확인에서 포지션/미결/정산대기($GUARD_LINE) 발생. 중단합니다." >&2
  exit 21
fi

ACTUAL_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
if [[ "$ACTUAL_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
  echo "ABORT: 적용 직전 compose SHA 불일치($ACTUAL_SHA != $EXPECTED_COMPOSE_SHA)." >&2
  exit 22
fi

echo "=== 2. Stage-C compose 영구 백업($BACKUP_FILE) ==="
if [[ -f "$BACKUP_FILE" ]]; then
  BAK_SHA=$(sha256sum "$BACKUP_FILE" | awk '{print $1}')
  if [[ "$BAK_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
    echo "ABORT: 기존 백업 파일($BACKUP_FILE)의 SHA($BAK_SHA)가 기대 Stage-C SHA와 다릅니다." >&2
    exit 23
  fi
  echo "기존 영구 백업 보존 확인: $BACKUP_FILE (SHA 일치)"
else
  cp -p docker-compose.prod.yml "$BACKUP_FILE"
  echo "영구 백업 생성 완료: $BACKUP_FILE"
fi

restore_backup() {
  echo "오류 감지 — $BACKUP_FILE 에서 docker-compose.prod.yml 원복 중..." >&2
  cp -p "$BACKUP_FILE" docker-compose.prod.yml
}

echo "=== 3. 환경변수 2줄 삽입 (SHARED_UNIVERSE_TIMEFRAME 다음 줄, 6칸 들여쓰기) ==="
if ! IGNORED_CURRENCIES="$IGNORED_CURRENCIES" python3 - <<'PY'
from pathlib import Path
import os, sys

ignored = os.environ["IGNORED_CURRENCIES"]
p = Path("docker-compose.prod.yml")
raw = p.read_text(encoding="utf-8")
newline = "\r\n" if "\r\n" in raw else "\n"
lines = raw.splitlines()

out = []
inserted = 0
for line in lines:
    out.append(line)
    if "SHARED_UNIVERSE_TIMEFRAME" in line:
        out.append('      SESSION_EQUITY_SNAPSHOT_ENABLED: "true"')
        out.append(f'      ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES: "{ignored}"')
        inserted += 1

if inserted != 1:
    print(f"ABORT: 삽입 횟수가 1이 아닙니다({inserted}).", file=sys.stderr)
    sys.exit(24)

p.write_text(newline.join(out) + (newline if raw.endswith(("\n", "\r\n")) else ""), encoding="utf-8")
PY
then
  restore_backup
  exit 24
fi

echo "=== 4. diff 정확히 +2줄/-0줄 검증 및 docker compose config --quiet 구문 검증 ==="
diff -U1 "$BACKUP_FILE" docker-compose.prod.yml || true

if ! python3 - <<'PY'
import subprocess, sys
res = subprocess.run(
    ["diff", "-u", "docker-compose.prod.yml.stagec-f4c40a97", "docker-compose.prod.yml"],
    capture_output=True, text=True
)
added = [l for l in res.stdout.splitlines() if l.startswith("+") and not l.startswith("+++")]
removed = [l for l in res.stdout.splitlines() if l.startswith("-") and not l.startswith("---")]
if len(added) != 2 or len(removed) != 0:
    print(f"ABORT: diff 줄 수 불일치(added={len(added)}, removed={len(removed)}).", file=sys.stderr)
    sys.exit(25)
print("DIFF_LINE_COUNT_CHECK=OK (+2/-0)")
PY
then
  restore_backup
  exit 25
fi

if ! docker compose -f docker-compose.prod.yml config --quiet; then
  echo "ABORT: docker compose config --quiet 검증 실패!" >&2
  restore_backup
  exit 26
fi
echo "COMPOSE_CONFIG_QUIET=OK"

NEW_COMPOSE_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "NEW_STAGE_C_COMPOSE_SHA=$NEW_COMPOSE_SHA"

echo "=== 5. backend 단일 재기동 (재빌드 없음, db/redis/frontend 무중단, -t 90) ==="
docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend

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
  exit 27
fi

echo "=== 7. 컨테이너 환경변수 2개 · PID 1 · 실거래/모의 세션 상태 확인 ==="
echo "BACKEND_PID1=$(docker compose -f docker-compose.prod.yml exec -T backend cat /proc/1/comm 2>/dev/null | tr -d '\r\n' || echo unknown)"
echo "ENV_SESSION_EQUITY_SNAPSHOT_ENABLED=$(docker compose -f docker-compose.prod.yml exec -T backend printenv SESSION_EQUITY_SNAPSHOT_ENABLED 2>/dev/null | tr -d '\r\n' || echo MISSING)"
echo "ENV_ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES=$(docker compose -f docker-compose.prod.yml exec -T backend printenv ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES 2>/dev/null | tr -d '\r\n' || echo MISSING)"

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

echo "=== 8. FD03 스냅숏 초기 수집 확인 (실자금 M1 initialDelay=40s) ==="
for step in 1 2 3 4 5; do
  sleep 10
  echo "  실자금 M1 수집 대기 중... (${step}0/50초)"
done

if [[ "$WAIT_PAPER_H1" == "1" ]]; then
  echo "=== 8-2. 모의 H1 초기 수집 추가 대기 (initialDelay=100s) ==="
  for step in 6 7 8 9 10 11; do
    sleep 10
    echo "  모의 H1 수집 대기 중... (${step}0/110초)"
  done
fi

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT session_kind, granularity, count(*) AS row_count,
       count(*) FILTER (WHERE judged) AS judged_rows,
       to_char(max(taken_at) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS latest_kst
  FROM session_equity_snapshot
 GROUP BY session_kind, granularity
 ORDER BY session_kind, granularity;
SELECT count(*) AS protected_paper_522_587_rows
  FROM session_equity_snapshot
 WHERE session_kind = 'PAPER' AND session_id BETWEEN 522 AND 587;
COMMIT;
SQL

PROTECTED_ROWS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT count(*) FROM session_equity_snapshot WHERE session_kind = 'PAPER' AND session_id BETWEEN 522 AND 587;
COMMIT;
" | grep -E '^[0-9]+$' | head -n 1)
if [[ "$PROTECTED_ROWS" != "0" ]]; then
  echo "ABORT: 보호 66세션(PAPER #522..587) 스냅숏 행이 감지되었습니다($PROTECTED_ROWS건)!" >&2
  exit 28
fi

echo ""
echo "NEW_STAGE_C_COMPOSE_SHA=$NEW_COMPOSE_SHA"
echo "=== FD03·FD06 운영 활성화 및 사후 검증 완료! ==="
'@

$tmpApply = "/tmp/fd03_fd06_apply_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rcApply = Invoke-RemoteBash -ScriptText $applyScript -RemoteTempPath $tmpApply
if ($rcApply -ne 0) {
    Write-Host ""
    Write-Host "활성화 중 오류 발생! 필요 시 서버 롤백 명령:" -ForegroundColor Red
    Write-Host "  cd ~/crypto_trader/AutoTrader && cp -p docker-compose.prod.yml.stagec-f4c40a97 docker-compose.prod.yml && sha256sum docker-compose.prod.yml && docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend" -ForegroundColor Yellow
    throw "FD03·FD06 운영 활성화 실패 (exit=$rcApply)"
}

Write-Host ""
Write-Host "=== [3/3] 활성화 완료! 다음 후속 2건을 잊지 마세요 ===" -ForegroundColor Green
Write-Host "1) 출력된 NEW_STAGE_C_COMPOSE_SHA 를 scripts/ops/deploy_incremental_to_prod.ps1 의 ExpectedComposeSha 기본값에 반영·커밋하세요." -ForegroundColor Cyan
Write-Host "2) 브라우저 /account 화면에서 APENFT가 '외부·에어드랍 제외'로 표시되고 종합 상태가 '정상 일치(MATCH)'로 전환되었는지 확인하세요." -ForegroundColor Cyan
