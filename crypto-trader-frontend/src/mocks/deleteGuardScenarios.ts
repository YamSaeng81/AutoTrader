/**
 * 삭제 보호 화면 확인용 **합성** 시나리오 (2026-12-01).
 *
 * localStorage `e2e:delete-guard` = 'on' 일 때만 응답하고, 없으면 undefined 로 기존 핸들러에 넘긴다.
 * - 모의 이력: 경계 521·588(삭제 가능), 보존 대상 522·587(삭제 불가), 실행 중 9601.
 * - DB 초기화 미리보기: 세 범주 모두 건수 > 0(초기화 버튼이 '건수 0' 때문이 아니라 보호 때문에 꺼지는지 확인).
 * 값은 전부 시험 대역이다(운영·실측 아님). 쓰기 요청은 다루지 않는다 — 시험은 쓰기 0건을 확인한다.
 */
import { http, HttpResponse } from 'msw';

const on = (): boolean => {
  try {
    return typeof window !== 'undefined' && window.localStorage.getItem('e2e:delete-guard') === 'on';
  } catch { return false; }
};

const paper = (id: number, status: 'RUNNING' | 'STOPPED') => ({
  id, strategyName: 'DAILY_SMA20', coinPair: 'KRW-BTC', timeframe: 'H1', status,
  totalAssetKrw: 10000, availableKrw: 10000, initialCapital: 10000, totalReturnPct: 0,
  realizedPnl: 0, totalFee: 0, startedAt: '2026-11-20T00:00:00Z', stoppedAt: status === 'STOPPED' ? '2026-11-21T00:00:00Z' : null,
  // 목록 응답 계약상 항상 오는 필드(서버 원문). 없으면 화면은 청산 상태 미확인으로 보고 삭제를 요청하지 않는다(검토 F1).
  pendingCloseCount: 0, valuationStatus: '평가 완료',
});

export const deleteGuardHandlers = [
  http.get('/api/proxy/api/v1/paper-trading/sessions', () => (on()
    ? HttpResponse.json({ success: true, data: [paper(9601, 'RUNNING'), paper(588, 'STOPPED'), paper(587, 'STOPPED'), paper(522, 'STOPPED'), paper(521, 'STOPPED')], error: null })
    : undefined)),
  http.get('/api/proxy/api/v1/settings/db/stats', () => (on()
    ? HttpResponse.json({
      success: true, error: null, data: {
        backtest: { backtest_run: 3, backtest_metrics: 3, backtest_trade: 12 },
        paperTrading: { virtual_balance: 70, position: 40, order: 80, strategy_log: -1, trade_log: -1 },
        liveTrading: { live_trading_session: 20, position: 15, order: 30, strategy_log: 500, trade_log: 60 },
      },
    })
    : undefined)),
];
