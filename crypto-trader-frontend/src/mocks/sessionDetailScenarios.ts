/**
 * 세션 상세(LIVE·DYNAMIC) 화면 확인용 **합성** 시나리오 — FE03 1차.
 *
 * 값은 전부 시험이 정한 대역이다(운영·실측·과거 모의 성과 아님). 응답 필드 이름은 backend 7afb5df5 의
 * TradingController(엔티티 직렬화)·DynamicSessionController(toMap/toHistoryMap/buildPnlBreakdown)·LogController 를 따른다.
 * 주문·누적 한도는 backend 12af16c0 의 OrderView·SessionOrderPageView·TrialCostCapView 를 따른다(허용 필드만 — 실패 원문·거래소 주문번호 전체값 없음).
 *
 * 시나리오 id 범위: LIVE 9201~9299, DYNAMIC 9301~9399. 그 밖의 id 는 처리하지 않고(undefined 반환) 기존 핸들러로 넘긴다.
 * 쓰기(POST/DELETE)는 여기서 다루지 않는다 — 화면 확인 시험은 쓰기 요청이 0건이어야 한다.
 */
import { http, HttpResponse, delay } from 'msw';

const T0 = Date.parse('2026-11-29T00:00:00Z');
export const iso = (minAgo: number) => new Date(T0 - minAgo * 60_000).toISOString();
export const ok = (data: unknown) => HttpResponse.json({ success: true, data, error: null });
// 원문 메시지에 SQL·내부 경로를 일부러 넣는다 — 화면이 이를 노출하지 않아야 한다.
const LEAK = 'ERROR: relation "position" does not exist; SELECT * FROM position WHERE api_token=SECRET-e2e';
export const fail = (code: string, status = 200) => HttpResponse.json({ success: false, data: null, error: { code, message: LEAK } }, { status });
const page = (content: unknown[]) => ({ content, totalElements: content.length, totalPages: 1, number: 0 });

// ── LIVE ──────────────────────────────────────────────────────────────────────

