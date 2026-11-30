# F1-44ab 로컬 경계 시험용 함수 대역. 실제 docker/git/curl/ssh/psql 을 부르지 않는다.
# 모든 외부 명령은 bash 함수로 가려지며, 호출은 $STUB_LOG 에 한 줄씩 남는다.
# ssh 는 어떤 경우에도 실패한다(F1 원문에는 ssh 호출이 없다).

_log() { printf '%s\n' "$*" >> "$STUB_LOG"; }

ssh() { _log "FORBIDDEN ssh $*"; echo "ssh 금지(대역)" >&2; return 97; }
scp() { _log "FORBIDDEN scp $*"; return 97; }

git() {
  _log "git $*"
  case "$1" in
    rev-parse) echo "$STUB_HEAD" ;;
    status) [ -z "${STUB_DIRTY:-}" ] || echo " M $STUB_DIRTY" ;;
    *) echo "대역 밖 git $*" >&2; return 98 ;;
  esac
}

_psql() {
  local sql="" a
  for a in "$@"; do case "$a" in *SELECT*) sql="$a" ;; esac; done
  [ -n "$sql" ] || sql="$(cat)"
  case "$sql" in
    *flyway_schema_history*) echo "$STUB_FLYWAY" ;;
    *virtual_balance*) echo '66 | 63 | 3 | -' ;;
    *DAILY_SMA20*) echo t ;;
    *risk_config*) echo '1|0|1|true|157,161,166,167,168,183,184,185,186,187,188,189,190,191,192,193,194,195,196,200|92|0' ;;
    *total_cap_krw*) echo 'STAGE_1|2026-10-30 04:16:57.997762|100000.00' ;;
    *market_data_cache*) echo 'true|12-01 07:00|12-01 07:00|20/20' ;;
    *"available_krw = 20200 AND started_at IS NULL"*) echo t ;;
    *"initial_capital, available_krw"*) echo 'id | 203 (대역)' ;;
    *real_open_positions*) printf 'real_open_positions 0\nreal_unresolved_orders 0\ncleanup_pending 0\nsid_orders 0\nsid_positions 0\n' ;;
    *"string_agg(id || ':' || status"*) echo '203:CREATED' ;;
    *) echo "대역 밖 SQL" >&2; return 98 ;;
  esac
}

docker() {
  _log "docker $*"
  if [ "$1" = compose ]; then
    shift 3   # compose -f docker-compose.prod.yml
    case "$1" in
      ps) echo "cid-$3" ;;
      exec)
        if [ "$3" = backend ] && [ "$4" = env ]; then
          printf 'TRADING_CAPITALPOOL_STAGE=STAGE_1\nTRADING_CAPITALPOOL_TOTALCAPKRW=100000\nTRADING_CAPITALPOOL_PERPOSITIONCAPKRW=20000\nTRADING_CAPITALPOOL_MAXCONCURRENTPOSITIONS=3\nOTHER=x\n'
        elif [ "$3" = db ]; then shift 4; _psql "$@"
        else echo "대역 밖 exec" >&2; return 98; fi ;;
      *) echo "대역 밖 compose $*" >&2; return 98 ;;
    esac
  elif [ "$1" = inspect ]; then
    local fmt="$3" cid="$4"
    case "$fmt|$cid" in
      '{{.Image}}|cid-backend') echo "$STUB_IMG" ;;
      '{{.Image}}|cid-frontend') echo "$STUB_FE" ;;
      '{{.State.StartedAt}} {{.RestartCount}}|cid-backend') echo "$STUB_BEF" ;;
      *'{{.Image}} {{.State.StartedAt}}'*) echo "${cid#cid-} img-stub start-stub" ;;
      *) echo "대역 밖 inspect $fmt" >&2; return 98 ;;
    esac
  else
    echo "대역 밖 docker $*" >&2; return 98
  fi
}

curl() {
  _log "curl $*"
  local url="" a
  for a in "$@"; do case "$a" in http*) url="$a" ;; esac; done
  case "$url" in
    */health/exchange) echo '{"data":{"status":"UP","latencyMs":7}}' ;;
    */account/summary) echo '{"success":true,"data":{"availableKrw":55843.27272433,"lockedKrw":0,"holdings":[]}}' ;;
    */trading/trial-cost-cap) [ -z "${STUB_CAP:-}" ] || cat "$STUB_CAP" ;;
    */settings/telegram/test) echo 200 ;;
    *) echo "대역 밖 URL" >&2; return 98 ;;
  esac
}

# 설치 파일 해시 대역: 'STUB-SHA <hex>' 로 시작하는 입력은 그 hex 를, 나머지는 실제 sha256sum 을 쓴다
sha256sum() {
  local t rc=0; t="$(mktemp)"; cat > "$t" || rc=$?
  if [ "$rc" -ne 0 ]; then rm -f "$t"; return "$rc"; fi
  if [ "$(head -c 9 "$t")" = 'STUB-SHA ' ]; then echo "$(tail -c +10 "$t" | tr -d '\n')  -"
  else command sha256sum < "$t"; fi
  rm -f "$t"
}

python3() {
  if [ "${1:-}" = scripts/prospective/start_66.py ]; then
    _log "python3 start_66 $*"
    printf '🔴 🔴 은 경보이고 확정이 아니다 (대역)\n'
    return 0
  fi
  command python3 "$@"
}

for _c in ssh scp git docker curl sha256sum python3; do
  [ "$(type -t "$_c")" = function ] || { echo "대역 설치 실패 $_c" >&2; exit 90; }
done
