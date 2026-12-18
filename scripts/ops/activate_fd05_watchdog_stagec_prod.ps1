<#
.SYNOPSIS
    운영 서버(yhpapa.iptime.org) Stage-C docker-compose.prod.yml에 FD05 무응답 워치독(SCHEDULED_JOB_WATCHDOG_ENABLED="true") 1줄 안전 활성화 스크립트

.DESCRIPTION
    내일(12-17) 05:00 아침 브리핑(BRIEFING_DAILY) 및 08:30 일일 건전성 점검(status='OK', trigger_source='SCHEDULED')
    1일 이상 정상 축적 확인 후, N03(daily_check.sh/daily_checks.sql)을 일체 건드리지 않고
    Stage-C docker-compose.prod.yml에 SCHEDULED_JOB_WATCHDOG_ENABLED: "true" 1줄만 추가·검증·적용한다.

    불변 조건 및 안전장치:
    1) 로컬 KST 실행 시각 안전 가드:
       - 04:50~05:50 (아침 브리핑), 08:20~09:05 (일일 건전성 점검), 09:50~10:15 / 21:50~22:15 (N03 점검),
         매시 00~05분 (H1 봉 마감·평가) 구간에서는 기본 차단 (권장: 12-17 09:10 이후 매시 20~40분).
    2) 사전 점검 (SSH #1/2, 완전 읽기 전용):
       - 서버 application.yml에 SCHEDULED_JOB_WATCHDOG_ENABLED 바인딩 존재 및 Flyway V103 적용 확인
       - 선택적으로 -ExpectedHead 지정 시 서버 HEAD 일치 강제
       - 추적 수정 파일이 docker-compose.prod.yml 1개뿐인지 확인
       - docker-compose.prod.yml SHA-256이 Stage-C 기준값(56283f2b...)과 일치하는지 확인
       - 5개 고정 이미지 @sha256: digest 4종(db·db-backup·grafana·prometheus·redis) 불변 확인
       - 기존 FD03(SESSION_EQUITY_SNAPSHOT_ENABLED: "true") 및 FD06(ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES: "APENFT") 각 1줄 존재 확인
       - SCHEDULED_JOB_WATCHDOG_ENABLED 키가 아직 없으며 앵커(ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES) 1줄·들여쓰기 6칸 확인
       - 실자금 열린 포지션(OPEN/CLOSING)=0, 미결 주문(6종)=0, 정산 대기(fill_accounting_pending)=0 강제
       - KST 당일 1일 축적 강제 검증:
           * telegram_notification_log: type='BRIEFING_DAILY' AND success=TRUE >= 1
           * daily_health_snapshot: status='OK' AND trigger_source='SCHEDULED' >= 1
           * telegram_notification_log: type='WATCHDOG_ALERT' = 0
    3) 사용자 최종 승인('YES') 후 20초 쿨다운 + 2차 SSH 연결:
       - 직전 포지션/미결/정산대기 0|0|0 및 compose SHA 재확인
       - 새 영구 백업 docker-compose.prod.yml.stagec-56283f2b 생성 (기존 .stagec-f4c40a97 무손상 보존)
       - 앵커 바로 다음 줄에 6칸 들여쓰기로 1줄 삽입:
           SCHEDULED_JOB_WATCHDOG_ENABLED: "true"
       - diff 정확히 +1줄/-0줄 검증 + `docker compose config --quiet` 구문 검증(비밀값 미출력)
       - 검증 실패 시 .stagec-56283f2b에서 즉시 원복 후 중단
       - 재빌드 없이 backend만 `up -d --no-deps -t 90 backend` 1회 재기동
    4) 사후 자동 검증:
       - /actuator/health UP, backend PID 1 = java 확인
       - `printenv SCHEDULED_JOB_WATCHDOG_ENABLED` == true 제한 확인(기타 환경변수/비밀값 미출력)
       - backend 기동 로그에서 `[Watchdog]` + `enabled=true` 확인
       - 새 compose에서도 digest 5줄 및 FD03·FD06 2줄 보존 이중 검증
       - 필수 지정 LIVE/DYNAMIC ID별 기대 상태 assert 및 보호 66세션 제외 모의 RUNNING 수 확인
       - NEW_STAGE_C_COMPOSE_SHA 출력 및 25분 뒤 워치독 0건 읽기 점검 안내
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ExpectedComposeSha = "56283f2b32fb13401ebd9b620057802888870d0fac66c3cbe2e4effc7ab9896a",
    [string]$ExpectedHead = "",
    [string[]]$ExpectLiveIds,
    [string[]]$ExpectLiveStatuses,
    [string[]]$ExpectDynamicIds,
    [string[]]$ExpectDynamicStatuses,
    [switch]$ForceWindow
)

