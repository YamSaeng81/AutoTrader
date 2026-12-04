"""DYNAMIC 종료·정리 게이트 판정기. gate-dynamic.sql 출력만 판정한다(거래소 잔량은 monitor.py 가 따로 대조).

사용: python -I dyn_gate_check.py <psql 출력> <psql 종료코드 파일> <등록 파일>
출력 첫 줄 'VERDICT PASS|HOLD|FAIL'. 종료코드 PASS 0 · HOLD 2 · FAIL 1.
1회 제한은 LIVE 전용이므로 buy_rows 상한을 보지 않는다. 반복 매수의 비용 한도는 ledger.py 가 맡는다.
"""
import sys
from decimal import Decimal, InvalidOperation

COLS = ["found", "target_sid", "status", "trading_mode", "strategy_type", "timeframe",
        "initial_capital", "invest_ratio", "max_order_type", "max_order_text", "exclude_coins_text",
        "started", "stopped_at_set",
        "active_orders", "unknown_order_states", "fill_accounting_pending", "sell_unapplied",
        "open_or_residual_positions", "unknown_position_status", "cleanup_pending",
        "excluded_coin_buys", "buys_above_max",
        "unproven_terminal", "discrepancy_open",
        "buy_rows", "sell_rows", "cleanup_done", "settlement_recheck", "unresolved_submissions", "end_mark"]
BLOCK = ["active_orders", "unknown_order_states", "fill_accounting_pending", "sell_unapplied",
         "open_or_residual_positions", "unknown_position_status", "cleanup_pending",
         "excluded_coin_buys", "buys_above_max"]
HOLD = ["unproven_terminal", "discrepancy_open"]
COUNTS = BLOCK + HOLD + ["buy_rows", "sell_rows", "cleanup_done", "settlement_recheck", "unresolved_submissions"]
REG_KEYS = ["sid", "trading_mode", "strategy_type", "timeframe", "initial_capital", "invest_ratio",
            "max_order_krw", "exclude_coins"]
NUMERIC = {"initial_capital", "invest_ratio"}
KNOWN_STATUS = {"CREATED", "RUNNING", "STOPPED", "EMERGENCY_STOPPED", "DELETED"}


def num(v):
    try:
        return Decimal(v)
    except (InvalidOperation, TypeError):
        return None


def judge(out_path, rc_path, reg_path):
    fail, hold = [], []
    try:
        rc = open(rc_path, encoding="utf-8").read().strip()
    except OSError as e:
        return "FAIL", ["종료코드 파일 없음: %s" % e]
    if rc != "0":
        fail.append("조회 실패(psql rc=%s)" % rc)
    try:
        lines = [l.rstrip("\r\n") for l in open(out_path, encoding="utf-8") if l.strip()]
    except OSError as e:
        return "FAIL", fail + ["출력 파일 없음: %s" % e]
    reg = {}
    try:
        for l in open(reg_path, encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1)
                reg[k.strip()] = v.strip()
    except OSError as e:
        fail.append("등록 파일 없음: %s" % e)
    missing = [k for k in REG_KEYS if not reg.get(k)]
    if missing:
        fail.append("등록값 비어 있음: " + ",".join(missing))
    if fail:
        return "FAIL", fail
    if len(lines) != 2 or lines[0].split("|") != COLS:
        return "FAIL", ["출력 형태 불일치(머리줄+1행 아님 또는 열 다름) — 행 %d" % len(lines)]
    cells = lines[1].split("|")
    if len(cells) != len(COLS):
        return "FAIL", ["부분 출력(열 수 다름)"]
    row = dict(zip(COLS, cells))
    if row["end_mark"] != "END":
        return "FAIL", ["부분 출력(END 표지 없음)"]
    if row["found"] != "t":
        return "FAIL", ["대상 세션 없음(target_sid=%s)" % row["target_sid"]]
    if row["target_sid"] != reg["sid"]:
        fail.append("대상 ID %s ≠ 등록 %s" % (row["target_sid"], reg["sid"]))
    for k in ["trading_mode", "strategy_type", "timeframe"]:
        if row[k] != reg[k]:
            fail.append("%s %s ≠ 등록 %s" % (k, row[k], reg[k]))
    if row["trading_mode"] != "REAL":
        fail.append("trading_mode REAL 아님: %s" % row["trading_mode"])
    for k in NUMERIC:
        a, b = num(row[k]), num(reg[k])
        if a is None or b is None or a != b:
            fail.append("%s %s ≠ 등록 %s" % (k, row[k], reg[k]))
    if row["max_order_type"] != "number" or row["max_order_text"] != reg["max_order_krw"]:
        fail.append("maxOrderKrw 등록값 불일치: type=%s text=%r" % (row["max_order_type"], row["max_order_text"]))
    if row["exclude_coins_text"] != reg["exclude_coins"]:
        fail.append("excludeCoins 등록값 불일치: %r" % row["exclude_coins_text"])
    counts = {}
    for k in COUNTS:
        if not row[k].isdigit():
            fail.append("개수 열 %s 가 숫자 아님: %r" % (k, row[k]))
        else:
            counts[k] = int(row[k])
    st = row["status"]
    if st not in KNOWN_STATUS:
        fail.append("알 수 없는 세션 상태: %r" % st)
    elif st == "EMERGENCY_STOPPED":
        hold.append("비상 정지 — 사람이 원인·미해결 상태를 판단(자동 통과 없음)")
    elif st != "STOPPED":
        fail.append("STOPPED 아님: %s" % st)
    for k in BLOCK:
        if counts.get(k, 0) != 0:
            fail.append("%s = %d" % (k, counts[k]))
    for k in HOLD:
        if counts.get(k, 0) != 0:
            hold.append("%s = %d — 해당 주문을 따로 읽고 사람 확인" % (k, counts[k]))
    if fail:
        return "FAIL", fail + hold
    if hold:
        return "HOLD", hold
    return "PASS", ["STOPPED·차단 0·보류 0. 참고: buy=%d sell=%d cleanup_done=%d settlement_recheck=%d"
                    % (counts["buy_rows"], counts["sell_rows"], counts["cleanup_done"], counts["settlement_recheck"]),
                    "거래소 잔량은 이 판정 밖(monitor.py 계좌 대조)"]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 4:
        print("VERDICT FAIL\n사용법 오류")
        sys.exit(1)
    v, why = judge(*sys.argv[1:4])
    print("VERDICT " + v)
    for w in why:
        print("- " + w)
    sys.exit({"PASS": 0, "HOLD": 2}.get(v, 1))
