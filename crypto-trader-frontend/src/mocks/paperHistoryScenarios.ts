/**
 * 모의 이력 화면 가독성 확인용 **합성** 시나리오 (2026-12-01).
 *
 * localStorage `e2e:paper-history` = 'on' 일 때만 응답하고, 없으면 undefined 로 기존 핸들러에 넘긴다.
 * 실행 중·종료·보존 대상(522·587)·경계(521·588)·손실·청산 대기(평가 불가)·수익률 미확인(null)·긴 전략 이름을 한 목록에 담는다.
 * 값은 전부 시험 대역이다(운영·실측 아님). 보존 대상 번호는 표시 규칙 확인용일 뿐 실제 기록을 조회하지 않는다.
 */
import { http, HttpResponse } from 'msw';

const on = (): boolean => {
  try {
    return typeof window !== 'undefined' && window.localStorage.getItem('e2e:paper-history') === 'on';
  } catch { return false; }
};

type Row = Record<string, unknown>;
const base = (id: number, over: Row): Row => ({
  id, strategyName: 'DAILY_SMA20', coinPair: 'KRW-BTC', timeframe: 'H1', status: 'STOPPED',
  totalAssetKrw: 1_012_345, availableKrw: 1_012_345, initialCapital: 1_000_000, totalReturnPct: 1.2345,
  realizedPnl: 12_345, totalFee: 500, startedAt: '2026-11-20T01:05:00Z', stoppedAt: '2026-11-21T13:40:00Z',
  ...over,
});

export const PAPER_HISTORY_ROWS: Row[] = [
  base(9701, { status: 'RUNNING', stoppedAt: null, coinPair: 'KRW-ETH', timeframe: 'M15', totalAssetKrw: 10_250_000, initialCapital: 10_000_000, totalReturnPct: 2.5 }),
  base(9702, { strategyName: 'COMPOSITE_BREAKOUT_MOMENTUM_WITH_VOLUME_FILTER_V2', totalAssetKrw: 873_210, totalReturnPct: -12.679 }),
  base(9703, { coinPair: 'KRW-SOL', totalAssetKrw: null, totalReturnPct: null, pendingCloseCount: 2, valuationStatus: 'PENDING_CLOSE', lastRecordedTotalKrw: 998_765 }),
  base(9704, { totalReturnPct: null }),                       // 수익률 미확인 — 0% 로 보이면 안 된다
  base(588, {}),
  base(587, { totalReturnPct: 0 }),
  base(522, { totalAssetKrw: 950_000, totalReturnPct: -5 }),
  base(521, { startedAt: null, stoppedAt: null }),            // 날짜 미기록
];

export const paperHistoryHandlers = [
  http.get('/api/proxy/api/v1/paper-trading/sessions', () => (on()
    ? HttpResponse.json({ success: true, data: PAPER_HISTORY_ROWS, error: null })
    : undefined)),
];