export const liveBase = (id: number, over: Record<string, unknown> = {}) => ({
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

/**
 * OrderView 허용 필드 한 행. sessionKind/sessionId 는 핸들러가 경로 세션으로 채운다(over 로 일부러 어긋나게 할 수 있다).
 * 🔴 failedReason·exchangeOrderId·responseJson·clientOrderId·intentOwner 는 계약상 없다 — 넣지 않는다.
 */
export const order = (id: number, over: Record<string, unknown>): Record<string, unknown> => ({
  id, positionId: 1, coinPair: 'KRW-BTC', side: 'BUY', orderType: 'MARKET', price: 140000000, quantity: 14000,
  state: 'FILLED', filledQuantity: 0.0001, reservedKrw: 14007, executedFunds: 14000,
  appliedExecutedFunds: 14000, appliedPaidFee: 7, reportedExecutedFunds: 14000, reportedPaidFee: 7, reportedExecutedVolume: 0.0001,
  reportedState: 'done', feeSource: 'REPORTED', fillPriceSource: null,
  fillAccountingPending: false, settlementFinal: true, failureCode: null, hasFailedReason: false, unknownReason: null,
  signalReason: 'SMA20 상향 돌파(합성)', hasExchangeOrderId: true, exchangeOrderIdTail: `…e2e${String(id).padStart(3, '0')}`,
  createdAt: iso(601), intentCommittedAt: iso(601), claimedAt: iso(601), submittedAt: iso(601), filledAt: iso(600),
  cancelledAt: null, cancelRequestedAt: null, cancelConfirmedAt: null, sellAppliedAt: null, reportedObservedAt: iso(600), ...over,
});

/** 계약 경계를 한 번에 보이는 주문 9행 — 실패 코드/원문만/식별값 짧음/불명/NULL/부분 체결/취소 전 일부 체결/정정/수수료 추정. */
const contractOrders = (base: number, coin: string) => [
  order(base + 9, { coinPair: coin, state: 'FAILED', filledQuantity: 0, failureCode: 'EXCHANGE_REJECTED', hasFailedReason: true, hasExchangeOrderId: false, exchangeOrderIdTail: null, filledAt: null, settlementFinal: false, appliedExecutedFunds: null, appliedPaidFee: null, signalReason: '계약-실패코드', createdAt: iso(10) }),
  order(base + 8, { coinPair: coin, state: 'FAILED', filledQuantity: 0, failureCode: null, hasFailedReason: true, hasExchangeOrderId: true, exchangeOrderIdTail: null, filledAt: null, settlementFinal: false, appliedExecutedFunds: null, appliedPaidFee: null, signalReason: '계약-원문만', createdAt: iso(20) }),
  order(base + 7, { coinPair: coin, state: 'UNKNOWN', filledQuantity: null, unknownReason: 'SUBMIT_TIMEOUT', filledAt: null, settlementFinal: false, appliedExecutedFunds: null, appliedPaidFee: null, reportedState: null, signalReason: '계약-불명', createdAt: iso(30) }),
  order(base + 6, { coinPair: coin, state: null, side: null, settlementFinal: null, fillAccountingPending: null, signalReason: '계약-NULL', createdAt: iso(40) }),
  order(base + 5, { coinPair: coin, side: 'SELL', orderType: 'MARKET', price: null, quantity: 0.0003, state: 'PARTIAL_FILLED', filledQuantity: 0.0001, filledAt: null, settlementFinal: false, fillAccountingPending: true, signalReason: '계약-부분체결', createdAt: iso(50) }),
  order(base + 4, { coinPair: coin, side: 'SELL', orderType: 'LIMIT', quantity: 0.0003, state: 'CANCELLED', filledQuantity: 0.0001, cancelledAt: iso(55), settlementFinal: false, signalReason: '계약-취소일부', createdAt: iso(60) }),
  order(base + 3, { coinPair: coin, reportedExecutedFunds: 14000, appliedExecutedFunds: 13990, settlementFinal: true, signalReason: '계약-정정', createdAt: iso(70) }),
  order(base + 2, { coinPair: coin, feeSource: 'ESTIMATED', reportedPaidFee: null, settlementFinal: false, signalReason: '계약-추정수수료', createdAt: iso(80) }),
  order(base + 1, { coinPair: coin, signalReason: '계약-정상체결', createdAt: iso(90) }),
];
const manyOrders = (base: number, coin: string, n: number) => Array.from({ length: n }, (_, i) =>
  order(base + i, { coinPair: coin, createdAt: iso(1000 + i * 10), signalReason: `합성 과거 주문 ${i + 1}` }));

/** page/size/sort(createdAt|id[,asc|desc]) 를 backend SessionOrderPages 와 같은 뜻으로 적용한다. 잘못된 입력은 null(INVALID_REQUEST). */
function applyPage(all: Record<string, unknown>[], u: URL) {
  const page = Number(u.searchParams.get('page') ?? '0');
  const size = Number(u.searchParams.get('size') ?? '20');
  const sort = (u.searchParams.get('sort') ?? 'createdAt,desc').trim();
  const [key, dirRaw = 'desc'] = sort.split(',');
  if (!(page >= 0) || !(size >= 1 && size <= 100) || !['createdAt', 'id'].includes(key) || !['asc', 'desc'].includes(dirRaw)) return null;
  const dir = dirRaw === 'asc' ? 1 : -1;
  const v = (o: Record<string, unknown>) => (key === 'id' ? Number(o.id) : Date.parse(String(o.createdAt)));
  const sorted = [...all].sort((a, b) => (v(a) - v(b)) * dir || (Number(a.id) - Number(b.id)) * dir);
  const content = sorted.slice(page * size, page * size + size);
  return { page, size, sort, content, totalElements: all.length, totalPages: Math.ceil(all.length / size) };
}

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
  session?: () => Response; positions?: () => Response; orders?: () => Response | Record<string, unknown>[]; logs?: () => Response; chart?: () => Response;
};

let staleCount = 0;
let staleDynCount = 0;
let livePos9212 = 0;   // F2① 첫 포지션 조회만 성공
let dynHist9309 = 0;   // F2① 첫 보유 이력 조회만 성공
let dynOrders9315 = 0; // 주문 첫 조회만 성공
const DYN_PAPER_IDS = new Set([9308]);

const LIVE: Record<number, LiveScenario> = {
  // CREATED — 아직 시작 전, 모든 목록이 정상 응답의 0건
  9201: {
    session: () => ok(liveBase(9201, { status: 'CREATED', startedAt: null })),
    positions: () => ok([]), orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // RUNNING/HOLD — OPEN 보유 1건, 과거 CLOSED(양수 과거 수량), 작은 비영 실현 손익, HOLD·차단 로그
  9202: {
    session: () => ok(liveBase(9202, { availableKrw: 5986, totalAssetKrw: 20000.004 })),
    positions: () => ok([
      pos(2, { unrealizedPnl: -61.2, realizedPnl: 0 }),
      pos(1, { status: 'CLOSED', size: 0.0001, realizedPnl: 0.004, openedAt: iso(2800), closedAt: iso(2000), exitReason: 'STRATEGY_SIGNAL' }),
    ]),
    orders: () => [
      order(12, { positionId: 2 }),
      order(11, { positionId: 1, side: 'SELL', quantity: 0.0001, createdAt: iso(2001), filledAt: iso(2000), signalReason: 'SMA20 하향(합성)' }),
      order(10, { positionId: 1, createdAt: iso(2801), filledAt: iso(2800) }),
    ],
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
    orders: () => [
      order(32, { positionId: 3, coinPair: 'KRW-ETH', side: 'SELL', orderType: 'MARKET', price: null, quantity: 0.003, state: 'PARTIAL_FILLED', filledQuantity: 0.0012, filledAt: null, settlementFinal: false, fillAccountingPending: true, createdAt: iso(2) }),
      order(31, { positionId: 3, coinPair: 'KRW-ETH', state: 'UNKNOWN', filledQuantity: null, filledAt: null, settlementFinal: false, createdAt: iso(50) }),
      order(30, { positionId: 3, coinPair: 'KRW-ETH', createdAt: iso(300), filledAt: iso(300), quantity: 14000, filledQuantity: 0.003 }),
    ],
    logs: () => ok(page([logRow(301, { coinPair: 'KRW-ETH', signal: 'SELL', wasExecuted: true, createdAt: iso(2), reason: '손절선 접근(합성)' })])),
    chart: () => ok({ candles: candles(12), orders: [] }),
  },
  // STOPPED 정상 — CLOSED 만, 양수 과거 수량
  9204: {
    session: () => ok(liveBase(9204, { status: 'STOPPED', stoppedAt: iso(30), availableKrw: 19950.5, totalAssetKrw: 19950.5 })),
    positions: () => ok([pos(4, { status: 'CLOSED', size: 0.0001, realizedPnl: -49.5, closedAt: iso(31), exitReason: 'FORCED_STOP' })]),
    orders: () => [order(41, { positionId: 4, side: 'SELL', quantity: 0.0001, createdAt: iso(31), filledAt: iso(31) })],
    logs: () => ok(page([])), chart: () => ok({ candles: candles(6), orders: [] }),
  },
  // 누락 숫자·불명 상태 — STOPPED 인데 OPEN 잔량, 모드 누락, 상태 불명 포지션, realizedPnl null
  9205: {
    session: () => ok(liveBase(9205, { sessionType: undefined, status: 'STOPPED', stoppedAt: iso(10), totalAssetKrw: null, availableKrw: 'NaN', stopLossPct: null })),
    positions: () => ok([
      pos(51, { realizedPnl: null, unrealizedPnl: null }),
      pos(52, { status: 'HALTED', realizedPnl: 5 }),
    ]),
    orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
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
    positions: () => ok([]), orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // RUNNING 거래 0 — 판단 로그 0건(입력 준비 전과 구분 불가)
  9209: {
    session: () => ok(liveBase(9209)),
    positions: () => ok([]), orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: candles(3), orders: [] }),
  },
  // ── 2차 보완 경계(F1~F3) ──
  // F1 — 매수대금 7,500·매수수수료 3.75·순매도 7,501·저장 실현 +1. +1 을 경제적 순이익으로, −2.75 를 화면 재계산으로 확정하지 않는다.
  9210: {
    session: () => ok(liveBase(9210, { status: 'STOPPED', stoppedAt: iso(30), initialCapital: 7503.75, availableKrw: 7504.75, totalAssetKrw: 7504.75 })),
    positions: () => ok([pos(101, { status: 'CLOSED', size: 0.0001, entryPrice: 75000000, avgPrice: 75000000, investedKrw: 7500, positionFee: 3.75, realizedPnl: 1, closedAt: iso(31), exitReason: 'STRATEGY_SIGNAL' })]),
    orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // F3 — CLOSED·수량 0 세 갈래: 실현값 있음 / 원천 누락 / ENTRY_REJECTED(LIVE 응답엔 주문 수가 없어 무거래 확정 불가)
  9211: {
    session: () => ok(liveBase(9211, { status: 'STOPPED', stoppedAt: iso(30) })),
    positions: () => ok([
      pos(113, { status: 'CLOSED', size: 0, realizedPnl: 3, closedAt: iso(40), exitReason: 'STRATEGY_SIGNAL' }),
      pos(112, { status: 'CLOSED', size: 0, realizedPnl: null, closedAt: iso(50), exitReason: null }),
      pos(111, { status: 'CLOSED', size: 0, realizedPnl: null, closedAt: iso(60), exitReason: 'ENTRY_REJECTED' }),
    ]),
    orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // F2① — 정상 빈 목록 → 갱신 500(세션은 계속 정상)
  9212: {
    session: () => ok(liveBase(9212)),
    positions: () => (livePos9212++ === 0 ? ok([]) : fail('INTERNAL_ERROR', 500)),
    orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // F2② — 상태 불명 포지션만 존재(current 배열은 빈다)
  9213: {
    session: () => ok(liveBase(9213)),
    positions: () => ok([pos(131, { status: 'HALTED' })]),
    orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // ── 읽기 API 통합(12af16c0) ──
  // OrderView 계약 경계 9행 + 과거 주문 16행(2쪽) — 실패 원문 비공개·식별값 꼬리·정산 표시·정정·부분 체결·NULL/불명
  9214: {
    session: () => ok(liveBase(9214)),
    positions: () => ok([]), orders: () => [...contractOrders(1400, 'KRW-BTC'), ...manyOrders(1500, 'KRW-BTC', 16)],
    logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
  // 응답 범위 불일치 — LIVE 주문 응답에 다른 세션 종류(같은 번호의 DYNAMIC) 행이 섞임
  9215: {
    session: () => ok(liveBase(9215)),
    positions: () => ok([]), orders: () => [order(1601, {}), order(1600, { sessionKind: 'DYNAMIC' })],
    logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }),
  },
};

// ── DYNAMIC ──────────────────────────────────────────────────────────────────

export const dynBase = (id: number, over: Record<string, unknown> = {}) => ({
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

// 과거 참조 시나리오(9331~9340) 공용 — 합성 값
const STOPPED_PAST = { status: 'STOPPED', scanState: 'POSITION_MONITORING', currentCoinPair: 'KRW-SOL', stoppedAt: iso(30),
  realizedPnl: -60.97, totalPnl: -60.97, closedTradeCount: 1, exitReasonCounts: { FORCED_STOP: 1 } };
const pastPos = (id: number) => ({ id, coinPair: 'KRW-SOL', entryPrice: 99150, avgPrice: 99150, size: 0.0554715, investedKrw: 5502.75,
  stopLossPrice: 94192.5, takeProfitPrice: null, unrealizedPnl: 0, entryFee: 2.75, status: 'CLOSED', rulesetHash: 'synthetic01',
  marketRegime: null, openedAt: iso(300) });
const pastHist = (id: number) => hist(id, { coinPair: 'KRW-SOL', size: 0.0554715, entryPrice: 99150, avgPrice: 99150, exitPrice: 98100,
  investedKrw: 5502.75, realizedPnl: -60.97, exitReason: 'FORCED_STOP', countsTowardPerformance: true, openedAt: iso(300), closedAt: iso(31) });
let pastHist9334 = 0;
let pastSess9338 = 0;

type DynOrders = Response | Record<string, unknown>[] | { rows: Record<string, unknown>[]; envelope?: Record<string, unknown>; delayMs?: (page: number) => number };
const DYN: Record<number, { session?: () => Response; positions?: () => Response; logs?: (kind: string | null) => Response; orders?: () => DynOrders }> = {
  // 무보유 SCANNING — 유휴(구독 0 정상)
  9301: {
    session: () => ok(dynBase(9301)),
    positions: () => ok([]),
    orders: () => ({ rows: [], delayMs: () => 1500 }), // 세션 전환 시험: 늦게 와도 이전 세션(9302) 주문을 보여 주지 않아야 한다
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
    // 계약 경계 9행 + 과거 16행 = 25행(2쪽). 둘째 쪽은 1.5초 늦게 와 '이전 쪽 행을 보여 주지 않음'을 확인한다.
    orders: () => ({ rows: [...contractOrders(2400, 'KRW-SOL'), ...manyOrders(2500, 'KRW-XRP', 16)], delayMs: p => (p > 0 ? 1500 : 0) }),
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
    orders: () => fail('INTERNAL_ERROR'),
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
  // ── 2차 보완 경계(F1~F3) ──
  // F2① — SCANNING, 정상 빈 이력 → 갱신 500(세션은 계속 정상)
  9309: {
    session: () => ok(dynBase(9309)),
    positions: () => (dynHist9309++ === 0 ? ok([]) : fail('INTERNAL_ERROR', 500)),
    logs: () => ok(page([])),
  },
  // ── 읽기 API 통합(12af16c0) ──
  // 주문 응답 범위 불일치 — REAL 세션인데 봉투가 DYN_PAPER 로 옴
  9314: {
    session: () => ok(dynBase(9314)),
    positions: () => ok([]), logs: () => ok(page([])),
    orders: () => ({ rows: [], envelope: { sessionKind: 'DYN_PAPER', tradingMode: 'PAPER' } }),
  },
  // 주문 오래된 자료 — 첫 응답 성공 뒤 503
  9315: {
    session: () => ok(dynBase(9315)),
    positions: () => ok([]), logs: () => ok(page([])),
    orders: () => (dynOrders9315++ === 0 ? [order(3501, { coinPair: 'KRW-ETH' })] : fail('UNAVAILABLE', 503)),
  },
  // F2② — 상태 불명 포지션만 존재
  9310: {
    session: () => ok(dynBase(9310)),
    positions: () => ok([hist(140, { status: 'WEIRD', exitPrice: null, realizedPnl: null, closedAt: null })]),
    logs: () => ok(page([])),
  },
  // F2③ — 세션 응답엔 currentPosition 이 있는데 이력은 빈 목록
  9311: {
    session: () => ok(dynBase(9311, { scanState: 'POSITION_MONITORING', currentCoinPair: 'KRW-SOL', currentPositionId: 72, currentPosition: curPos })),
    positions: () => ok([]),
    logs: () => ok(page([])),
  },
  // ── 종료 세션의 과거 포지션 참조(overnight-order-20261201 §3) — 값은 합성. 12-01 #94 화면(STOPPED·#4330 CLOSED·포인터 잔존)의 모양만 따른다.
  // 정상: STOPPED + 포인터 4330 + currentPosition.status=CLOSED + 이력의 4330 CLOSED(강제정지, 기록 수량 남음)
  9331: {
    session: () => ok(dynBase(9331, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4330) })),
    positions: () => ok([pastHist(4330)]), logs: () => ok(page([])),
  },
  // RUNNING + 열린 참조 — 과거 참조로 바꾸지 않는다(현재 보유 1건)
  9332: {
    session: () => ok(dynBase(9332, { scanState: 'POSITION_MONITORING', currentCoinPair: 'KRW-SOL', currentPositionId: 4340,
      currentPosition: { ...curPos, id: 4340 } })),
    positions: () => ok([hist(4340, { ...curPos, id: 4340, status: 'OPEN', exitPrice: null, realizedPnl: null, exitReason: null, closedAt: null, sellAt: null }), pastHist(4330)]),
    logs: () => ok(page([])),
  },
  // 이력 조회 실패
  9333: {
    session: () => ok(dynBase(9333, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4330) })),
    positions: () => fail('INTERNAL_ERROR', 500), logs: () => ok(page([])),
  },
  // 이력 오래됨 — 첫 응답 성공 뒤 503
  9334: {
    session: () => ok(dynBase(9334, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4330) })),
    positions: () => (pastHist9334++ === 0 ? ok([pastHist(4330)]) : fail('UNAVAILABLE', 503)), logs: () => ok(page([])),
  },
  // 없는 참조 — 포인터 4330 이 이력에 없음(다른 CLOSED 행만)
  9335: {
    session: () => ok(dynBase(9335, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: null })),
    positions: () => ok([pastHist(4329)]), logs: () => ok(page([])),
  },
  // 불명 행 — 참조는 CLOSED 지만 상태 불명 행이 섞임
  9336: {
    session: () => ok(dynBase(9336, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4330) })),
    positions: () => ok([pastHist(4330), hist(4331, { status: 'WEIRD', realizedPnl: null, closedAt: null })]), logs: () => ok(page([])),
  },
  // 일치하지 않는 ID — currentPositionId 4330, currentPosition.id 4331
  9337: {
    session: () => ok(dynBase(9337, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4331) })),
    positions: () => ok([pastHist(4330), pastHist(4331)]), logs: () => ok(page([])),
  },
  // 세션 오래됨 — 첫 응답 성공 뒤 503(이력은 계속 정상)
  9338: {
    session: () => (pastSess9338++ === 0 ? ok(dynBase(9338, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4330) })) : fail('UNAVAILABLE', 503)),
    positions: () => ok([pastHist(4330)]), logs: () => ok(page([])),
  },
  // 참조는 CLOSED 지만 다른 OPEN 행이 남음(정지 뒤 잔존) — 과거 참조로 덮지 않고 현재 보유로 보인다
  9339: {
    session: () => ok(dynBase(9339, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: pastPos(4330) })),
    positions: () => ok([pastHist(4330), hist(4341, { ...curPos, id: 4341, coinPair: 'KRW-XRP', status: 'OPEN', exitPrice: null, realizedPnl: null, exitReason: null, closedAt: null, sellAt: null })]),
    logs: () => ok(page([])),
  },
  // currentPosition.status 가 CLOSED 가 아님(응답 사이 불일치) — 이력은 CLOSED
  9340: {
    session: () => ok(dynBase(9340, { ...STOPPED_PAST, currentPositionId: 4330, currentPosition: { ...pastPos(4330), status: 'CLOSING' } })),
    positions: () => ok([pastHist(4330)]), logs: () => ok(page([])),
  },
  // F1 — 매수대금 7,500·매수수수료 3.75·순매도 7,501·저장 실현 +1. 서버 환산 수수료·가정 손익으로 화면이 순손익을 재구성하지 않는다.
  9312: {
    session: () => ok(dynBase(9312, { status: 'STOPPED', scanState: null, stoppedAt: iso(30), initialCapital: 7503.75, availableKrw: 7504.75, totalAssetKrw: 7504.75,
      realizedPnl: 1, totalPnl: 1, totalFee: 7.5, grossPnl: 8.5, closedTradeCount: 1, winCount: 1, winRatePct: 100, avgPnl: 1, avgHoldMinutes: 60,
      bestPnl: 1, bestCoin: 'KRW-XRP', worstPnl: 1, worstCoin: 'KRW-XRP', exitReasonCounts: { STRATEGY_SIGNAL: 1 } })),
    positions: () => ok([hist(150, { size: 10, entryPrice: 750, avgPrice: 750, investedKrw: 7500, exitPrice: 750.1, realizedPnl: 1,
      entryFee: 3.75, exitFee: 3.75, totalFee: 7.5, positionFee: 7.5, grossPnl: 8.5, exitReason: 'STRATEGY_SIGNAL', returnPct: 0.01, holdMinutes: 60, orderCount: 2 })]),
    logs: () => ok(page([])),
  },
  // F3 — CLOSED·수량 0 세 갈래: 주문2·실현값 있음 / 원천 누락 / ENTRY_REJECTED·주문0(무거래 확정)
  9313: {
    session: () => ok(dynBase(9313, { status: 'STOPPED', scanState: null, stoppedAt: iso(30), realizedPnl: 12.5, totalPnl: 12.5, closedTradeCount: 0,
      exitReasonCounts: { STRATEGY_SIGNAL: 1, UNKNOWN: 1, ENTRY_REJECTED: 1 } })),
    positions: () => ok([
      hist(163, { coinPair: 'KRW-ETH', size: 0, orderCount: 2, realizedPnl: 12.5, exitPrice: 905, exitReason: 'STRATEGY_SIGNAL', returnPct: 0.09 }),
      hist(162, { coinPair: 'KRW-SOL', size: 0, orderCount: undefined, realizedPnl: null, exitPrice: null, exitReason: null, countsTowardPerformance: false,
        returnPct: null, totalFee: null, buyReason: null, sellReason: null, buyAt: null, sellAt: null }),
      hist(161, { coinPair: 'KRW-DOGE', size: 0, orderCount: 0, realizedPnl: null, exitPrice: null, exitReason: 'ENTRY_REJECTED', countsTowardPerformance: false,
        returnPct: null, totalFee: 0, buyReason: null, sellReason: null, buyAt: null, sellAt: null }),
    ]),
    logs: () => ok(page([])),
  },
};

