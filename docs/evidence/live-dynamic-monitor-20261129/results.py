"""실전 운용 결과표 — 감시기 final.json 들을 세션별 한 행으로 정리한다(읽기·계산만, 네트워크 없음).

사용: python -I results.py <출력 폴더> <final.json> [<final.json> ...]
     → <출력 폴더>/results.json, <출력 폴더>/RESULTS.md (이미 있으면 거절)
외부 직접 왕복(11-28)은 앱 전략 체결·수익성 근거가 아니므로 별도 줄로만 두고 합계에 넣지 않는다.
"""
import json
import pathlib
import sys
from decimal import Decimal as D

EXTERNAL = {'kind': 'EXTERNAL_DIRECT', 'date': '2026-11-28', 'buy_gross': '9954.18210375', 'net_pnl': '-10.19550429',
            'source': 'docs/evidence/broker-smoke-now2-20261128/RESULT.md', 'app_strategy_evidence': False}
SETTINGS = {
    'LIVE': 'KRW-BTC 고정 · 원금10,000 · 투자비율0.55 · maxInvestment5,500 · maxEntries1 · 손절5% · 시간청산0',
    'DYNAMIC': '다중 코인 · 원금10,000 · 투자비율0.55 · maxOrderKrw5,500 · BTC/ETH 신규매수 제외 · 손절5% · 시간청산0 · 후보30/감시10',
}
DATA_REASONS = {'NO_DECISION_WITHIN_REGISTERED_GRACE'}


def outcome(f):
    """거래 결과 분류 — 거래 없음과 데이터 미확정을 구분한다."""
    if f.get('status') == 'NOT_STARTED':
        return '시작 안 됨'
    if f.get('reason') in DATA_REASONS or not (f.get('decisions') or {}).get('total'):
        return '데이터 미확정(판단 기록 없음)'
    if not f.get('buy_count'):
        return '거래 없음(판단 있음·매수 0)'
    return '거래 있음'


def row(f):
    t = f.get('totals') or {}
    ex = f.get('exit_classes') or {}
    checks = f.get('checks') or {}
    dec = f.get('decisions') or {}
    complete = f.get('status') == 'COMPLETE'
    return {
        'session': '%s#%s' % (f.get('kind'), f.get('sid')), 'strategy': f.get('strategy'), 'timeframe': f.get('timeframe'),
        'coins': ','.join(f.get('traded_coins') or []) or '-', 'settings': SETTINGS.get(f.get('kind'), '?'),
        'product': (f.get('product') or '')[:8], 'ruleset_hashes': ','.join(h for h in dec.get('ruleset_hashes') or [] if h) or '-',
        'status': f.get('status'), 'stop_reason': f.get('reason'), 'outcome': outcome(f),
        'buys': f.get('buy_count', 0), 'sells': f.get('sell_count', 0),
        'buy_funds': t.get('buy_funds'), 'buy_fee': t.get('buy_fee'), 'sell_funds': t.get('sell_funds'), 'sell_fee': t.get('sell_fee'),
        # 확정 손익은 COMPLETE·현금 대조 일치일 때만. 아니면 미확정으로 둔다(추정하지 않는다).
        'realized_pnl': t.get('order_net_pnl') if complete and checks.get('cash_order_match') else '미확정',
        'holding_eval': '0(전량 청산·잔량0)' if complete else '미확정(잔량/보유 확인 필요)',
        'natural_exits': ex.get('natural', 0), 'forced_exits': ex.get('forced', 0), 'entry_rejected': ex.get('entry_rejected', 0),
        'open_or_unknown': ex.get('open_or_unknown', 0),
        'decisions': dec.get('total', 0), 'blocked_top': '; '.join('%s×%s' % (b['reason'], b['n']) for b in dec.get('blocked_top') or []) or '-',
        'gate': f.get('gate', '-'), 'residual_zero': checks.get('traded_residual_zero'), 'holdings_unchanged': checks.get('holdings_unchanged'),
        'cash_match': checks.get('cash_order_match'), 'ledger_after': (f.get('ledger_after') or {}).get('confirmed_total'),
    }


COLUMNS = [('session', '세션'), ('strategy', '전략'), ('coins', '매매 코인'), ('timeframe', '주기'), ('settings', '설정'),
           ('product', '제품'), ('ruleset_hashes', '규칙 지문'), ('status', '판정'), ('stop_reason', '종료 사유'), ('outcome', '거래 분류'),
           ('buys', '매수'), ('sells', '매도'), ('buy_funds', '매수대금'), ('buy_fee', '매수수수료'), ('sell_funds', '매도대금'),
           ('sell_fee', '매도수수료'), ('realized_pnl', '확정 손익'), ('holding_eval', '보유 평가'), ('natural_exits', '자연 청산'),
           ('forced_exits', '강제 종료 청산'), ('entry_rejected', '진입 거절'), ('open_or_unknown', '미종결/불명'), ('decisions', '판단 수'),
           ('blocked_top', '진입 차단 상위'), ('gate', '게이트'), ('residual_zero', '잔량0'), ('holdings_unchanged', '보유목록 불변'),
           ('cash_match', '현금 대조'), ('ledger_after', '종료 후 누적 비용')]


def render(rows):
    lines = ['# 실전 운용 결과표', '', '앱 전략 세션만 합산한다. 외부 직접 왕복은 아래 별도 줄이며 전략 근거가 아니다.', '',
             '|' + '|'.join(h for _, h in COLUMNS) + '|', '|' + '---|' * len(COLUMNS)]
    for r in rows:
        lines.append('|' + '|'.join(str(r.get(k)) if r.get(k) is not None else '-' for k, _ in COLUMNS) + '|')
    confirmed = [r for r in rows if r['realized_pnl'] != '미확정']
    total = sum((D(str(r['realized_pnl'])) for r in confirmed), D(0))
    lines += ['', '확정 손익 합계(앱 전략 %d건): %s원 · 미확정 %d건' % (len(confirmed), total, len(rows) - len(confirmed)), '',
              '## 별도: 외부 직접 왕복(합산 제외)', '',
              '|구분|일자|매수대금+수수료|순손익|원천|앱 전략 근거|', '|---|---|---|---|---|---|',
              '|%(kind)s|%(date)s|%(buy_gross)s|%(net_pnl)s|%(source)s|아님|' % EXTERNAL, '']
    return '\n'.join(lines)


def main(out_dir, paths):
    out = pathlib.Path(out_dir)
    if (out / 'results.json').exists() or (out / 'RESULTS.md').exists():
        raise SystemExit('EXISTING_RESULTS')
    rows = [row(json.loads(pathlib.Path(p).read_text(encoding='utf-8'), parse_float=D)) for p in paths]
    (out / 'results.json').write_text(json.dumps({'rows': rows, 'external_excluded': EXTERNAL}, ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8')
    (out / 'RESULTS.md').write_text(render(rows), encoding='utf-8')
    print(len(rows), 'rows')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit('USAGE')
    main(sys.argv[1], sys.argv[2:])
