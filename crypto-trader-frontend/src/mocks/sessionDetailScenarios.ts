/**
 * 세션 상세(LIVE·DYNAMIC) 화면 확인용 **합성** 시나리오 — FE03 1차.
 *
 * 값은 전부 시험이 정한 대역이다(운영·실측·과거 모의 성과 아님). 응답 필드 이름은 backend 7afb5df5 의
 * TradingController(엔티티 직렬화)·DynamicSessionController(toMap/toHistoryMap/buildPnlBreakdown)·LogController 를 따른다.
 *
 * 시나리오 id 범위: LIVE 9201~9299, DYNAMIC 9301~9399. 그 밖의 id 는 처리하지 않고(undefined 반환) 기존 핸들러로 넘긴다.
 * 쓰기(POST/DELETE)는 여기서 다루지 않는다 — 화면 확인 시험은 쓰기 요청이 0건이어야 한다.
 */
import { http, HttpResponse } from 'msw';

const T0 = Date.parse('2026-11-29T00:00:00Z');
const iso = (minAgo: number) => new Date(T0 - minAgo * 60_000).toISOString();
const ok = (data: unknown) => HttpResponse.json({ success: true, data, error: null });
// 원문 메시지에 SQL·내부 경로를 일부러 넣는다 — 화면이 이를 노출하지 않아야 한다.
const LEAK = 'ERROR: relation "position" does not exist; SELECT * FROM position WHERE api_token=SECRET-e2e';
const fail = (code: string, status = 200) => HttpResponse.json({ success: false, data: null, error: { code, message: LEAK } }, { status });
const page = (content: unknown[]) => ({ content, totalElements: content.length, totalPages: 1, number: 0 });

// ── LIVE ──────────────────────────────────────────────────────────────────────

const liveBase = (id: number, over: Record<string, unknown> = {}) => ({
  id, sessionType: 'REAL', strategyType: 'DAILY_SMA20', coinPair: 'KRW-BTC', timeframe: 'H1',
  initialCapital: 20000, availableKrw: 20000, totalAssetKrw: 20000, status: 'RUNNING',
  strategyParams: { lookback: 20 }, investRatio: 0.8, maxInvestment: 16000, stopLossPct: 3, maxHoldHours: null,
  mddPeakCapital: null, circuitBreakerTriggeredAt: null, circuitBreakerReason: null, circuitBreakerTripCount: 0,
  createdAt: iso(3000), startedAt: iso(2900), stoppedAt: null, updatedAt: iso(1), version: 3,
  ...over,
});

const pos = (id: number, over: Record<string, unknown>) => ({
  id, coinPair: 'KRW-BTC', side: 'LONG', entryPrice: 140000000, avgPrice: 140070000, size: 0.0001,
  unrealizedPnl: 0, realizedPnl: 0, status: 'OPEN', openedAt: iso(600), closedAt: null, closingAt: null,
  sessionId: 0, sessionKind: 'LIVE', positionFee: 7, investedKrw: 14014, exitReason: null, ...over,
});

const order = (id: number, over: Record<string, unknown>) => ({
  id, positionId: 1, coinPair: 'KRW-BTC', side: 'BUY', orderType: 'MARKET', price: 140000000, quantity: 14000,
  state: 'FILLED', exchangeOrderId: `synthetic-${id}`, filledQuantity: 0.0001, signalReason: 'SMA20 상향 돌파(합성)',
  failedReason: null, failureCode: null, createdAt: iso(601), submittedAt: iso(601), filledAt: iso(600),
  cancelledAt: null, settlementFinal: true, fillAccountingPending: false, ...over,
});

const logRow = (id: number, over: Record<string, unknown>) => ({
  id, strategyName: 'DAILY_SMA20', coinPair: 'KRW-BTC', signal: 'HOLD', reason: '종가가 SMA20 아래(합성)',
  marketRegime: 'RANGE', sessionType: 'LIVE', sessionId: 0, createdAt: iso(5), signalPrice: 139500000,
  wasExecuted: false, blockedReason: null, ...over,
});