// ── 시험 누적 한도(전역 GET) ────────────────────────────────────────────────
// 한도는 전역 값이라 경로에 세션이 없다. 시험은 요청을 보낸 화면 주소(referrer)의 세션 번호로 변형을 고른다.

const capOk = (over: Record<string, unknown> = {}) => ({
  asOf: iso(0.2), enabled: true, configProblem: null, configProblemDetail: null, trialId: 'e2e-trial-a',
  capKrw: 31000, priorKrw: 1234.5, epoch: iso(5000), feeRate: 0.0025, nonMembers: 'REJECT',
  members: [{ kind: 'LIVE', id: 9202, memberValid: true, problems: [] }, { kind: 'DYNAMIC', id: 9302, memberValid: true, problems: [] }],
  blockingProblem: null,
  usage: { includesPriorKrw: true, boundKrw: 9876.25, confirmedKrw: 8765.75, memberRowsBoundKrw: 8641.75, rows: 4, confirmedRows: 3,
    unconfirmedRows: 1, provenZeroRows: 0, remainingBoundKrw: 21123.75, exceeded: false },
  rowProblem: null, lastDecision: null, lastDecisionSource: 'NOT_COLLECTED', snapshot: 'REPEATABLE_READ', ...over,
});
const CAP_OFF = { asOf: iso(0.2), enabled: false, configProblem: null, configProblemDetail: null, trialId: null, capKrw: null, priorKrw: null,
  epoch: null, feeRate: null, nonMembers: null, members: null, blockingProblem: null, usage: null, rowProblem: null, lastDecision: null,
  lastDecisionSource: 'NOT_COLLECTED', snapshot: 'REPEATABLE_READ' };

