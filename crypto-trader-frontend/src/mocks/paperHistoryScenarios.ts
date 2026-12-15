/**
 * 모의 이력 화면 가독성 확인용 **합성** 시나리오 (2026-12-01).
 *
 * localStorage `e2e:paper-history` = 'on' 일 때만 응답하고, 없으면 undefined 로 기존 핸들러에 넘긴다.
 * 실행 중·종료·보존 대상(522·587)·경계(521·588)·손실·청산 대기(평가 불가)·수익률 미확인(null)·긴 전략 이름을 한 목록에 담는다.
 * 값은 전부 시험 대역이다(운영·실측 아님). 보존 대상 번호는 표시 규칙 확인용일 뿐 실제 기록을 조회하지 않는다.
 *
 * 검토 F1~F3 보완(2026-12-01): 목록 응답 계약(PaperTradingController.putValuation)대로 모든 행에 pendingCloseCount·valuationStatus 를 넣는다.
 * 문구는 서버 원문을 그대로 복사한다(화면 lib 에서 가져오지 않음 — 글자가 어긋나면 시험이 잡도록).
 * localStorage `e2e:paper-history-mode` 로 응답을 바꾼다(없으면 'rows'):
 *   rows · status(상태/청산 필드 이상값) · transition(588→청산 대기, 521→RUNNING) · empty(성공 빈 배열)
 *   http500 · fail200(HTTP 200 + success=false) · notlist(data 가 객체) · datanull(success=true, data=null)
 */
import { http, HttpResponse } from 'msw';

const on = (): boolean => {
  try {
    return typeof window !== 'undefined' && window.localStorage.getItem('e2e:paper-history') === 'on';
  } catch { return false; }
};

const mode = (): string => {
  try { return window.localStorage.getItem('e2e:paper-history-mode') ?? 'rows'; } catch { return 'rows'; }
};

// 서버 원문(PaperTradingController.VALUATION_DONE / VALUATION_PENDING)
const DONE = '평가 완료';
const PENDING = '평가 불가 — 청산 대기(미정산 보유, 유효 시세 없음)';

type Row = Record<string, unknown>;
const base = (id: number, over: Row): Row => ({
  id, strategyName: 'DAILY_SMA20', coinPair: 'KRW-BTC', timeframe: 'H1', status: 'STOPPED',
  totalAssetKrw: 1_012_345, availableKrw: 1_012_345, initialCapital: 1_000_000, totalReturnPct: 1.2345,
  realizedPnl: 12_345, totalFee: 500, startedAt: '2026-11-20T01:05:00Z', stoppedAt: '2026-11-21T13:40:00Z',
  pendingCloseCount: 0, valuationStatus: DONE,
  ...over,
});

export const PAPER_HISTORY_ROWS: Row[] = [
  base(9701, { status: 'RUNNING', stoppedAt: null, coinPair: 'KRW-ETH', timeframe: 'M15', totalAssetKrw: 10_250_000, initialCapital: 10_000_000, totalReturnPct: 2.5 }),
  base(9702, { strategyName: 'COMPOSITE_BREAKOUT_MOMENTUM_WITH_VOLUME_FILTER_V2', totalAssetKrw: 873_210, totalReturnPct: -12.679 }),
  base(9703, { coinPair: 'KRW-SOL', totalAssetKrw: null, totalReturnPct: null, pendingCloseCount: 2, valuationStatus: PENDING, lastRecordedTotalKrw: 998_765 }),
  base(9704, { totalReturnPct: null }),                       // 수익률 미확인 — 0% 로 보이면 안 된다
  base(588, { totalReturnPct: 0 }),
  base(587, { totalReturnPct: 0 }),
  base(550, { totalAssetKrw: 960_000, totalReturnPct: -4 }),
  base(522, { totalAssetKrw: 950_000, totalReturnPct: -5 }),
  base(521, { startedAt: null, stoppedAt: null }),            // 날짜 미기록
];

/** 상태·청산 필드 이상값 — 요청 대상은 9808 하나뿐이어야 한다 */
export const PAPER_HISTORY_STATUS_ROWS: Row[] = [
  base(9801, { status: 'PAUSED' }),
  base(9802, { status: 'UNKNOWN' }),
  base(9803, { status: null }),
  (() => { const r = base(9804, {}); delete r.status; return r; })(),   // 상태 필드 없음
  (() => { const r = base(9805, {}); delete r.pendingCloseCount; delete r.valuationStatus; return r; })(),   // 청산 필드 없음
  base(9806, { valuationStatus: PENDING }),                 // 대기 0 인데 문구는 청산 대기 — 충돌
  base(9807, { pendingCloseCount: 1 }),                     // 대기 1 인데 문구는 평가 완료 — 충돌
  base(9808, {}),                                           // 정상 정지·대기 0 — 요청 대상
  base(9809, { status: 'RUNNING', stoppedAt: null, pendingCloseCount: 1, valuationStatus: PENDING, totalAssetKrw: null, totalReturnPct: null, lastRecordedTotalKrw: 1_000_100 }),
];

const ok = (data: unknown) => HttpResponse.json({ success: true, data, error: null });

function respond() {
  switch (mode()) {
    case 'status': return ok(PAPER_HISTORY_STATUS_ROWS);
    case 'transition': return ok(PAPER_HISTORY_ROWS.map(r =>
      r.id === 588 ? { ...r, pendingCloseCount: 1, valuationStatus: PENDING, totalAssetKrw: null, totalReturnPct: null, lastRecordedTotalKrw: 1_000_001 }
        : r.id === 521 ? { ...r, status: 'RUNNING', stoppedAt: null } : r));
    case 'empty': return ok([]);
    // 실패 응답에는 일부러 내부 원문을 넣는다 — 화면에 보이지 않아야 한다
    case 'http500': return HttpResponse.json({ success: false, data: null, error: { code: 'E500', message: 'INTERNAL_TRACE java.lang.IllegalStateException' } }, { status: 500 });
    case 'fail200': return HttpResponse.json({ success: false, data: null, error: { code: 'E_LIST', message: 'INTERNAL_TRACE list failed' } });
    case 'notlist': return ok({ items: [] });
    case 'datanull': return ok(null);
    default: return ok(PAPER_HISTORY_ROWS);
  }
}

export const paperHistoryHandlers = [
  http.get('/api/proxy/api/v1/paper-trading/sessions', () => (on() ? respond() : undefined)),
];
