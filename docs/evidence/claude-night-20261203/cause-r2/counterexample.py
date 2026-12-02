"""직접 반례 — 무임대 승인 관문 차단·입력 차단을 집계기가 구분하는가 (파일 입력 전용, 네트워크·DB 없음).

python -I counterexample.py <cause_summary.py 경로> <보존 current-*.json 경로>
"""
import hashlib
import importlib.util
import json
import sys


def load(path):
    spec = importlib.util.spec_from_file_location('cs', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main(module_path, current_path):
    c = load(module_path)
    out = {'module': module_path, 'module_sha256': hashlib.sha256(open(module_path, 'rb').read()).hexdigest()}
    # 반례 1 — 제품 문자열 그대로(DynamicTradingService: "공유 풀 예약 거절(" + code + "): " + message, 감시기 SQL left(blocked_reason,80)).
    d = {'total': 5, 'by_signal': {'BUY': 3, 'HOLD': 2}, 'executed': 0, 'blocked_top': [
        {'reason': '공유 풀 예약 거절(SUPERVISION_LEASE_ABSENT): 감시 임대 없음(①-5 잠금 뒤) — DYNAMIC:94 신규 매수 거절', 'n': 2},
        {'reason': '공유 풀 예약 거절(TRIAL_COST_CAP): 시험 누적 매수 한도 초과', 'n': 1}]}
    out['case1_blocks'] = c.blocks(d, 3)
    # 반례 2 — 보존된 12-02 16:39 현재 상태(#94 RUNNING·임대 valid=false·감시 final 없음)를 기존 DYNAMIC 어댑터에 넣는다.
    raw = open(current_path, 'rb').read()
    out['case2_source_sha256'] = hashlib.sha256(raw).hexdigest()
    doc = json.loads(raw)
    s = c.from_pair_server_status(doc, 'DYNAMIC94-12-02')
    out['case2_session'] = {k: s[k] for k in ('interval', 'evaluations', 'approval', 'orders')}
    out['case2_has_gate_field'] = 'new_buy_gate' in s['interval']
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1], sys.argv[2])