$ErrorActionPreference = "Stop"

# 원격 셸에 삽입하기 전에 모든 외부 문자열을 제한한다. 누락 시 대화형 입력 없이 중단한다.
if ($ExpectedComposeSha.Length -ne 64 -or $ExpectedComposeSha -cnotmatch '^[0-9a-f]{64}$') { throw 'ExpectedComposeSha는 소문자 64자리 SHA-256이어야 합니다.' }
if ($ExpectedHead -and ($ExpectedHead -cnotmatch '^[0-9a-f]{7,40}$' -or $ExpectedHead -match '[\r\n]')) { throw 'ExpectedHead는 소문자 7~40자리 SHA여야 합니다.' }
function ConvertTo-ExpectedRows {
    param([string[]]$Ids, [string[]]$Statuses, [string]$Kind)
    if (-not $Ids -or -not $Statuses -or $Ids.Count -ne $Statuses.Count) {
        throw "$Kind ID와 대응하는 기대 상태를 각각 하나 이상 같은 개수로 지정해야 합니다."
    }
    if (@($Ids | Select-Object -Unique).Count -ne $Ids.Count) { throw "$Kind ID 중복은 허용하지 않습니다." }
    $rows = for ($i = 0; $i -lt $Ids.Count; $i++) {
        if ($Ids[$i] -cnotmatch '^[0-9]+\z') { throw "$Kind ID는 숫자만 허용합니다." }
        if ($Statuses[$i] -cnotmatch '^[A-Z][A-Z0-9_]{0,63}\z') { throw "$Kind 기대 상태는 대문자 상태 이름이어야 합니다." }
        "($($Ids[$i]),'$($Statuses[$i])')"
    }
    return ($rows -join ',')
}
$liveRows = ConvertTo-ExpectedRows $ExpectLiveIds $ExpectLiveStatuses 'LIVE'
$dynamicRows = ConvertTo-ExpectedRows $ExpectDynamicIds $ExpectDynamicStatuses 'DYNAMIC'

function Assert-SafeWindow {
$kstZone = [TimeZoneInfo]::FindSystemTimeZoneById("Korea Standard Time")
$nowKst = [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $kstZone)
$hhmm = $nowKst.Hour * 100 + $nowKst.Minute
$minute = $nowKst.Minute

$blockedWindow = $null
if ($hhmm -ge 450 -and $hhmm -le 550) {
    $blockedWindow = "04:50~05:50 KST (05:00 아침 브리핑 및 유예 구간)"
} elseif ($hhmm -ge 820 -and $hhmm -le 905) {
    $blockedWindow = "08:20~09:05 KST (08:30 일일 건전성 점검 및 유예 구간)"
} elseif (($hhmm -ge 950 -and $hhmm -le 1015) -or ($hhmm -ge 2150 -and $hhmm -le 2215)) {
    $blockedWindow = "09:50~10:15 / 21:50~22:15 KST (N03 정기 점검 구간)"
} elseif ($minute -le 5) {
    $blockedWindow = "매시 :00~:05 KST (H1 봉 마감·평가 구간)"
}

if ($blockedWindow -and -not $ForceWindow) {
    throw "현재 시각($($nowKst.ToString('yyyy-MM-dd HH:mm:ss')) KST)은 금지 구간 [$blockedWindow] 입니다. 권장 시각(12-17 09:10 이후 매시 20~40분)에 다시 실행하세요. (강제 우회가 반드시 필요하면 -ForceWindow 지정)"
}

}

Assert-SafeWindow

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

