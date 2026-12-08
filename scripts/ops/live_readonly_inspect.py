"""운영 서버 읽기 전용(Read-Only) 실조회 대화형 도구.

사용자가 로컬 터미널에서 직접 운영 서버(DB 또는 SSH)에 접속해 실시간 상태를
확인할 수 있도록 지원한다.

보안 및 안전 원칙:
1. 자격 증명 비저장: 매 실행 세션마다 ID/PW를 대화형으로 입력받으며, 파일·환경변수·
   CLI 인자·로그에 저장하거나 출력하지 않는다. 세션 종료 시 메모리에서 즉시 폐기한다.
2. 이중 읽기 전용 강제:
   - DB 모드: PostgreSQL 연결 옵션(`default_transaction_read_only=on`,
     `statement_timeout=15000`), `conn.set_session(readonly=True)`, 정적 SQL 검증기
     (`validate_readonly_sql`)로 쓰기·DDL·다중 문장을 원천 차단한다.
   - SSH 모드: 사전 허용(allowlist)된 읽기 전용 원격 명령만 실행하며,
     `ControlMaster=no` 및 `ControlPersist=no`로 매 세션 독립 인증을 강제한다.
3. 66세션(522~587) 중간 성과 비열람 규칙 준수:
   - 522~587 세션은 오직 상태(`status`) 집계만 허용하고 잔액·수익률 등 성과 조회를 차단한다.
"""

from __future__ import annotations

import argparse
import getpass
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Callable, Sequence

ALLOWED_SQL_START: frozenset[str] = frozenset({"SELECT", "WITH", "EXPLAIN"})

FORBIDDEN_SQL_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "MERGE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "CREATE",
        "GRANT",
        "REVOKE",
        "COPY",
        "CALL",
        "DO",
        "SET",
        "RESET",
        "LOCK",
        "VACUUM",
        "ANALYZE",
        "REINDEX",
        "CLUSTER",
        "EXECUTE",
        "PREPARE",
        "DEALLOCATE",
        "LISTEN",
        "NOTIFY",
        "DISCARD",
        "COMMIT",
        "BEGIN",
    }
)

S66_FORBIDDEN_RESULT_KEYWORDS: tuple[str, ...] = (
    "balance",
    "pnl",
    "profit",
    "return",
    "equity",
    "win_rate",
    "sharpe",
    "drawdown",
    "mdd",
    "select *",
)

SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9._:-]{1,253}$")
SAFE_USER_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/~-]{1,256}$")


class ReadonlyGuardError(ValueError):
    """읽기 전용 또는 비열람 안전 규칙 위반 시 발생하는 예외."""


@dataclass
class DbCredentials:
    """단일 조회 세션 동안만 메모리에 유지되는 DB 접속 정보."""

    host: str
    port: int
    dbname: str
    user: str
    password: str


@dataclass
class SshSessionConfig:
    """단일 SSH 읽기 전용 조회 세션 설정 (비밀번호는 OpenSSH TTY가 직접 입력받음)."""

    host: str
    port: int
    user: str
    repo_dir: str
    allow_key: bool = False


def strip_sql_comments_and_literals(sql: str) -> str:
    """정적 키워드 검사를 위해 SQL 주석과 문자열 리터럴을 안전하게 치환한다.

    Args:
        sql: 검사 대상 SQL 문자열.

    Returns:
        주석이 공백으로 제거되고 문자열 리터럴이 빈 문자열(`''`)로 치환된 SQL.
    """
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    no_single = re.sub(r"'(?:''|[^'])*'", "''", no_line)
    return no_single


