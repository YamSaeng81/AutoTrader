/**
 * 세션 목록(LIVE·DYNAMIC) 화면 확인용 **합성** 시나리오 — FE03 목록 정리.
 *
 * 시나리오는 브라우저 localStorage `e2e:session-list` 값으로 고른다(MSW 브라우저 핸들러는 페이지 안에서 실행된다).
 * 값이 없으면 undefined 를 돌려 기존 핸들러로 넘긴다 — 평소 mock 화면은 바뀌지 않는다.
 *   normal  — 운영/대기/정지/비상정지 섞인 정상 목록(행 id 는 상세 시나리오 9201~/9301~ 와 같아 상세로 이동 가능)
 *   empty   — 정상 응답의 0개
 *   missing — 모드 누락·상태 불명·숫자 누락/NaN·감시목록 형식 오류
 *   error   — HTTP 200 + success=false(원문에 SQL·가짜 토큰), 상태 요약 500
 *   stale   — 첫 응답 성공 뒤 503
 *   lifecycle — 운용 중/시작 전/종료 이력(정지·비상정지·삭제됨)/상태 불명이 섞인 목록(종료 세션 분리 확인)
 * 값은 전부 시험 대역이다(운영·실측 아님). 쓰기 요청은 다루지 않는다.
 */
import { http, HttpResponse } from 'msw';
import { ok, fail, iso, liveBase, dynBase } from './sessionDetailScenarios';

type Scenario = 'normal' | 'empty' | 'missing' | 'error' | 'stale' | 'lifecycle';
const scenario = (): Scenario | null => {
  try {
    const v = typeof window !== 'undefined' ? window.localStorage.getItem('e2e:session-list') : null;
    return v === 'normal' || v === 'empty' || v === 'missing' || v === 'error' || v === 'stale' || v === 'lifecycle' ? v : null;
  } catch { return null; }
};

let liveCalls = 0;
let dynCalls = 0;
let statusCalls = 0;

const LIVE_ROWS = () => [
  liveBase(9202, { availableKrw: 5986, totalAssetKrw: 20000.004 }),
  liveBase(9203, { coinPair: 'KRW-ETH', strategyType: 'RSI_MACD', availableKrw: 6000 }),
  liveBase(9201, { status: 'CREATED', startedAt: null }),
  liveBase(9204, { status: 'STOPPED', stoppedAt: iso(30), availableKrw: 19950.5, totalAssetKrw: 19950.5 }),
  liveBase(9214, { status: 'EMERGENCY_STOPPED', stoppedAt: iso(300), strategyType: 'VWAP', coinPair: 'KRW-XRP', availableKrw: 9800, totalAssetKrw: 9800, initialCapital: 10000 }),
];
const LIVE_MISSING = () => [
  liveBase(9205, { sessionType: undefined, status: 'STOPPED', stoppedAt: iso(10), totalAssetKrw: null, availableKrw: 'NaN' }),
  liveBase(9215, { status: 'HALTED', coinPair: null, strategyType: null }),
  liveBase(9202, {}),
];
const DYN_ROWS = () => [
  dynBase(9301),
  dynBase(9302, { scanState: 'POSITION_MONITORING', currentCoinPair: 'KRW-SOL', currentPositionId: 72, availableKrw: 6133, totalAssetKrw: 20164.3 }),
  dynBase(9308, { tradingMode: 'PAPER', status: 'CREATED', scanState: null, startedAt: null, watchlistJson: null, watchlistRefreshedAt: null }),
  dynBase(9304, { status: 'STOPPED', scanState: null, stoppedAt: iso(60), strategyType: 'COMPOSITE_REGIME_ROUTER', totalAssetKrw: 19911.88, availableKrw: 19911.88 }),
];
const DYN_MISSING = () => [
  dynBase(9305, { tradingMode: undefined, status: 'PAUSED', scanState: 'FOO', watchlistJson: '{bad', totalAssetKrw: null }),
  dynBase(9316, { tradingMode: 'REAL', status: 'RUNNING', scanState: null, availableKrw: undefined }),
  dynBase(9301),
];
// 종료 이력 분리: LIVE 는 서버가 DELETED 를 목록에 포함한다(soft-delete). DYNAMIC 은 서버가 DELETED 를 빼고 준다.
const LIVE_LIFECYCLE = () => [
  liveBase(9202),
  liveBase(9201, { status: 'CREATED', startedAt: null }),
  liveBase(9204, { status: 'STOPPED', stoppedAt: iso(30) }),
  liveBase(9214, { status: 'EMERGENCY_STOPPED', stoppedAt: iso(300), coinPair: 'KRW-XRP' }),
  liveBase(9206, { status: 'DELETED', stoppedAt: iso(900), strategyType: 'VWAP' }),
  liveBase(9215, { status: 'HALTED' }),
];
const DYN_LIFECYCLE = () => [
  dynBase(9301),
  dynBase(9308, { tradingMode: 'PAPER', status: 'CREATED', scanState: null, startedAt: null }),
  dynBase(9304, { status: 'STOPPED', scanState: null, stoppedAt: iso(60) }),
  dynBase(9309, { status: 'EMERGENCY_STOPPED', scanState: null, stoppedAt: iso(120) }),
];
const STATUS = { status: 'RUNNING', openPositions: 1, activeOrders: 0, totalPnl: -61.196, startedAt: null, exchangeHealth: 'UP', runningSessions: 2, totalSessions: 5 };

export const sessionListHandlers = [
  http.get('/api/proxy/api/v1/trading/sessions', () => {
    switch (scenario()) {
      case 'normal': return ok(LIVE_ROWS());
      case 'lifecycle': return ok(LIVE_LIFECYCLE());
      case 'empty': return ok([]);
      case 'missing': return ok(LIVE_MISSING());
      case 'error': return fail('INTERNAL_ERROR');
      case 'stale': return liveCalls++ === 0 ? ok(LIVE_ROWS()) : fail('UNAVAILABLE', 503);
      default: return undefined;
    }
  }),
  http.get('/api/proxy/api/v1/trading/status', () => {
    switch (scenario()) {
      case 'normal': case 'lifecycle': return ok(STATUS);
      case 'empty': return ok({ ...STATUS, status: 'STOPPED', openPositions: 0, totalPnl: 0, runningSessions: 0, totalSessions: 0 });
      case 'missing': return ok({ ...STATUS, totalPnl: null, openPositions: undefined });
      case 'error': return fail('INTERNAL_ERROR', 500);
      case 'stale': return statusCalls++ === 0 ? ok(STATUS) : fail('UNAVAILABLE', 503);
      default: return undefined;
    }
  }),
  http.get('/api/proxy/api/v1/dynamic-sessions', () => {
    switch (scenario()) {
      case 'normal': return ok(DYN_ROWS());
      case 'lifecycle': return ok(DYN_LIFECYCLE());
      case 'empty': return ok([]);
      case 'missing': return ok(DYN_MISSING());
      case 'error': return fail('INTERNAL_ERROR');
      case 'stale': return dynCalls++ === 0 ? ok(DYN_ROWS()) : fail('UNAVAILABLE', 503);
      default: return undefined;
    }
  }),
  // 거래소 상태는 시나리오와 무관한 고정 응답(전역 값 표시 확인용). 시나리오가 없으면 기존 핸들러.
  http.get('/api/proxy/api/v1/trading/health/exchange', () => (scenario()
    ? HttpResponse.json({ success: true, data: { status: 'UP', latencyMs: 45, webSocketConnected: false, lastCheckedAt: iso(0.2), recentLatencies: [45] }, error: null })
    : undefined)),
];