$nowKst = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, "Korea Standard Time")
Write-Host "=== [1/3] 운영 서버 FD05 워치독 활성화 사전 안전 점검 (SSH #1/2, READ ONLY) ===" -ForegroundColor Cyan
Write-Host "현재 KST: $($nowKst.ToString('yyyy-MM-dd HH:mm:ss')) | 대상 설정: SCHEDULED_JOB_WATCHDOG_ENABLED=`"true`"" -ForegroundColor DarkCyan
Write-Host "※ N03(daily_check.sh / daily_checks.sql)은 변경하지 않습니다." -ForegroundColor DarkCyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$sessionAssertions = @"
assert_session_states() {
  local table rows mismatches
  for table in live_trading_session dynamic_session; do
    if [[ "`$table" == live_trading_session ]]; then
      rows="$liveRows"
    else
      rows="$dynamicRows"
    fi
    mismatches=`$(docker compose -f docker-compose.prod.yml exec -T db psql -v ON_ERROR_STOP=1 -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
WITH expected(id, status) AS (VALUES `$rows)
SELECT count(*) FROM expected e LEFT JOIN `$table s ON s.id = e.id
WHERE s.id IS NULL OR s.status IS DISTINCT FROM e.status;
COMMIT;" | grep -E '^[0-9]+`$')
    if [[ "`$mismatches" != 0 ]]; then
      echo "ABORT: `$table 대상 ID 누락 또는 기대 상태 불일치(`$mismatches)." >&2
      return 40
    fi
    echo "SESSION_STATE_ASSERT=OK (`$table)"
  done
}
"@

$preflightScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
EXPECTED_COMPOSE_SHA="$ExpectedComposeSha"
EXPECTED_HEAD="$ExpectedHead"
"@ + "`n" + $sessionAssertions + "`n" + @'

echo "=== 1. 서버 HEAD · 워치독 바인딩 · 추적 수정 파일 확인 ==="
ACTUAL_HEAD=$(git rev-parse --short HEAD)
echo "ACTUAL_HEAD=$ACTUAL_HEAD"
if [[ -n "$EXPECTED_HEAD" && "$ACTUAL_HEAD" != "$EXPECTED_HEAD" ]]; then
  echo "ABORT: 서버 HEAD($ACTUAL_HEAD)가 기대값($EXPECTED_HEAD)과 다릅니다." >&2
  exit 10
fi

if ! grep -q "SCHEDULED_JOB_WATCHDOG_ENABLED" web-api/src/main/resources/application.yml; then
  echo "ABORT: 서버 application.yml에 SCHEDULED_JOB_WATCHDOG_ENABLED 바인딩이 없습니다. FD05 코드 배포를 먼저 완료하세요." >&2
  exit 11
fi
echo "APP_YML_BINDING_CHECK=OK"