def validate_readonly_sql(sql: str) -> str:
    """사용자 SQL이 단일 읽기 전용 조회인지 정적으로 검증한다.

    Args:
        sql: 실행할 SQL 원문.

    Returns:
        앞뒤 공백과 말미 단일 세미콜론이 정리된 SQL 문자열.

    Raises:
        ReadonlyGuardError: 빈 쿼리, 다중 문장, 비허용 시작 키워드, 쓰기/DDL 키워드
            또는 66세션 비열람 규칙 위반 시 발생한다.
    """
    stripped = sql.strip()
    if not stripped:
        raise ReadonlyGuardError("빈 SQL은 실행할 수 없습니다.")

    sanitized = strip_sql_comments_and_literals(stripped).strip()
    if sanitized.endswith(";"):
        sanitized = sanitized[:-1].strip()
    if ";" in sanitized:
        raise ReadonlyGuardError("다중 SQL 문장(;)은 허용되지 않습니다.")

    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sanitized)
    if not tokens:
        raise ReadonlyGuardError("유효한 SQL 토큰이 없습니다.")

    first = tokens[0].upper()
    if first not in ALLOWED_SQL_START:
        raise ReadonlyGuardError(
            f"읽기 전용 조회만 허용됩니다 (허용 시작: SELECT/WITH/EXPLAIN, 입력: {first})."
        )

    for tok in tokens:
        upper = tok.upper()
        if upper in FORBIDDEN_SQL_KEYWORDS:
            raise ReadonlyGuardError(
                f"읽기 전용 안전 규칙 위반: 금지된 SQL 키워드 '{upper}'가 포함되어 있습니다."
            )

    check_s66_blind_rule(sanitized)

    cleaned = stripped[:-1].strip() if stripped.endswith(";") else stripped
    return cleaned


def check_s66_blind_rule(sanitized_sql: str) -> None:
    """검증 66세션(522~587) 중간 성과 비열람 규칙 위반 여부를 검사한다.

    Args:
        sanitized_sql: 주석·리터럴이 제거된 SQL 문자열.

    Raises:
        ReadonlyGuardError: 522~587 세션의 성과/잔액/전체 컬럼 조회 시 발생한다.
    """
    lowered = re.sub(r"\s+", " ", sanitized_sql.lower())
    touches_paper = "paper_trading" in lowered or "virtual_balance" in lowered
    touches_s66_id = bool(re.search(r"\b(52[2-9]|5[3-7]\d|58[0-7])\b", lowered))
    if not (touches_paper or touches_s66_id):
        return

    without_table = lowered.replace("virtual_balance", "")
    for forbidden in S66_FORBIDDEN_RESULT_KEYWORDS:
        if forbidden == "select *":
            if "select *" in lowered:
                raise ReadonlyGuardError(
                    "66세션(522~587) 중간 성과 비열람 규칙: SELECT * 조회는 금지됩니다."
                )
        elif forbidden in without_table:
            raise ReadonlyGuardError(
                f"66세션(522~587) 중간 성과 비열람 규칙: '{forbidden}' 조회는 금지됩니다. "
                "상태(status) 집계만 허용됩니다."
            )


def validate_identifier(value: str, pattern: re.Pattern[str], label: str) -> str:
    """호스트·사용자명·경로에 셸 메타문자가 섞이지 않았는지 검증한다."""
    trimmed = value.strip()
    if not trimmed or not pattern.match(trimmed):
        raise ReadonlyGuardError(f"유효하지 않은 {label} 형식입니다: {value!r}")
    return trimmed


# ── 사전 정의된 읽기 전용 DB 조회 쿼리 ──────────────────────────────────────────