const CAP: Record<string, () => Response> = {
  'LIVE:9204': () => ok(CAP_OFF),
  'LIVE:9203': () => ok({ ...CAP_OFF, enabled: true, configProblem: 'TRIAL_COST_CAP_INVALID', configProblemDetail: 'cap-krw 형식 오류(합성)', blockingProblem: 'TRIAL_COST_CAP_INVALID' }),
  'LIVE:9206': () => HttpResponse.json({ success: false, data: null, error: { code: 'TRIAL_COST_CAP_READ_FAILED', message: LEAK } }, { status: 503 }),
  'LIVE:9209': () => ok(capOk({ nonMembers: 'ALLOW' })),
  'DYNAMIC:9304': () => ok(capOk({ members: [{ kind: 'LIVE', id: 9202, memberValid: true, problems: [] }, { kind: 'DYNAMIC', id: 9304, memberValid: false, problems: ['NOT_REAL'] }],
    blockingProblem: 'TRIAL_COST_CAP_MEMBER_INVALID' })),
  'DYNAMIC:9313': () => ok(capOk({ members: [{ kind: 'DYNAMIC', id: 9313, memberValid: true, problems: [] }], usage: null, rowProblem: 'TRIAL_COST_CAP_ROW_INVALID', blockingProblem: 'TRIAL_COST_CAP_ROW_INVALID' })),
  'DYNAMIC:9312': () => ok(capOk({ trialId: 'e2e-trial-b', capKrw: 12000, members: [{ kind: 'DYNAMIC', id: 9312, memberValid: true, problems: [] }],
    usage: { includesPriorKrw: true, boundKrw: 12500.5, confirmedKrw: 12000.25, memberRowsBoundKrw: 11266, rows: 6, confirmedRows: 6, unconfirmedRows: 0, provenZeroRows: 1, remainingBoundKrw: -500.5, exceeded: true } })),
};
function capFor(referrer: string): Response {
  const path = (() => { try { return new URL(referrer).pathname; } catch { return ''; } })();
  const dyn = path.match(/^\/trading\/dynamic\/(\d+)/);
  const live = path.match(/^\/trading\/(\d+)/);
  const k = dyn ? `DYNAMIC:${dyn[1]}` : live ? `LIVE:${live[1]}` : '';
  return (CAP[k] ?? (() => ok(capOk())))();
}