UNEXPECTED_MODS=$(python3 - <<'PY'
import subprocess
allowed = {"docker-compose.prod.yml"}
mods = set()
for args in (["git", "diff", "--name-only"], ["git", "diff", "--cached", "--name-only"]):
    mods.update(line for line in subprocess.check_output(args, text=True).splitlines() if line.strip())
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
echo "=== 2. Stage-C docker-compose.prod.yml SHA-256 · 5개 Digest · FD03/FD06 보존 · 삽입 앵커 확인 ==="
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

expected_digests = [
    "timescale/timescaledb@sha256:b26180320dea45a27190318903f63cc2839f190315663a53b6429a937dd02196",
    "grafana/grafana@sha256:83749231c3835e390a3144e5e940203e42b9589761f20ef3169c716e734ad505",
    "prom/prometheus@sha256:5550dc63da361dc30f6fe02ac0e4dfc736ededfef3c8d12a634db04a67824d78",
    "redis@sha256:8b81dd37ff027bec4e516d41acfbe9fe2460070dc6d4a4570a2ac5b9d59df065",
]
digest_lines = [l for l in lines if "@sha256:" in l]
if len(digest_lines) != 5:
    print(f"ABORT: 고정 이미지 @sha256: 줄 수가 5개가 아닙니다(발견={len(digest_lines)}).", file=sys.stderr)
    sys.exit(14)
for dig in expected_digests:
    if not any(dig in l for l in digest_lines):
        print(f"ABORT: 고정 이미지 digest 누락: {dig}", file=sys.stderr)
        sys.exit(14)
print("DIGEST_5_CHECK=OK")

for required_line in (
    'SESSION_EQUITY_SNAPSHOT_ENABLED: "true"',
    'ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES: "APENFT"',
):
    matches = [l for l in lines if required_line in l]
    if len(matches) != 1:
        print(f"ABORT: 기존 Stage-C 설정 줄({required_line}) 개수가 1이 아닙니다(발견={len(matches)}).", file=sys.stderr)
        sys.exit(15)
print("FD03_FD06_ENV_CHECK=OK")

if any("SCHEDULED_JOB_WATCHDOG_ENABLED" in l for l in lines):
    print("ABORT: docker-compose.prod.yml에 이미 SCHEDULED_JOB_WATCHDOG_ENABLED 항목이 존재합니다.", file=sys.stderr)
    sys.exit(16)

anchors = [(idx + 1, l) for idx, l in enumerate(lines) if "ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES" in l]
if len(anchors) != 1:
    print(f"ABORT: ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES 앵커 줄이 1개가 아닙니다(발견={len(anchors)}).", file=sys.stderr)
    sys.exit(17)

lineno, anchor_line = anchors[0]
indent = len(anchor_line) - len(anchor_line.lstrip(" "))
if indent != 6:
    print(f"ABORT: 앵커 줄({lineno}) 들여쓰기가 6칸이 아닙니다(실제={indent}).", file=sys.stderr)
    sys.exit(18)

print(f"ANCHOR_CHECK=OK (line={lineno}, indent={indent})")
PY

echo ""
echo "=== 3. 실자금 포지션 · 미결 주문(6종) · 정산대기 · Flyway V103 · 당일 1일 축적 검증 (READ ONLY) ==="
GUARD_LINE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F'|' -c "
BEGIN TRANSACTION READ ONLY;
SELECT
  (SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING')),
  (SELECT count(*) FROM \"order\" WHERE state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
  (SELECT count(*) FROM \"order\" WHERE session_kind IN ('LIVE','DYNAMIC') AND fill_accounting_pending = TRUE);
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+\|[0-9]+$' | head -n 1)

echo "TRADE_GUARD=$GUARD_LINE (open_pos|unresolved_orders|pending_fill)"
if [[ "$GUARD_LINE" != "0|0|0" ]]; then
  echo "ABORT: 실자금 열린 포지션/미결 주문/정산 대기가 남아 있어 중단합니다($GUARD_LINE)." >&2
  exit 19
fi

V103_OK=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT count(*) FROM flyway_schema_history WHERE version = '103' AND success = TRUE;
COMMIT;
" | grep -E '^[0-9]+\z' | head -n 1)
if [[ "$V103_OK" != "1" ]]; then
  echo "ABORT: Flyway V103(daily_health_snapshot 확장) 성공 이력이 없습니다($V103_OK)." >&2
  exit 20
fi

ACCUM_LINE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F'|' -c "
BEGIN TRANSACTION READ ONLY;
WITH day_start AS (
  SELECT (date_trunc('day', now() AT TIME ZONE 'Asia/Seoul') AT TIME ZONE 'Asia/Seoul') AS ts
)
SELECT
  (SELECT count(*) FROM telegram_notification_log, day_start WHERE type = 'BRIEFING_DAILY' AND success = TRUE AND sent_at >= day_start.ts),
  (SELECT count(*) FROM daily_health_snapshot, day_start WHERE status = 'OK' AND trigger_source = 'SCHEDULED' AND checked_at >= day_start.ts),
  (SELECT count(*) FROM telegram_notification_log, day_start WHERE type = 'WATCHDOG_ALERT' AND sent_at >= day_start.ts);
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+\|[0-9]+$' | head -n 1)

BRIEF_OK=$(echo "$ACCUM_LINE" | cut -d'|' -f1)
HEALTH_OK=$(echo "$ACCUM_LINE" | cut -d'|' -f2)
WD_ALERTS=$(echo "$ACCUM_LINE" | cut -d'|' -f3)
echo "TODAY_KST_ACCUMULATION: BRIEFING_DAILY_OK=$BRIEF_OK, HEALTH_SCHEDULED_OK=$HEALTH_OK, WATCHDOG_ALERTS=$WD_ALERTS"

if [[ "$BRIEF_OK" -lt 1 || "$HEALTH_OK" -lt 1 || "$WD_ALERTS" -ne 0 ]]; then
  echo "ABORT: KST 당일 1일 축적 조건 미충족 (필수: BRIEFING_DAILY_OK>=1, HEALTH_SCHEDULED_OK>=1, WATCHDOG_ALERTS=0)." >&2
  echo "       12-17 05:00 아침 브리핑 및 08:30 자동 건전성 점검 성공 이력이 쌓인 뒤(09:10 이후) 다시 실행하세요." >&2
  exit 21
fi

assert_session_states

echo "FD05_ACTIVATION_PREFLIGHT_OK"
'@

$tmpPre = "/tmp/fd05_wd_pre_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rcPre = Invoke-RemoteBash -ScriptText $preflightScript -RemoteTempPath $tmpPre
if ($rcPre -ne 0) {
    throw "사전 점검에서 중단되었습니다 (exit=$rcPre). 서버 파일과 컨테이너는 변경되지 않았습니다."
}

Write-Host ""
Write-Host "사전 안전 점검(바인딩·SHA·5개 Digest·FD03/FD06 보존·1일 축적·포지션/미결/정산대기 0|0|0) 통과!" -ForegroundColor Green
Write-Host "※ 진행 시 docker-compose.prod.yml에 SCHEDULED_JOB_WATCHDOG_ENABLED: `"true`" 1줄을 추가하고 backend 컨테이너만 1회 재기동합니다." -ForegroundColor Yellow
$confirm = Read-Host "FD05 무응답 워치독을 운영 서버에 활성화할까요? (진행하려면 YES 입력)"
if ($confirm -ne "YES") {
    Write-Host "사용자가 활성화를 취소했습니다. 서버 상태는 변경되지 않았습니다." -ForegroundColor Yellow
    exit 0
}

Write-Host "SSH 연속 접속 제한 회피를 위해 20초 대기..." -ForegroundColor DarkGray
Start-Sleep -Seconds 20
Assert-SafeWindow

Write-Host ""
Write-Host "=== [2/3] Stage-C compose 1줄 추가 · 검증 · backend 재기동 · 사후 검증 (SSH #2/2) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다." -ForegroundColor Yellow

$applyScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
EXPECTED_COMPOSE_SHA="$ExpectedComposeSha"
"@ + "`n" + $sessionAssertions + "`n" + @'

BACKUP_FILE="docker-compose.prod.yml.stagec-56283f2b"

echo "=== 1. 직전 실자금 포지션 · 미결 주문 · 정산대기 · compose SHA 최종 재확인 ==="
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
  exit 31
fi

ACTUAL_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
if [[ "$ACTUAL_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
  echo "ABORT: 적용 직전 compose SHA 불일치($ACTUAL_SHA != $EXPECTED_COMPOSE_SHA)." >&2
  exit 32
fi

assert_session_states || exit 30

echo "=== 2. 새 Stage-C compose 영구 백업($BACKUP_FILE) — 기존 .stagec-f4c40a97 무손상 보존 ==="
if [[ -f "$BACKUP_FILE" ]]; then
  BAK_SHA=$(sha256sum "$BACKUP_FILE" | awk '{print $1}')
  if [[ "$BAK_SHA" != "$EXPECTED_COMPOSE_SHA" ]]; then
    echo "ABORT: 기존 백업 파일($BACKUP_FILE)의 SHA($BAK_SHA)가 기대 Stage-C SHA와 다릅니다." >&2
    exit 33
  fi
  echo "기존 영구 백업 보존 확인: $BACKUP_FILE (SHA 일치)"
else
  cp -p docker-compose.prod.yml "$BACKUP_FILE"
  echo "새 영구 백업 생성 완료: $BACKUP_FILE"
fi

restore_backup() {
  echo "오류 감지 — $BACKUP_FILE 에서 docker-compose.prod.yml 원복 중..." >&2
  cp -p "$BACKUP_FILE" docker-compose.prod.yml
}

echo "=== 3. 환경변수 1줄 삽입 (ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES 다음 줄, 6칸 들여쓰기) ==="
if ! python3 - <<'PY'
from pathlib import Path
import sys

p = Path("docker-compose.prod.yml")
raw = p.read_text(encoding="utf-8")
newline = "\r\n" if "\r\n" in raw else "\n"
lines = raw.splitlines()

out = []
inserted = 0
for line in lines:
    out.append(line)
    if "ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES" in line:
        out.append('      SCHEDULED_JOB_WATCHDOG_ENABLED: "true"')
        inserted += 1

if inserted != 1:
    print(f"ABORT: 삽입 횟수가 1이 아닙니다({inserted}).", file=sys.stderr)
    sys.exit(34)

p.write_text(newline.join(out) + (newline if raw.endswith(("\n", "\r\n")) else ""), encoding="utf-8")
PY
then
  restore_backup
  exit 34
fi

echo "=== 4. diff 정확히 +1줄/-0줄 검증 · digest/FD03/FD06 보존 · docker compose config --quiet ==="
diff -U1 "$BACKUP_FILE" docker-compose.prod.yml || true

if ! python3 - <<'PY'
from pathlib import Path
import subprocess, sys

res = subprocess.run(
    ["diff", "-u", "docker-compose.prod.yml.stagec-56283f2b", "docker-compose.prod.yml"],
    capture_output=True, text=True
)
added = [l for l in res.stdout.splitlines() if l.startswith("+") and not l.startswith("+++")]
removed = [l for l in res.stdout.splitlines() if l.startswith("-") and not l.startswith("---")]
expected_add = '+      SCHEDULED_JOB_WATCHDOG_ENABLED: "true"'
if len(added) != 1 or len(removed) != 0 or added[0] != expected_add:
    print(f"ABORT: diff 불일치(added={added}, removed={removed}).", file=sys.stderr)
    sys.exit(35)

lines = Path("docker-compose.prod.yml").read_text(encoding="utf-8").splitlines()
if len([l for l in lines if "@sha256:" in l]) != 5:
    print("ABORT: 적용 후 고정 이미지 digest 5줄 보존 확인 실패.", file=sys.stderr)
    sys.exit(35)
for req in (
    'SESSION_EQUITY_SNAPSHOT_ENABLED: "true"',
    'ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES: "APENFT"',
    'SCHEDULED_JOB_WATCHDOG_ENABLED: "true"',
):
    if len([l for l in lines if req in l]) != 1:
        print(f"ABORT: 적용 후 필수 환경변수 줄 누락({req}).", file=sys.stderr)
        sys.exit(35)
print("DIFF_AND_INVARIANT_CHECK=OK (+1/-0, 5 digests + FD03/FD06/FD05)")
PY
then
  restore_backup
  exit 35
fi

if ! docker compose -f docker-compose.prod.yml config --quiet; then
  echo "ABORT: docker compose config --quiet 검증 실패!" >&2
  restore_backup
  exit 36
fi
echo "COMPOSE_CONFIG_QUIET=OK"

NEW_COMPOSE_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')
echo "NEW_STAGE_C_COMPOSE_SHA=$NEW_COMPOSE_SHA"

echo "=== 5. backend 단일 재기동 (재빌드 없음, db/redis/frontend 무중단, -t 90) ==="
if ! docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend; then
  echo "ERROR: backend 재생성 명령 실패. 자동 재시도/롤백하지 않습니다." >&2
  exit 41
fi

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
  exit 37
fi

echo "=== 7. 컨테이너 환경변수 1개 · PID 1 · 워치독 기동 로그 · 세션 상태 확인 ==="
BACKEND_PID1=$(docker compose -f docker-compose.prod.yml exec -T backend cat /proc/1/comm 2>/dev/null | tr -d '\r\n' || echo unknown)
ENV_WD=$(docker compose -f docker-compose.prod.yml exec -T backend printenv SCHEDULED_JOB_WATCHDOG_ENABLED 2>/dev/null | tr -d '\r\n' || echo MISSING)
echo "BACKEND_PID1=$BACKEND_PID1"
echo "ENV_SCHEDULED_JOB_WATCHDOG_ENABLED=$ENV_WD"
if [[ "$BACKEND_PID1" != "java" ]]; then
  echo "ERROR: backend PID 1이 java가 아닙니다($BACKEND_PID1)." >&2
  exit 39
fi
if [[ "$ENV_WD" != "true" ]]; then
  echo "ERROR: 컨테이너 내 SCHEDULED_JOB_WATCHDOG_ENABLED 값이 true가 아닙니다($ENV_WD)." >&2
  exit 38
fi

echo "--- 최근 워치독 기동 로그 ---"
WD_BOOT_LOG=$(docker compose -f docker-compose.prod.yml logs --since=5m backend 2>&1 | grep -F "[Watchdog]" | tail -n 5 || true)
echo "${WD_BOOT_LOG:-<로그 없음>}"
if ! echo "$WD_BOOT_LOG" | grep -q "enabled=true"; then
  echo "WARN: 기동 로그에서 [Watchdog] enabled=true 를 아직 확인하지 못했습니다(ApplicationReady 직전일 수 있음). 몇 초 뒤 로그를 재확인하세요." >&2
fi

assert_session_states
docker compose -f docker-compose.prod.yml exec -T db psql -v ON_ERROR_STOP=1 -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT count(*) AS paper_running_unprotected FROM paper_trading.virtual_balance
WHERE id NOT BETWEEN 522 AND 587 AND status = 'RUNNING';
COMMIT;
SQL

echo ""
echo "NEW_STAGE_C_COMPOSE_SHA=$NEW_COMPOSE_SHA"
echo "=== FD05 워치독 운영 활성화 및 사후 검증 완료! ==="
'@

$tmpApply = "/tmp/fd05_wd_apply_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rcApply = Invoke-RemoteBash -ScriptText $applyScript -RemoteTempPath $tmpApply
if ($rcApply -ne 0) {
    Write-Host ""
    if ($rcApply -in @(30, 31, 32, 33)) {
        throw "적용 전 가드 실패(exit=$rcApply). compose/컨테이너 변경 전이므로 롤백·재기동하지 마세요."
    }
    if ($rcApply -in @(34, 35, 36)) {
        throw "재기동 전 검증 실패(exit=$rcApply). compose 백업 복구를 시도했습니다. 파일 SHA를 확인하고 backend는 재기동하지 마세요."
    }
    Write-Host "상태 검증 실패(40)는 적용 전/후 모두 가능하며, 기타 전송 오류도 적용 단계를 단정할 수 없습니다. 로그와 현재 상태부터 확인하세요." -ForegroundColor Red
    Write-Host "재기동 이후 실패 시 자동 롤백은 하지 않습니다. 추가 재기동 승인 및 백업 SHA 확인 후에만 아래 수동 복구를 수행하세요(.stagec-56283f2b 기준 — FD03/FD06 유지):" -ForegroundColor Red
    Write-Host "  cd ~/crypto_trader/AutoTrader && cp -p docker-compose.prod.yml.stagec-56283f2b docker-compose.prod.yml && sha256sum docker-compose.prod.yml && docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend" -ForegroundColor Yellow
    throw "FD05 워치독 운영 활성화 실패 (exit=$rcApply)"
}

Write-Host ""
Write-Host "=== [3/3] 활성화 완료! 다음 후속 2건을 잊지 마세요 ===" -ForegroundColor Green
Write-Host "1) 출력된 NEW_STAGE_C_COMPOSE_SHA 를 scripts/ops/deploy_incremental_to_prod.ps1 의 ExpectedComposeSha 기본값에 반영·커밋하세요." -ForegroundColor Cyan
Write-Host "2) 재기동 후 약 25분 뒤(최초 10분 지연 + 10분 기동 유예 이후 첫 판정 완료 시점) 별도 읽기 점검으로 당일 WATCHDOG_ALERT 0건 및 '[Watchdog] ... 감지' 로그 0건을 확인하세요." -ForegroundColor Cyan
Write-Host "   (롤백이 필요하면 반드시 docker-compose.prod.yml.stagec-56283f2b 에서 원복하세요 — .stagec-f4c40a97 로 원복하면 FD03·FD06 설정도 해제됩니다.)" -ForegroundColor Yellow