PRESET_DB_QUERIES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "1": (
        "전체 운영 핵심 요약 (Flyway · 실자금 세션 · 보유 · 미결 · 정리 · 정산)",
        [
            (
                "조회 시각(KST) 및 Flyway 버전",
                """
                SELECT to_char(now() AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS queried_kst,
                       (SELECT max(version::int) FROM flyway_schema_history WHERE success) AS flyway_version
                """,
            ),
            (
                "실자금 세션 현황 (LIVE / DYNAMIC REAL)",
                """
                SELECT 'LIVE' AS kind, id, status, coin_pair, available_krw, NULL::numeric AS invest_ratio,
                       to_char(started_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS started_kst
                  FROM live_trading_session
                 WHERE session_type = 'REAL'
                UNION ALL
                SELECT 'DYNAMIC' AS kind, id, status, current_coin_pair AS coin_pair, available_krw, invest_ratio,
                       NULL::text AS started_kst
                  FROM dynamic_session
                 WHERE trading_mode = 'REAL'
                 ORDER BY 1, 2
                """,
            ),
            (
                "실자금 핵심 카운트 (열린포지션 · 미결주문 · 정리대기 · 미해결정산)",
                """
                SELECT
                  (SELECT count(*) FROM position p
                    LEFT JOIN live_trading_session l ON p.session_kind = 'LIVE' AND l.id = p.session_id
                    LEFT JOIN dynamic_session d ON p.session_kind = 'DYNAMIC' AND d.id = p.session_id
                   WHERE p.status IN ('OPEN', 'CLOSING')
                     AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')) AS real_open_positions,
                  (SELECT count(*) FROM "order" o
                    LEFT JOIN live_trading_session l ON o.session_kind = 'LIVE' AND l.id = o.session_id
                    LEFT JOIN dynamic_session d ON o.session_kind = 'DYNAMIC' AND d.id = o.session_id
                   WHERE o.state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')
                     AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')) AS real_unresolved_orders,
                  (SELECT count(*) FROM position_cleanup WHERE done_at IS NULL) AS cleanup_pending,
                  (SELECT count(*) FROM order_settlement_discrepancy WHERE resolved_at IS NULL) AS settlement_unresolved
                """,
            ),
        ],
    ),
    "2": (
        "열린 포지션 및 미결 주문 상세 (실자금)",
        [
            (
                "실자금 열린 포지션 (OPEN / CLOSING)",
                """
                SELECT p.id, p.session_kind, p.session_id, p.coin_pair, p.status, p.size
                  FROM position p
                  LEFT JOIN live_trading_session l ON p.session_kind = 'LIVE' AND l.id = p.session_id
                  LEFT JOIN dynamic_session d ON p.session_kind = 'DYNAMIC' AND d.id = p.session_id
                 WHERE p.status IN ('OPEN', 'CLOSING')
                   AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')
                 ORDER BY p.id DESC
                """,
            ),
            (
                "실자금 미결 주문",
                """
                SELECT o.id, o.session_kind, o.session_id, o.side, o.state, o.filled_quantity,
                       to_char(o.created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS created_kst
                  FROM "order" o
                  LEFT JOIN live_trading_session l ON o.session_kind = 'LIVE' AND l.id = o.session_id
                  LEFT JOIN dynamic_session d ON o.session_kind = 'DYNAMIC' AND d.id = o.session_id
                 WHERE o.state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')
                   AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')
                 ORDER BY o.id DESC
                """,
            ),
        ],
    ),
    "3": (
        "최근 24시간 실자금 주문·체결 내역",
        [
            (
                "최근 24시간 실자금 주문 (최대 30건)",
                """
                SELECT o.id, o.session_kind, o.session_id, o.side, o.state,
                       o.filled_quantity, o.applied_executed_funds, o.applied_paid_fee,
                       o.fill_accounting_pending AS pending_acct,
                       to_char(o.created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS created_kst
                  FROM "order" o
                  LEFT JOIN live_trading_session l ON o.session_kind = 'LIVE' AND l.id = o.session_id
                  LEFT JOIN dynamic_session d ON o.session_kind = 'DYNAMIC' AND d.id = o.session_id
                 WHERE o.created_at >= now() - interval '24 hours'
                   AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')
                 ORDER BY o.id DESC
                 LIMIT 30
                """,
            ),
        ],
    ),
    "4": (
        "#203 / #95 최근 24시간 전략 로그 (신호 · 차단 사유)",
        [
            (
                "최근 24시간 전략 로그 요약 (#203 LIVE, #95 DYNAMIC)",
                """
                SELECT session_type, session_id, signal, was_executed,
                       coalesce(left(blocked_reason, 70), '-') AS blocked_reason,
                       count(*) AS cnt,
                       to_char(max(created_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS last_kst
                  FROM strategy_log
                 WHERE created_at >= now() - interval '24 hours'
                   AND ((session_type = 'LIVE' AND session_id = 203)
                     OR (session_type = 'DYNAMIC' AND session_id = 95))
                 GROUP BY 1, 2, 3, 4, 5
                 ORDER BY 1, 2, cnt DESC
                """,
            ),
        ],
    ),
    "5": (
        "텔레그램 최근 24시간 전송 · 정리대기 · 정산 불일치",
        [
            (
                "텔레그램 최근 24시간 전송 현황",
                """
                SELECT type, success, count(*) AS cnt,
                       count(*) FILTER (WHERE message_text LIKE '[큐 포화%') AS queue_rejected,
                       to_char(max(sent_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS last_kst
                  FROM telegram_notification_log
                 WHERE sent_at >= now() - interval '24 hours'
                 GROUP BY type, success
                 ORDER BY success ASC, cnt DESC, type
                """,
            ),
            (
                "미해결 정산 불일치 및 정리 대기",
                """
                SELECT
                  (SELECT count(*) FROM position_cleanup WHERE done_at IS NULL) AS cleanup_pending,
                  (SELECT count(*) FROM order_settlement_discrepancy WHERE resolved_at IS NULL) AS settlement_unresolved
                """,
            ),
        ],
    ),
    "6": (
        "검증 66세션(522~587) 상태만 확인 (중간 성과 비열람 준수)",
        [
            (
                "66세션 상태별 건수",
                """
                SELECT status, count(*) AS cnt
                  FROM paper_trading.virtual_balance
                 WHERE id BETWEEN 522 AND 587
                 GROUP BY status
                 ORDER BY status
                """,
            ),
            (
                "RUNNING이 아닌 세션 ID 목록",
                """
                SELECT coalesce(string_agg(id || ':' || coalesce(status, 'NULL'), ' ' ORDER BY id), '-') AS not_running_ids
                  FROM paper_trading.virtual_balance
                 WHERE id BETWEEN 522 AND 587
                   AND status IS DISTINCT FROM 'RUNNING'
                """,
            ),
        ],
    ),
    "7": (
        "DB 외부 접속 주체 확인 (pg_stat_activity · INFRA §3-3 읽기 전용)",
        [
            (
                "현재 DB 활성 연결 (client_addr별 요약)",
                """
                SELECT coalesce(host(client_addr), 'local') AS client_ip,
                       usename, application_name, state, count(*) AS cnt
                  FROM pg_stat_activity
                 WHERE datname = current_database()
                 GROUP BY 1, 2, 3, 4
                 ORDER BY cnt DESC, 1
                """,
            ),
        ],
    ),
}