// ── 감시 임대(전역 GET) ──────────────────────────────────────────────────────
// backend 48f44109 SupervisionLease.view 모양. 회원만 targets 에 온다. 세션은 화면 주소(referrer)로 고른다.
// 기본값은 '비활성'(기존 동작) — 다른 시험 화면의 판정을 바꾸지 않는다. 값은 합성이다.
const BOOT = '0f0e0d0c-1111-4222-8333-944455556666';
const leaseT = (target: string, over: Record<string, unknown> = {}) => ({
  target, valid: false, leaseHolder: null, remainingMillis: 0, renewCount: null, consecutiveFailures: 0, lastFailureCode: null, ...over,
});
const leaseOn = (targets: Record<string, unknown>[], over: Record<string, unknown> = {}) => ({
  enabled: true, configValid: true, configProblem: null, productBootId: BOOT, ttlMaxSeconds: 90, holder: 'pair94-cont',
  settleGraceSeconds: 900, targets, ...over,
});
const LEASE_OFF = { enabled: false, configValid: false, configProblem: null, productBootId: BOOT, ttlMaxSeconds: 90, holder: null,
  settleGraceSeconds: null, targets: [] };
let leaseStale9358 = 0;
const LEASE: Record<string, () => Response> = {
  // 대상 회원 — 사용자 직접 시작 뒤 감시 미연결: 부여 기록 없음 → 신규 매수 차단
  'DYNAMIC:9350': () => ok(leaseOn([leaseT('DYNAMIC:9350')])),
  // 대상 회원 — 유효(조회 시점 80초)
  'DYNAMIC:9351': () => ok(leaseOn([leaseT('DYNAMIC:9351', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 80000, renewCount: 42 })])),
  // 대상 회원 — 만료 + 최근 갱신 실패
  'DYNAMIC:9352': () => ok(leaseOn([leaseT('DYNAMIC:9352', { leaseHolder: 'pair94-cont', renewCount: 17, consecutiveFailures: 3, lastFailureCode: 'SUPERVISION_LEASE_NOT_QUIET' })])),
  // 부분/무효 설정 — 회원이어도 아니어도 모든 REAL 신규 매수 차단
  'DYNAMIC:9353': () => ok({ ...LEASE_OFF, enabled: true, configValid: false, configProblem: 'review-pin 형식 오류(소문자 16진 64자)', targets: [] }),
  'DYNAMIC:9354': () => HttpResponse.json({ success: false, data: null, error: { code: 'SERVICE_UNAVAILABLE', message: LEAK } }, { status: 503 }),
  'DYNAMIC:9355': () => HttpResponse.json({ success: false, data: null, error: { code: 'NOT_FOUND', message: LEAK } }, { status: 404 }),   // 구판(경로 없음)
  // 형식 오류 — valid 가 문자열(0·허용으로 바꾸지 않아야 함)
  'DYNAMIC:9356': () => ok(leaseOn([{ ...leaseT('DYNAMIC:9356'), valid: 'true' }])),
  // 유효지만 조회 시점 남은 시간이 1초 — 관측 뒤 지나면 현재 미확인
  'DYNAMIC:9357': () => ok(leaseOn([leaseT('DYNAMIC:9357', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 1000, renewCount: 5 })])),
  // 첫 조회만 유효, 이후 갱신 실패 → 오래된 자료
  'DYNAMIC:9358': () => (leaseStale9358++ === 0
    ? ok(leaseOn([leaseT('DYNAMIC:9358', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 85000, renewCount: 9 })]))
    : HttpResponse.json({ success: false, data: null, error: { code: 'SERVICE_UNAVAILABLE', message: LEAK } }, { status: 503 })),
  // PAPER — 임대 회원이 아니며 실자금 보호 대상도 아님(설정 무효여도 PAPER 는 대상 아님)
  'DYNAMIC:9359': () => ok({ ...LEASE_OFF, enabled: true, configValid: false, configProblem: 'members 형식 오류', targets: [] }),
  // 비회원 #203 형 LIVE — 유효 설정, 회원은 DYNAMIC 만
  'LIVE:9230': () => ok(leaseOn([leaseT('DYNAMIC:9350')])),
  // LIVE 비회원이지만 설정 무효 → 차단
  'LIVE:9231': () => ok({ ...LEASE_OFF, enabled: true, configValid: false, configProblem: 'settle-grace-seconds 범위 밖', targets: [] }),
  // (12-02 후속) 서버 정의와 모순 — 상태를 고르지 않고 형식 실패(현재 미확인)
  // 비활성인데 유효 대상 행
  'DYNAMIC:9360': () => ok({ ...LEASE_OFF, targets: [leaseT('DYNAMIC:9360', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 90000, renewCount: 1 })] }),
  // 같은 대상이 유효/무효 두 번
  'DYNAMIC:9361': () => ok(leaseOn([leaseT('DYNAMIC:9361', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 90000, renewCount: 1 }), leaseT('DYNAMIC:9361')])),
  // 유효 설정인데 holder 결측
  'DYNAMIC:9362': () => ok(leaseOn([leaseT('DYNAMIC:9362', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 90000, renewCount: 1 })], { holder: null })),
  // 유효(조회 시점 90초) — 브라우저 시계 후퇴 시험용
  'DYNAMIC:9363': () => ok(leaseOn([leaseT('DYNAMIC:9363', { valid: true, leaseHolder: 'pair94-cont', remainingMillis: 90000, renewCount: 3 })])),
};
function leaseFor(referrer: string): Response {
  const path = (() => { try { return new URL(referrer).pathname; } catch { return ''; } })();
  const dyn = path.match(/^\/trading\/dynamic\/(\d+)/);
  const live = path.match(/^\/trading\/(\d+)/);
  const k = dyn ? `DYNAMIC:${dyn[1]}` : live ? `LIVE:${live[1]}` : '';
  return (LEASE[k] ?? (() => ok(LEASE_OFF)))();
}
const LEASE_DYN_IDS = [9350, 9351, 9352, 9353, 9354, 9355, 9356, 9357, 9358, 9359, 9360, 9361, 9362, 9363];
for (const id of LEASE_DYN_IDS) {
  DYN[id] = {
    session: () => ok(dynBase(id, id === 9359 ? { tradingMode: 'PAPER' } : {})),
    positions: () => ok([]), orders: () => [], logs: () => ok(page([])),
  };
}
DYN_PAPER_IDS.add(9359);
for (const id of [9230, 9231]) {
  LIVE[id] = { session: () => ok(liveBase(id)), positions: () => ok([]), orders: () => [], logs: () => ok(page([])), chart: () => ok({ candles: [], orders: [] }) };
}