const candles = (n: number) => Array.from({ length: n }, (_, i) => ({
  time: T0 - (n - i) * 3600_000, open: 0, high: 0, low: 0,
  close: 139000000 + Math.round(Math.sin(i / 3) * 800000 + i * 30000), volume: 1,
}));

type LiveScenario = {
  session?: () => Response; positions?: () => Response; orders?: () => Response; logs?: () => Response; chart?: () => Response;
};

let staleCount = 0;
let staleDynCount = 0;

const LIVE: Record<number, LiveScenario> = {
  // CREATED — 아직 시작 전, 모든 목록이 정상 응답의 0건
  9201: {
    session: () => ok(liveBase(9201, { status: 'CREATED', startedAt: null })),
    positions: () => ok([]), orders: () => ok(page([])), logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // RUNNING/HOLD — OPEN 보유 1건, 과거 CLOSED(양수 과거 수량), 작은 비영 실현 손익, HOLD·차단 로그
  9202: {
    session: () => ok(liveBase(9202, { availableKrw: 5986, totalAssetKrw: 20000.004 })),
    positions: () => ok([
      pos(2, { unrealizedPnl: -61.2, realizedPnl: 0 }),
      pos(1, { status: 'CLOSED', size: 0.0001, realizedPnl: 0.004, openedAt: iso(2800), closedAt: iso(2000), exitReason: 'STRATEGY_SIGNAL' }),
    ]),
    orders: () => ok(page([
      order(12, { positionId: 2 }),
      order(11, { positionId: 1, side: 'SELL', quantity: 0.0001, createdAt: iso(2001), filledAt: iso(2000), signalReason: 'SMA20 하향(합성)' }),
      order(10, { positionId: 1, createdAt: iso(2801), filledAt: iso(2800) }),
    ])),
    logs: () => ok(page([
      logRow(103, {}),
      logRow(102, { signal: 'BUY', createdAt: iso(65), wasExecuted: false, blockedReason: 'TRIAL_COST_CAP — 누적 매수 한도 도달(합성)' }),
      logRow(101, { signal: 'BUY', createdAt: iso(601), wasExecuted: true, reason: 'SMA20 상향 돌파(합성)' }),
    ])),
    chart: () => ok({
      candles: candles(48),
      orders: [{ side: 'BUY', orderType: 'MARKET', price: 140000000, quantity: 14000, filledQuantity: 0.0001, filledAt: iso(600), signalReason: 'SMA20 상향 돌파(합성)' }],
    }),
  },
  // CLOSING·부분 체결·정산 대기·상태 미확정 주문
  9203: {
    session: () => ok(liveBase(9203, { coinPair: 'KRW-ETH', availableKrw: 6000, totalAssetKrw: 20000 })),
    positions: () => ok([pos(3, { coinPair: 'KRW-ETH', status: 'CLOSING', size: 0.003, avgPrice: 4650000, investedKrw: 13957, unrealizedPnl: 12.5, closingAt: iso(2) })]),
    orders: () => ok(page([
      order(32, { positionId: 3, coinPair: 'KRW-ETH', side: 'SELL', orderType: 'MARKET', price: null, quantity: 0.003, state: 'PARTIAL_FILLED', filledQuantity: 0.0012, filledAt: null, settlementFinal: false, fillAccountingPending: true, createdAt: iso(2) }),
      order(31, { positionId: 3, coinPair: 'KRW-ETH', state: 'UNKNOWN', filledQuantity: null, filledAt: null, settlementFinal: false, createdAt: iso(50) }),
      order(30, { positionId: 3, coinPair: 'KRW-ETH', createdAt: iso(300), filledAt: iso(300), quantity: 14000, filledQuantity: 0.003 }),
    ])),
    logs: () => ok(page([logRow(301, { coinPair: 'KRW-ETH', signal: 'SELL', wasExecuted: true, createdAt: iso(2), reason: '손절선 접근(합성)' })])),
    chart: () => ok({ candles: candles(12), orders: [] }),
  },
  // STOPPED 정상 — CLOSED 만, 양수 과거 수량
  9204: {
    session: () => ok(liveBase(9204, { status: 'STOPPED', stoppedAt: iso(30), availableKrw: 19950.5, totalAssetKrw: 19950.5 })),
    positions: () => ok([pos(4, { status: 'CLOSED', size: 0.0001, realizedPnl: -49.5, closedAt: iso(31), exitReason: 'FORCED_STOP' })]),
    orders: () => ok(page([order(41, { positionId: 4, side: 'SELL', quantity: 0.0001, createdAt: iso(31), filledAt: iso(31) })])),
    logs: () => ok(page([])), chart: () => ok({ candles: candles(6), orders: [] }),
  },
  // 누락 숫자·불명 상태 — STOPPED 인데 OPEN 잔량, 모드 누락, 상태 불명 포지션, realizedPnl null
  9205: {
    session: () => ok(liveBase(9205, { sessionType: undefined, status: 'STOPPED', stoppedAt: iso(10), totalAssetKrw: null, availableKrw: 'NaN', stopLossPct: null })),
    positions: () => ok([
      pos(51, { realizedPnl: null, unrealizedPnl: null }),
      pos(52, { status: 'HALTED', realizedPnl: 5 }),
    ]),
    orders: () => ok(page([])), logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // 조회 실패 — 세션은 성공, 포지션은 HTTP 200 + success=false(원문에 SQL), 주문 500, 로그 data=null, 차트 형식 불일치
  9206: {
    session: () => ok(liveBase(9206)),
    positions: () => fail('INTERNAL_ERROR'),
    orders: () => fail('INTERNAL_ERROR', 500),
    logs: () => HttpResponse.json({ success: true, data: null, error: null }),
    chart: () => HttpResponse.json({ unexpected: true }),
  },
  // 세션 없음 — 404 NOT_FOUND
  9207: { session: () => fail('NOT_FOUND', 404) },
  // 오래된 자료 — 첫 응답 성공 뒤 계속 503
  9208: {
    session: () => (staleCount++ === 0 ? ok(liveBase(9208)) : fail('UNAVAILABLE', 503)),
    positions: () => ok([]), orders: () => ok(page([])), logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // RUNNING 거래 0 — 판단 로그 0건(입력 준비 전과 구분 불가)
  9209: {
    session: () => ok(liveBase(9209)),
    positions: () => ok([]), orders: () => ok(page([])), logs: () => ok(page([])), chart: () => ok({ candles: candles(3), orders: [] }),
  },
};

// ── DYNAMIC ──────────────────────────────────────────────────────────────────

const dynBase = (id: number, over: Record<string, unknown> = {}) => ({
  id, strategyType: 'MTF_BTC', timeframe: 'H1', status: 'RUNNING', tradingMode: 'REAL', scanState: 'SCANNING',
  currentCoinPair: null, initialCapital: 20000, availableKrw: 20000, totalAssetKrw: 20000, returnPct: 0,
  investRatio: 0.8, stopLossPct: 3, maxCandidateSize: 30, targetWatchSize: 5, minAtrPct: 1.5, maxSpreadPct: 0.3,
  watchlistRefreshMin: 60, maxHoldHours: 48, watchlistRefreshedAt: iso(20),
  watchlistJson: JSON.stringify(['KRW-BTC', 'KRW-ETH', 'KRW-XRP', 'KRW-SOL', 'KRW-DOGE']),
  currentPositionId: null, startedAt: iso(1440), stoppedAt: null, createdAt: iso(1500),
  realizedPnl: 0, unrealizedPnl: 0, totalPnl: 0, totalFee: 0, grossPnl: 0, positionCount: 0, openPositionCount: 0,
  closedTradeCount: 0, winCount: 0, winRatePct: null, avgPnl: null, avgHoldMinutes: null,
  bestPnl: null, bestCoin: null, worstPnl: null, worstCoin: null, exitReasonCounts: {},
  ...over,
});

const hist = (id: number, over: Record<string, unknown>) => ({
  id, coinPair: 'KRW-XRP', status: 'CLOSED', entryPrice: 900, avgPrice: 900.45, exitPrice: 912, size: 15.5,
  investedKrw: 13957, stopLossPrice: 873, takeProfitPrice: 954, realizedPnl: 164.3, unrealizedPnl: 0,
  entryFee: 6.98, exitFee: 7.07, totalFee: 14.05, positionFee: 14.05, grossPnl: 178.35,
  exitReason: 'TAKE_PROFIT', countsTowardPerformance: true, marketRegime: 'TREND', rulesetHash: 'synthetic01',
  openedAt: iso(900), closedAt: iso(700), returnPct: 1.18, holdMinutes: 200,
  buyReason: 'MTF 정렬 + BTC 상승(합성)', sellReason: '익절가 도달(합성)', buyAt: iso(900), sellAt: iso(700),
  buySignalPrice: 899, sellSignalPrice: 911, orderCount: 2, ...over,
});

const curPos = { id: 72, coinPair: 'KRW-SOL', entryPrice: 210000, avgPrice: 210105, size: 0.066, investedKrw: 13867,
  stopLossPrice: 203700, takeProfitPrice: 222600, unrealizedPnl: -33.1, entryFee: 6.93, status: 'OPEN',
  rulesetHash: 'synthetic01', marketRegime: 'TREND', openedAt: iso(95) };

const LIVE_LOG_DYN = (kind: string) => (id: number, over: Record<string, unknown>) => logRow(id, { sessionType: kind, strategyName: 'MTF_BTC', ...over });

const DYN: Record<number, { session?: () => Response; positions?: () => Response; logs?: (kind: string | null) => Response }> = {
  // 무보유 SCANNING — 유휴(구독 0 정상)
  9301: {
    session: () => ok(dynBase(9301)),
    positions: () => ok([]),
    logs: (k) => ok(page([
      LIVE_LOG_DYN(k ?? '')(1, { coinPair: 'KRW-ETH', reason: 'MTF 상위 추세 미정렬(합성)' }),
      LIVE_LOG_DYN(k ?? '')(2, { coinPair: 'KRW-XRP', signal: 'BUY', wasExecuted: false, blockedReason: 'EMA200 하회 — 진입 필터(합성)', createdAt: iso(62) }),
    ])),
  },
  // POSITION_MONITORING — OPEN 보유 + 청산 이력(익절·미체결 정리·성과 제외)
  9302: {
    session: () => ok(dynBase(9302, {
      scanState: 'POSITION_MONITORING', currentCoinPair: 'KRW-SOL', currentPositionId: 72, currentPosition: curPos,
      availableKrw: 6133, totalAssetKrw: 20164.3, returnPct: 0.82,
      realizedPnl: 164.3, unrealizedPnl: -33.1, totalPnl: 131.2, totalFee: 21, grossPnl: 152.2,
      positionCount: 3, openPositionCount: 1, closedTradeCount: 1, winCount: 1, winRatePct: 100, avgPnl: 164, avgHoldMinutes: 200,
      bestPnl: 164.3, bestCoin: 'KRW-XRP', worstPnl: 164.3, worstCoin: 'KRW-XRP', exitReasonCounts: { TAKE_PROFIT: 1, FORCED_STOP: 1 },
    })),
    positions: () => ok([
      hist(72, { ...curPos, status: 'OPEN', exitPrice: null, realizedPnl: null, exitFee: 0, totalFee: 6.93, grossPnl: null, exitReason: null, closedAt: null, returnPct: -0.24, holdMinutes: 95, sellReason: null, sellAt: null }),
      hist(71, { coinPair: 'KRW-DOGE', size: 0, realizedPnl: null, exitPrice: null, exitReason: 'FORCED_STOP', countsTowardPerformance: false, returnPct: null, grossPnl: null, sellReason: null, sellAt: null, buyAt: null, openedAt: iso(1200), closedAt: iso(1190) }),
      hist(70, {}),
    ]),
    logs: (k) => ok(page([LIVE_LOG_DYN(k ?? '')(5, { coinPair: 'KRW-SOL', signal: 'BUY', wasExecuted: true, createdAt: iso(96), reason: 'MTF 정렬(합성)' })])),
  },
  // CLOSING·청산 진행
  9303: {
    session: () => ok(dynBase(9303, { scanState: 'POSITION_MONITORING', currentCoinPair: 'KRW-ETH', currentPositionId: 80,
      currentPosition: { ...curPos, id: 80, coinPair: 'KRW-ETH', status: 'CLOSING' } })),
    positions: () => ok([hist(80, { ...curPos, id: 80, coinPair: 'KRW-ETH', status: 'CLOSING', exitPrice: null, realizedPnl: null, exitReason: null, closedAt: null, sellAt: null })]),
    logs: () => ok(page([])),
  },
  // STOPPED — CLOSED 이력만, 마지막 감시목록
  9304: {
    session: () => ok(dynBase(9304, { status: 'STOPPED', scanState: null, stoppedAt: iso(60), realizedPnl: -88.12, totalPnl: -88.12, closedTradeCount: 2, winCount: 0, winRatePct: 0, avgPnl: -44, avgHoldMinutes: 340, exitReasonCounts: { STOP_LOSS: 2 } })),
    positions: () => ok([
      hist(91, { realizedPnl: -45.06, returnPct: -0.32, exitReason: 'STOP_LOSS', exitPrice: 873 }),
      hist(90, { coinPair: 'KRW-ETH', realizedPnl: -43.06, returnPct: -0.31, exitReason: 'STOP_LOSS' }),
    ]),
    logs: () => ok(page([])),
  },
  // 누락·불명 — 모드 누락, 상태 불명, 단계 불명, 감시목록 형식 오류, 손익 null
  9305: {
    session: () => ok(dynBase(9305, { tradingMode: undefined, status: 'PAUSED', scanState: 'FOO', watchlistJson: '{bad', realizedPnl: null, unrealizedPnl: undefined, totalPnl: null, totalAssetKrw: null })),
    positions: () => ok([hist(95, { status: 'WEIRD', realizedPnl: null })]),
  },
  // 조회 실패 — 보유 이력 success=false, 로그 500
  9306: {
    session: () => ok(dynBase(9306, { status: 'STOPPED', scanState: null, stoppedAt: iso(5) })),
    positions: () => fail('INTERNAL_ERROR'),
    logs: () => fail('INTERNAL_ERROR', 500),
  },
  // 오래된 자료
  9307: {
    session: () => (staleDynCount++ === 0 ? ok(dynBase(9307)) : fail('UNAVAILABLE', 503)),
    positions: () => ok([]), logs: () => ok(page([])),
  },
  // PAPER · CREATED · 감시목록 미수신
  9308: {
    session: () => ok(dynBase(9308, { tradingMode: 'PAPER', status: 'CREATED', scanState: null, startedAt: null, watchlistJson: null, watchlistRefreshedAt: null })),
    positions: () => ok([]), logs: () => ok(page([])),
  },
};

// ── 공통 읽기 ────────────────────────────────────────────────────────────────

const ACCOUNT = { apiKeyConfigured: true, availableKrw: 123456, lockedKrw: 0, fetchedAt: iso(0.5) };

export const sessionDetailHandlers = [
  http.get('/api/proxy/api/v1/trading/sessions/:id', ({ params }) => LIVE[Number(params.id)]?.session?.()),
  http.get('/api/proxy/api/v1/trading/sessions/:id/positions', ({ params }) => LIVE[Number(params.id)]?.positions?.()),
  http.get('/api/proxy/api/v1/trading/sessions/:id/orders', ({ params }) => LIVE[Number(params.id)]?.orders?.()),
  http.get('/api/proxy/api/v1/trading/sessions/:id/chart', ({ params }) => LIVE[Number(params.id)]?.chart?.()),
  http.get('/api/proxy/api/v1/dynamic-sessions/:id', ({ params }) => DYN[Number(params.id)]?.session?.()),
  http.get('/api/proxy/api/v1/dynamic-sessions/:id/positions', ({ params }) => DYN[Number(params.id)]?.positions?.()),
  http.get('/api/proxy/api/v1/logs/strategy', ({ request }) => {
    const u = new URL(request.url);
    const id = Number(u.searchParams.get('sessionId'));
    const type = u.searchParams.get('sessionType');
    if (type === 'LIVE' && LIVE[id]) return LIVE[id].logs?.() ?? ok(page([]));
    if ((type === 'DYNAMIC' || type === 'DYN_PAPER') && DYN[id]) return DYN[id].logs?.(type) ?? ok(page([]));
    return undefined;
  }),
  http.get('/api/proxy/api/v1/account/summary', () => ok(ACCOUNT)),
];