# ── SSH 읽기 전용 Allowlist 명령 생성 ────────────────────────────────────────────

SSH_READONLY_ACTIONS: dict[str, str] = {
    "status": "서버 git SHA, 컨테이너 상태, backend 재시작 횟수/기동 시각",
    "db_summary": "원격 DB 읽기 전용 핵심 요약 (#203/#95/보유/미결/정리/정산)",
    "logs": "backend 최근 80줄 로그 (읽기 전용)",
    "infra_preflight": "인프라 1단계 읽기 전용 점검 (compose 해시 · 포트 · 백업 시각 · 이미지 RepoDigest/버전)",
}


def quote_remote_path(repo_dir: str) -> str:
    """검증된 원격 경로를 안전하게 인용한다 (`~/`는 `$HOME/`으로 확장 가능하게 변환)."""
    safe_repo = validate_identifier(repo_dir, SAFE_PATH_RE, "원격 저장소 경로")
    if safe_repo == "~":
        return '"$HOME"'
    if safe_repo.startswith("~/"):
        return '"$HOME/"' + shlex.quote(safe_repo[2:])
    return shlex.quote(safe_repo)


def build_ssh_readonly_remote_cmd(action: str, repo_dir: str) -> str:
    """사전 허용(allowlist)된 읽기 전용 원격 셸 명령을 생성한다."""
    quoted_repo = quote_remote_path(repo_dir)

    if action == "status":
        return (
            f"cd {quoted_repo} && "
            "echo '=== GIT SHA ===' && git rev-parse --short HEAD && "
            "git status --short --untracked-files=no && "
            "echo '=== COMPOSE PS ===' && docker compose -f docker-compose.prod.yml ps && "
            "echo '=== BACKEND INSPECT ===' && "
            "CID=$(docker compose -f docker-compose.prod.yml ps -q backend | head -1) && "
            "[ -n \"$CID\" ] && docker inspect --format "
            "'status={{.State.Status}} restarts={{.RestartCount}} started={{.State.StartedAt}}' \"$CID\""
        )
    if action == "db_summary":
        sql = (
            "BEGIN TRANSACTION READ ONLY; "
            "SELECT to_char(now() AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS queried_kst, "
            "(SELECT max(version::int) FROM flyway_schema_history WHERE success) AS flyway_ver; "
            "SELECT 'LIVE' AS kind, id, status, coin_pair, available_krw "
            "FROM live_trading_session WHERE session_type='REAL' "
            "UNION ALL "
            "SELECT 'DYNAMIC', id, status, current_coin_pair, available_krw "
            "FROM dynamic_session WHERE trading_mode='REAL' ORDER BY 1,2; "
            "SELECT count(*) AS open_pos FROM position p "
            "LEFT JOIN live_trading_session l ON p.session_kind='LIVE' AND l.id=p.session_id "
            "LEFT JOIN dynamic_session d ON p.session_kind='DYNAMIC' AND d.id=p.session_id "
            "WHERE p.status IN ('OPEN','CLOSING') AND (l.session_type='REAL' OR d.trading_mode='REAL'); "
            "ROLLBACK;"
        )
        return (
            f"cd {quoted_repo} && "
            "docker compose -f docker-compose.prod.yml exec -T db "
            f"psql -X -U trader -d crypto_auto_trader -c {shlex.quote(sql)}"
        )
    if action == "logs":
        return (
            f"cd {quoted_repo} && "
            "docker compose -f docker-compose.prod.yml logs --tail 80 --no-color backend"
        )
    if action == "infra_preflight":
        return (
            f"cd {quoted_repo} && "
            "echo '=== P-1 COMPOSE SHA256 ===' && sha256sum docker-compose.prod.yml && "
            "echo '=== P-2 PORTS ===' && docker compose -f docker-compose.prod.yml ps --format 'table {{.Service}}\t{{.Ports}}' && "
            "echo '=== P-5 LAST BACKUP ===' && { ls -la backups/.last_success 2>/dev/null || echo 'NO_LAST_SUCCESS'; } && "
            "echo '=== §2-2 IMAGE DIGESTS ===' && "
            "for c in $(docker compose -f docker-compose.prod.yml ps -q db db-backup prometheus grafana redis); do "
            "img=$(docker inspect --format '{{.Image}}' \"$c\"); "
            "echo \"-- $(docker inspect --format '{{.Name}} {{.Config.Image}}' \"$c\")\"; "
            "docker image inspect --format 'id={{.Id}} digests={{json .RepoDigests}}' \"$img\"; "
            "done"
        )
    raise ReadonlyGuardError(
        f"허용되지 않은 SSH 읽기 전용 액션입니다: {action!r} (허용: {', '.join(SSH_READONLY_ACTIONS)})"
    )