// ── 공통 읽기 ────────────────────────────────────────────────────────────────

const ACCOUNT = { apiKeyConfigured: true, availableKrw: 123456, lockedKrw: 0, fetchedAt: iso(0.5) };

export const sessionDetailHandlers = [
  http.get('/api/proxy/api/v1/trading/sessions/:id', ({ params }) => LIVE[Number(params.id)]?.session?.()),
  http.get('/api/proxy/api/v1/trading/sessions/:id/positions', ({ params }) => LIVE[Number(params.id)]?.positions?.()),
  http.get('/api/proxy/api/v1/trading/sessions/:id/orders', ({ params, request }) => {
    const id = Number(params.id);
    const r = LIVE[id]?.orders?.();
    if (r === undefined || r instanceof Response) return r;
    const p = applyPage(r.map(o => ({ sessionKind: 'LIVE', sessionId: id, ...o })), new URL(request.url));
    if (!p) return fail('INVALID_REQUEST', 400);
    // Spring PageImpl 직렬화 키(content·totalElements·totalPages·number·size·first·last …)
    return ok({ content: p.content, totalElements: p.totalElements, totalPages: p.totalPages, number: p.page, size: p.size,
      numberOfElements: p.content.length, first: p.page === 0, last: p.page >= p.totalPages - 1, empty: p.content.length === 0 });
  }),
  http.get('/api/proxy/api/v1/trading/sessions/:id/chart', ({ params }) => LIVE[Number(params.id)]?.chart?.()),
  http.get('/api/proxy/api/v1/dynamic-sessions/:id', ({ params }) => DYN[Number(params.id)]?.session?.()),
  http.get('/api/proxy/api/v1/dynamic-sessions/:id/positions', ({ params }) => DYN[Number(params.id)]?.positions?.()),
  http.get('/api/proxy/api/v1/dynamic-sessions/:id/orders', async ({ params, request }) => {
    const id = Number(params.id);
    const sc = DYN[id];
    if (!sc) return undefined;
    const r = sc.orders?.() ?? [];
    if (r instanceof Response) return r;
    const spec = Array.isArray(r) ? { rows: r } : r;
    // 세션 모드에서 범위를 정한다(backend DynamicTradingService.sessionKind 와 같은 규칙).
    // (세션 응답 함수는 호출 횟수로 상태가 바뀌는 시나리오가 있어 부르지 않는다 — PAPER 시나리오 번호를 고정 목록으로 둔다.)
    const mode = DYN_PAPER_IDS.has(id) ? 'PAPER' : 'REAL';
    const kind = mode === 'PAPER' ? 'DYN_PAPER' : 'DYNAMIC';
    const p = applyPage(spec.rows.map(o => ({ sessionKind: kind, sessionId: id, ...o })), new URL(request.url));
    if (!p) return fail('INVALID_REQUEST');
    if (spec.delayMs) await delay(spec.delayMs(p.page));
    return ok({ sessionKind: kind, sessionId: id, tradingMode: mode, asOf: iso(0.1), sort: p.sort,
      page: { number: p.page, size: p.size, totalElements: p.totalElements, totalPages: p.totalPages }, content: p.content, ...spec.envelope });
  }),
  http.get('/api/proxy/api/v1/trading/trial-cost-cap', ({ request }) => capFor(request.referrer)),
  http.get('/api/proxy/api/v1/trading/supervision-lease', ({ request }) => leaseFor(request.referrer)),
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