def build_ssh_command(config: SshSessionConfig, action: str) -> list[str]:
    """매 세션 독립 인증(ControlMaster 비활성)으로 읽기 전용 SSH 명령 인자 배열을 구성한다."""
    safe_host = validate_identifier(config.host, SAFE_HOST_RE, "SSH 호스트")
    safe_user = validate_identifier(config.user, SAFE_USER_RE, "SSH 사용자 ID")
    if not (1 <= config.port <= 65535):
        raise ReadonlyGuardError(f"유효하지 않은 SSH 포트입니다: {config.port}")

    remote_cmd = build_ssh_readonly_remote_cmd(action, config.repo_dir)
    cmd = [
        "ssh",
        "-p",
        str(config.port),
        "-o",
        "ControlMaster=no",
        "-o",
        "ControlPersist=no",
        "-o",
        "ConnectTimeout=10",
    ]
    if not config.allow_key:
        cmd.extend(
            [
                "-o",
                "PubkeyAuthentication=no",
                "-o",
                "PreferredAuthentications=password,keyboard-interactive",
            ]
        )
    cmd.append(f"{safe_user}@{safe_host}")
    cmd.append(remote_cmd)
    return cmd


# ── 출력 포맷팅 & 대화형 입력 ────────────────────────────────────────────────────

def format_table(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    """조회 결과를 가독성 좋은 고정폭 텍스트 표로 변환한다."""
    if not columns:
        return "(결과 컬럼 없음)"
    str_rows = [[("-" if v is None else str(v)) for v in row] for row in rows]
    widths = [len(c) for c in columns]
    for row in str_rows:
        for idx, val in enumerate(row):
            if idx < len(widths):
                widths[idx] = max(widths[idx], len(val))

    header = " | ".join(col.ljust(widths[i]) for i, col in enumerate(columns))
    sep = "-+-".join("-" * widths[i] for i in range(len(columns)))
    lines = [header, sep]
    if not str_rows:
        lines.append("(0행)")
    else:
        for row in str_rows:
            lines.append(" | ".join(row[i].ljust(widths[i]) for i in range(len(columns))))
    return "\n".join(lines)


def prompt_db_credentials(
    input_fn: Callable[[str], str] = input,
    getpass_fn: Callable[[str], str] = getpass.getpass,
) -> DbCredentials:
    """매 세션마다 DB 접속 정보와 ID/PW를 대화형으로 입력받는다(저장 안 함)."""
    print("\n[읽기 전용 DB 실조회 세션 시작 — 자격 증명은 저장되지 않습니다]")
    host = validate_identifier(input_fn("운영 DB 호스트 (예: 127.0.0.1 또는 서버 IP): "), SAFE_HOST_RE, "DB 호스트")
    port_raw = input_fn("포트 [5432]: ").strip() or "5432"
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ReadonlyGuardError(f"포트는 숫자여야 합니다: {port_raw!r}") from exc
    if not (1 <= port <= 65535):
        raise ReadonlyGuardError(f"유효하지 않은 포트입니다: {port}")

    dbname = input_fn("DB 이름 [crypto_auto_trader]: ").strip() or "crypto_auto_trader"
    user = validate_identifier(input_fn("DB 사용자 ID (예: trader): "), SAFE_USER_RE, "DB 사용자 ID")
    password = getpass_fn("DB 비밀번호 (입력 시 표시 안 됨): ")
    if not password:
        raise ReadonlyGuardError("비밀번호가 비어 있습니다.")

    return DbCredentials(host=host, port=port, dbname=dbname, user=user, password=password)


def prompt_ssh_config(
    allow_key: bool = False,
    input_fn: Callable[[str], str] = input,
) -> SshSessionConfig:
    """매 세션마다 SSH 접속 호스트와 사용자 ID를 입력받는다(PW는 ssh.exe가 직접 프롬프트)."""
    print("\n[읽기 전용 SSH 실조회 세션 시작 — 비밀번호는 OpenSSH가 매 세션 직접 요청합니다]")
    host = validate_identifier(input_fn("운영 서버 호스트/IP: "), SAFE_HOST_RE, "SSH 호스트")
    port_raw = input_fn("SSH 포트 [22]: ").strip() or "22"
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ReadonlyGuardError(f"포트는 숫자여야 합니다: {port_raw!r}") from exc
    user = validate_identifier(input_fn("SSH 사용자 ID: "), SAFE_USER_RE, "SSH 사용자 ID")
    repo_dir = validate_identifier(
        input_fn("서버 저장소 경로 [~/crypto-auto-trader]: ").strip() or "~/crypto-auto-trader",
        SAFE_PATH_RE,
        "원격 저장소 경로",
    )
    return SshSessionConfig(host=host, port=port, user=user, repo_dir=repo_dir, allow_key=allow_key)


def execute_readonly_query(conn: Any, sql: str) -> tuple[list[str], list[tuple[Any, ...]]]:
    """정적 검증 통과 후 읽기 전용 트랜잭션으로 SQL 1건을 실행한다."""
    validated = validate_readonly_sql(sql)
    with conn.cursor() as cur:
        cur.execute(validated)
        columns = [desc[0] for desc in (cur.description or [])]
        rows = cur.fetchall() if cur.description else []
    conn.rollback()
    return columns, rows


def run_db_interactive_session() -> int:
    """DB 읽기 전용 대화형 조회 세션을 실행한다."""
    try:
        import psycopg2  # type: ignore[import-untyped]
    except ImportError:
        print("오류: psycopg2 패키지가 설치되어 있지 않습니다.", file=sys.stderr)
        return 1

    creds = prompt_db_credentials()
    conn = None
    try:
        conn = psycopg2.connect(
            host=creds.host,
            port=creds.port,
            dbname=creds.dbname,
            user=creds.user,
            password=creds.password,
            connect_timeout=10,
            options="-c default_transaction_read_only=on -c statement_timeout=15000",
        )
        conn.set_session(readonly=True, autocommit=False)
        # 연결 성공 직후 메모리 내 비밀번호 즉시 소거
        creds.password = ""
        print("\n✅ 읽기 전용(READ ONLY) DB 세션이 연결되었습니다.")

        while True:
            print("\n=== 운영 서버 읽기 전용 실조회 메뉴 ===")
            for key, (label, _) in PRESET_DB_QUERIES.items():
                print(f"  {key}. {label}")
            print("  8. 사용자 지정 SELECT 쿼리 1회 실행 (READ ONLY 강제)")
            print("  q. 세션 종료 (연결 및 인증 폐기)")

            choice = input("\n선택> ").strip().lower()
            if choice in ("q", "quit", "exit"):
                print("세션을 종료합니다.")
                return 0
            if choice in PRESET_DB_QUERIES:
                label, queries = PRESET_DB_QUERIES[choice]
                print(f"\n--- [{choice}] {label} ---")
                for title, sql in queries:
                    print(f"\n[{title}]")
                    try:
                        cols, rows = execute_readonly_query(conn, sql)
                        print(format_table(cols, rows))
                    except Exception as exc:  # noqa: BLE001
                        conn.rollback()
                        print(f"조회 오류: {exc}")
            elif choice == "8":
                user_sql = input("SELECT SQL 입력 (1줄)> ").strip()
                try:
                    cols, rows = execute_readonly_query(conn, user_sql)
                    print(format_table(cols, rows))
                except ReadonlyGuardError as exc:
                    print(f"🚫 차단됨: {exc}")
                except Exception as exc:  # noqa: BLE001
                    conn.rollback()
                    print(f"조회 오류: {exc}")
            else:
                print("알 수 없는 선택입니다. 1~8 또는 q를 입력하세요.")
    except ReadonlyGuardError as exc:
        print(f"입력 오류: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"DB 연결/실행 오류: {exc}", file=sys.stderr)
        return 1
    finally:
        creds.password = ""
        if conn is not None:
            try:
                conn.rollback()
                conn.close()
            except Exception:  # noqa: BLE001
                pass


def run_ssh_interactive_session(allow_key: bool = False) -> int:
    """OpenSSH를 통해 사전 허용된 읽기 전용 원격 조회 1회를 실행한다."""
    try:
        config = prompt_ssh_config(allow_key=allow_key)
    except ReadonlyGuardError as exc:
        print(f"입력 오류: {exc}", file=sys.stderr)
        return 2

    print("\n=== SSH 읽기 전용 조회 항목 (매 실행마다 비밀번호 재인증) ===")
    action_keys = list(SSH_READONLY_ACTIONS.keys())
    for idx, key in enumerate(action_keys, start=1):
        print(f"  {idx}. {key} — {SSH_READONLY_ACTIONS[key]}")
    print("  q. 취소")

    sel = input("\n선택> ").strip().lower()
    if sel in ("q", "quit", "exit"):
        return 0
    try:
        action = action_keys[int(sel) - 1]
    except (ValueError, IndexError):
        print("유효한 번호를 선택하세요.", file=sys.stderr)
        return 2

    cmd = build_ssh_command(config, action)
    print(f"\n[실행] ssh {config.user}@{config.host} (읽기 전용: {action})")
    completed = subprocess.run(cmd, check=False)
    return completed.returncode


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """CLI 인자를 파싱한다 (비밀번호 인자는 의도적으로 제공하지 않음)."""
    parser = argparse.ArgumentParser(
        description="운영 서버 읽기 전용(Read-Only) 실조회 도구 (세션별 ID/PW 대화형 입력)"
    )
    parser.add_argument(
        "--mode",
        choices=("db", "ssh"),
        default="db",
        help="접속 방식: db (PostgreSQL 직접/터널, 기본) 또는 ssh (OpenSSH 읽기 전용)",
    )
    parser.add_argument(
        "--allow-key",
        action="store_true",
        help="SSH 모드에서 비밀번호 외 SSH 키 인증도 허용 (기본값: 매 세션 비밀번호 강제)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """진입점."""
    args = parse_args(argv)
    if args.mode == "ssh":
        return run_ssh_interactive_session(allow_key=args.allow_key)
    return run_db_interactive_session()


if __name__ == "__main__":
    raise SystemExit(main())
