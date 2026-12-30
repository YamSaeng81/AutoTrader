export interface EntryPauseStatus {
    paused: boolean;
    reason: string | null;
    source: 'MANUAL' | 'CALENDAR_MONTH_LOSS' | null;
    updatedBy: string | null;
    updatedAt: string | null;
}

export interface EntryResumeRequest {
    reason?: string;
    updatedBy?: string;
}

export interface EntryPauseRequest extends EntryResumeRequest {
    reason: string;
}

export interface ApiResponse<T> {
  success: boolean;
  data: T | null;
  error: { code: string; message: string } | null;
}

export type EquitySnapshotSessionKind = 'LIVE' | 'DYNAMIC' | 'PAPER' | 'DYN_PAPER';
export type EquitySnapshotGranularity = 'M1' | 'H1';

export interface SessionEquitySnapshot {
  bucketAt: string;
  takenAt: string;
  availableKrw: number;
  openBuyCommitKrw: number;
  holdingsCostKrw: number;
  holdingsMarkKrw: number | null;
  equityKrw: number | null;
  openPositions: number;
  closingPositions: number;
  priceSource: string;
  judged: boolean;
  sourceUpdatedAt: string | null;
}

export interface SessionEquitySnapshotSeries {
  sessionKind: EquitySnapshotSessionKind;
  sessionId: number;
  granularity: EquitySnapshotGranularity;
  count: number;
  items: SessionEquitySnapshot[];
}

export interface TelegramNotificationLog {
  id: number;
  type: string;
  sessionLabel: string;
  messageText: string;
  success: boolean;
  sentAt: string;
}

export interface TelegramLogsResponse {
  items: TelegramNotificationLog[];
  totalCount: number;
  totalPages: number;
  page: number;
  size: number;
}

export interface UpbitCandleSummary {
  coinPair: string;
  timeframe: string;
  from: string | null;
  to: string | null;
  count: number;
}

export interface WsTickerInfo {
  tradePrice: number;
  change: string;
  signedChangeRate: number;
  receivedAt: string | null;
  receivedSecondsAgo: number;
}

export interface WsStatusResponse {
  available: boolean;
  message?: string;
  connected: boolean;
  subscribedCoins: string[];
  reconnectCount: number;
  lastPongMs: number;
  lastPongSecondsAgo: number;
  lastTickers: Record<string, WsTickerInfo>;
}

export interface UpbitStatusResponse {
  apiKeyConfigured: boolean;
  accountQueryOk: boolean;
  totalAssetKrw?: number;
  accountError?: string;
  candleQueryOk: boolean;
  candleSummary?: UpbitCandleSummary[];
  candleError?: string;
}

export type StrategyType =
    | 'DAILY_SMA20'
    | 'H4_TREND_EXPANSION'
    | 'SELECTOR_TREND_OR_CASH'
    | 'COMPOSITE_MOMENTUM_ICHIMOKU_V2'
    | 'COMPOSITE_BREAKOUT'
    | 'COMPOSITE_REGIME_ROUTER'
    | 'COMPOSITE_MTF_BTC'
    | 'COMPOSITE_MTF_MOMENTUM'
    | 'COMPOSITE_MTF_CONFIRMED'
    | 'COMPOSITE_MEANREV_BB'
    | 'COMPOSITE_PULLBACK_MTF'
    | 'HEIKIN_ASHI_STOCH'
    | 'VWAP' | 'EMA_CROSS' | 'BOLLINGER' | 'GRID'
    | 'RSI' | 'MACD' | 'SUPERTREND' | 'ATR_BREAKOUT' | 'ORDERBOOK_IMBALANCE' | 'VOLUME_DELTA'
    | 'COMPOSITE_MOMENTUM' | 'COMPOSITE_MOMENTUM_ICHIMOKU' | 'COMPOSITE_MTF_MOMENTUM_CLOSED'
    | 'COMPOSITE_MTF_BTC_STRICT' | 'TEST_TIMED' | 'H4_SQUEEZE_BREAKOUT'; // 퇴역·보존 키: 과거 DB 세션·이력 표시 호환용(신규 선택지 아님)
export type Timeframe = 'M1' | 'M5' | 'M15' | 'M30' | 'H1' | 'H4' | 'D1';
export type OrderSide = 'BUY' | 'SELL';
export type MarketRegime = 'TREND' | 'RANGE' | 'VOLATILE';
export type BacktestStatus = 'RUNNING' | 'COMPLETED' | 'FAILED';

export interface PerformanceMetrics {
  totalReturn: number;      // 퍼센트 (23.5 = 23.5%)
  winRate: number;          // 퍼센트
  maxDrawdown: number;      // 퍼센트, 음수 (-12.4 = -12.4%)
  sharpeRatio: number;
  sortinoRatio: number;
  calmarRatio: number;
  winLossRatio: number;
  recoveryFactor: number;
  totalTrades: number;
  maxConsecutiveLoss: number;
  monthlyReturns: Record<string, number>;  // "YYYY-MM" -> 퍼센트
}

export interface BacktestResult {
  configJson?: Record<string, unknown> | string | null;
  config?: Record<string, unknown> | null;
  id: string;
  strategyType: StrategyType;
  coinPair: string;
  timeframe: Timeframe;
  startDate: string;
  endDate: string;
  initialCapital: number;  // 원화 단위
  status: BacktestStatus;
  metrics: PerformanceMetrics;
  createdAt: string;
}

export interface TradeRecord {
  side: OrderSide;
  price: number;        // 원화
  quantity: number;     // 코인 수량
  fee: number;          // 원화
  slippage: number;     // 원화
  pnl: number;          // 원화
  cumulativePnl: number;
  signalReason: string;
  marketRegime: MarketRegime;
  executedAt: string;
}

export interface ProfitTrailingRequest {
  activationPct: number;
  distancePct: number;
  breakevenBufferPct: number;
}

export interface EntryFilterRequest {
  blockBtcBearMacro?: boolean;
  minCoinRet24hPct?: number;
  minVolumeRatio20?: number;
}

export interface VolTargetRequest {
  targetDailyVolPct: number;
  minScale?: number;
}

export interface BacktestRequest {
  strategyType: StrategyType;
  coinPair: string;
  timeframe: Timeframe;
  startDate: string;
  endDate: string;
  initialCapital?: number;
  slippageRate?: number;
  feeRate?: number;
  maxHoldHours?: number;
  stopLossPct?: number;
  profitTrailing?: ProfitTrailingRequest;
  entryFilter?: EntryFilterRequest;
  volTarget?: VolTargetRequest;
  strategyParams?: Record<string, number>;
  fillSimulation?: { enabled: boolean; impactFactor: number; fillRatio: number };
}

export interface PageResponse<T> {
  content: T[];
  totalElements: number;
  totalPages: number;
  number: number;  // 0-based
}

// Phase 3 / Phase 1 전략 카탈로그 타입
// LIMITED_TEST(예: DAILY_SMA20)는 기존 세션 재시작 차단 보호를 유지하되 tradable=true로 신규 생성 UI에서 H1 전용으로 선택 가능하다.
export type StrategyStatus = 'AVAILABLE' | 'LIMITED_TEST' | 'TEST_TOOL' | 'SKELETON';
export type StrategyVisibility = 'TRADABLE' | 'COMPONENT_ONLY' | 'LEGACY_HIDDEN';
export type LiveReadiness = 'ENABLED' | 'EXPERIMENTAL' | 'BLOCKED' | 'DEPRECATED';

export interface StrategyInfo {
  name: string;
  minimumCandleCount: number;
  status: StrategyStatus;
  implemented?: boolean;
  description: string;
  isActive: boolean;
  isComposite: boolean;
  visibility?: StrategyVisibility;
  tradable?: boolean;
  allowedTimeframes?: string[];
  liveReadiness?: LiveReadiness;
  liveReadinessReason?: string;
  recommendedCoins?: string[];
}

export interface WalkForwardGateStrategyStatus {
  name: string;
  passed: boolean;
  reason: string;
  lastValidatedAt: string | null;
}

export interface WalkForwardGateStatusResponse {
  gateEnabled: boolean;
  strategies: WalkForwardGateStrategyStatus[];
}

// Phase 3.5 추가 타입
// Walk Forward 타입
export interface WalkForwardRequest {
  strategyType: string;
  coinPair: string;
  timeframe: Timeframe;
  startDate: string;
  endDate: string;
  inSampleRatio?: number;
  windowCount?: number;
  initialCapital?: number;
  slippagePct?: number;
  feePct?: number;
  maxHoldHours?: number;
  stopLossPct?: number;
  profitTrailing?: ProfitTrailingRequest;
  entryFilter?: EntryFilterRequest;
  volTarget?: VolTargetRequest;
  config?: Record<string, number>;
}

export interface WalkForwardBatchRequest extends Omit<WalkForwardRequest, 'coinPair' | 'strategyType' | 'config'> {
  coinPairs: string[];
  strategyTypes: string[];
}

export interface WalkForwardWindowMetrics {
  totalReturn: number;
  winRate: number;
  maxDrawdown: number;
  sharpeRatio: number;
  totalTrades: number;
  start: string;
  end: string;
}

export interface WalkForwardWindow {
  windowIndex: number;
  inSample: WalkForwardWindowMetrics;
  outSample: WalkForwardWindowMetrics;
}

export interface WalkForwardAggregatedMetrics {
  totalReturn: number;
  winRate: number;
  maxDrawdown: number;
  sharpeRatio: number;
  profitFactor: number;
  expectancyPct: number;
  totalTrades: number;
}

export interface WalkForwardResult extends Pick<BacktestResult, 'configJson' | 'config'> {
  id?: number;
  windows: WalkForwardWindow[];
  overfittingScore: number;
  /**
   * 백엔드 `WalkForwardTestRunner` 의 판정값. **5종 전부 적어야 한다** —
   * 2026-09-18 에 이 타입이 3종만 선언하고 있어서 `INSUFFICIENT_DATA`(09-09 신설) 행 하나가
   * WF 이력 화면 전체를 흰 화면으로 만들었다. 타입이 좁으면 컴파일러가 누락을 잡아 주지 못한다.
   * 판정값을 추가하면 여기와 화면의 VERDICT_CONFIG 를 함께 갱신할 것.
   */
  verdict: 'ACCEPTABLE' | 'CAUTION' | 'OVERFITTING' | 'INSUFFICIENT_DATA' | 'HOLD_OUT_FAILED';
  aggregatedOutSample?: WalkForwardAggregatedMetrics | null;
  dropRateSamples?: number;
  oosProfitable?: boolean;
  promotionEligible?: boolean;
  eligibilityReason?: string;
  strategyType?: string;
  coinPair?: string;
  timeframe?: string;
  inSampleRatio?: number;
  windowCount?: number;
  createdAt?: string;
}

interface PaperSessionRiskSettings {
  maxHoldHours?: number | null;
  stopLossPct?: number | null;
  investRatio?: number | null;
}

export interface PaperTradingBalance extends PaperSessionRiskSettings {
  id: number;
  timeframe: string;
  strategyParams?: Record<string, unknown> | null;
  // v1.150 §3-4: 청산 대기(평가 불가)면 서버가 null 을 준다 — 0 으로 표시하지 않는다.
  totalAssetKrw: number | null;
  availableKrw: number;
  positionValueKrw: number | null;
  unrealizedPnl: number | null;
  totalReturnPct: number | null;
  pendingCloseCount?: number;
  valuationStatus?: string;
  lastRecordedTotalKrw?: number | null;
  lastRecordedNote?: string;
  realizedPnl: number;
  totalFee: number;
  initialCapital: number;
  status: 'RUNNING' | 'STOPPED';
  strategyName: string;
  coinPair: string;
  startedAt: string | null;
}

export interface PaperPosition {
  id: number;
  coinPair: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  avgEntryPrice: number;
  // v1.150 §3-4: 청산 대기(CLOSING)는 평가 불가 — null.
  unrealizedPnl: number | null;
  unrealizedPnlPct: number | null;
  openedAt: string;
  status?: 'OPEN' | 'CLOSING' | 'CLOSED';
  valuationStatus?: string;
  pendingExitReason?: string | null;
  exitDecidedAt?: string | null;
  lastRecordedUnrealizedPnl?: number | null;
  lastRecordedUnrealizedPnlNote?: string;
}

export interface PaperOrder {
  id: number;
  coinPair: string;
  side: 'BUY' | 'SELL';
  price: number;
  quantity: number;
  state: 'PENDING' | 'FILLED' | 'CANCELLED';
  signalReason: string;
  createdAt: string;
  filledAt: string | null;
  // 2026-09-15: 아래 넷은 백엔드가 실제로 내려주는데 선언이 빠져 있었다.
  // 화면이 `as any` 로 우회해 쓰고 있었으므로 누락이 드러나지 않았다.
  fee?: number | null;
  /** 매도 행에만 있다 — 대응 매수 체결가 */
  buyPrice?: number | null;
  realizedPnl?: number | null;
  realizedPnlPct?: number | null;
}

export interface PaperTradingStartRequest {
  strategyType: string;
  coinPair: string;
  timeframe: string;
  initialCapital: number;
  maxHoldHours?: number;
  strategyParams?: Record<string, unknown>;
  enableTelegram?: boolean;
}

export interface MultiStrategyPaperRequest {
  strategyTypes: string[];
  coinPair: string;
  timeframe: string;
  initialCapital: number;
  strategyParams?: Record<string, unknown>;
  enableTelegram?: boolean;
}

export interface MultiStrategyBacktestRequest {
  strategyTypes: string[];
  coinPair: string;
  timeframe: string;
  startDate: string;
  endDate: string;
  initialCapital?: number;
  slippagePct?: number;
  feePct?: number;
}

export interface BatchBacktestRequest {
  coinPairs: string[];
  strategyTypes: string[];
  timeframe: string;
  startDate: string;
  endDate: string;
  initialCapital: number;
  maxHoldHours?: number;
  stopLossPct?: number;
  profitTrailing?: ProfitTrailingRequest;
  entryFilter?: EntryFilterRequest;
  volTarget?: VolTargetRequest;
}

export interface PaperSession extends PaperSessionRiskSettings {
  id: number;
  strategyName: string;
  strategyParams?: Record<string, unknown> | null;
  coinPair: string;
  timeframe: string;
  status: 'RUNNING' | 'STOPPED';
  // v1.150 §3-4: 청산 대기면 null(평가 불가).
  totalAssetKrw: number | null;
  availableKrw: number;
  initialCapital: number;
  totalReturnPct: number | null;
  pendingCloseCount?: number;
  valuationStatus?: string;
  lastRecordedTotalKrw?: number | null;
  lastRecordedNote?: string;
  realizedPnl: number;
  totalFee: number;
  startedAt: string | null;
  stoppedAt: string | null;
}

// ─── Phase 4: 실전 매매 타입 ────────────────────────────────────────────────

export type TradingStatusType = 'RUNNING' | 'STOPPED' | 'EMERGENCY_STOPPED';
export type ExchangeHealthStatus = 'UP' | 'DEGRADED' | 'DOWN';
export type PositionSide = 'LONG' | 'SHORT';
export type PositionStatus = 'OPEN' | 'CLOSED';
export type LiveOrderSide = 'BUY' | 'SELL';
export type LiveOrderType = 'MARKET' | 'LIMIT';
export type LiveOrderState = 'PENDING' | 'SUBMITTED' | 'PARTIAL_FILLED' | 'FILLED' | 'CANCELLED' | 'FAILED';

export interface TradingStatus {
  status: TradingStatusType;
  openPositions: number;
  activeOrders: number;
  totalPnl: number;
  startedAt: string | null;
  exchangeHealth: ExchangeHealthStatus;
  runningSessions: number;
  totalSessions: number;
}

export type LiveSessionStatus = 'CREATED' | 'RUNNING' | 'STOPPED' | 'EMERGENCY_STOPPED' | 'DELETED';

/** 세션 선택 UI용 통합 인덱스 항목 (삭제/모의 세션 포함) */
export interface SessionIndexEntry {
  sessionId: number;
  strategyType: string | null;
  coinPair: string | null;
  status: string;       // RUNNING | STOPPED | EMERGENCY_STOPPED | CREATED | DELETED | PAPER
  sessionType: string;  // LIVE | PAPER
}

export interface LiveTradingSession {
  id: number;
  /** 자금 모드 REAL | PAPER — 서버 엔티티 sessionType. 없으면 미확인(삭제 보호는 REAL 처럼 막는다). */
  sessionType?: string | null;
  strategyType: string;
  coinPair: string;
  timeframe: string;
  initialCapital: number;
  availableKrw: number;
  totalAssetKrw: number;
  status: LiveSessionStatus;
  stopLossPct: number | null;
  investRatio: number;
  strategyParams: Record<string, unknown> | null;
  createdAt: string;
  startedAt: string | null;
  stoppedAt: string | null;
  updatedAt: string;
  circuitBreakerReason: string | null;
  circuitBreakerTriggeredAt: string | null;
}

export interface MultiStrategyLiveTradingRequest {
  strategyTypes: string[];
  coinPair: string;
  timeframe: string;
  initialCapital: number;
  stopLossPct?: number;
  investRatio?: number;
  maxHoldHours?: number;
  allowExperimentalLive?: boolean;
  strategyParams?: Record<string, unknown>;
}

export interface LiveTradingStartRequest {
  strategyType: string;
  coinPair: string;
  timeframe: string;
  initialCapital: number;
  stopLossPct?: number;
  investRatio?: number;
  maxHoldHours?: number;
  allowExperimentalLive?: boolean;
  strategyParams?: Record<string, unknown>;
}

export interface Position {
  id: number;
  coinPair: string;
  side: PositionSide;
  entryPrice: number;
  avgPrice: number;
  size: number;
  unrealizedPnl: number;
  realizedPnl: number;
  status: PositionStatus;
  openedAt: string;
  closedAt: string | null;
}

export interface LiveOrder {
  id: number;
  positionId: number | null;
  sessionId: number | null;
  coinPair: string;
  side: LiveOrderSide;
  orderType: LiveOrderType;
  price: number;
  quantity: number;
  state: LiveOrderState;
  exchangeOrderId: string | null;
  filledQuantity: number;
  signalReason: string;
  failedReason: string | null;
  responseJson: string | null;
  createdAt: string;
  submittedAt: string | null;
  filledAt: string | null;
  cancelledAt: string | null;
}

export interface ExchangeHealth {
  status: ExchangeHealthStatus;
  latencyMs: number;
  webSocketConnected: boolean;
  lastCheckedAt: string;
  recentLatencies: number[];
}

export interface RiskConfig {
  id: number;
  maxDailyLossPct: number;
  maxWeeklyLossPct: number;
  maxMonthlyLossPct: number;
  maxPositions: number;
  cooldownMinutes: number;
  portfolioLimitKrw: number;
  mddThresholdPct: number;
  consecutiveLossLimit: number;
  circuitBreakerEnabled: boolean;
  // 포지션 수준 리스크 (ExitRuleConfig)
  stopLossPct: number;
  takeProfitMultiplier: number;
  trailingEnabled: boolean;
  trailingTpMarginPct: number;
  trailingSlMarginPct: number;
  investRatioPct: number;
}

// ─── Upbit 계좌 현황 타입 ─────────────────────────────────────────────────

export interface UpbitHolding {
  currency: string;
  market: string;
  balance: number;
  locked: number;
  totalQuantity: number;
  avgBuyPrice: number;
  currentPrice: number;
  evalValue: number;
  buyCost: number;
  unrealizedPnl: number;
  unrealizedPnlPct: number;
}

// ─── 성과 통계 타입 ──────────────────────────────────────────────────────────

export interface SessionPerformance {
  sessionId: number;
  strategyType: string;
  coinPair: string;
  timeframe: string;
  status: string;
  initialCapital: number;
  currentAsset: number;
  realizedPnl: number | null;
  unrealizedPnl: number | null;
  totalPnl: number | null;
  returnRatePct: number | null;
  totalFee: number;
  totalTrades: number;
  winCount: number;
  winRatePct: number;
  startedAt: string | null;
  stoppedAt: string | null;
  // 리스크 조정 지표
  mddPct: number | null;
  sharpeRatio: number | null;
  sortinoRatio: number | null;
  winLossRatio: number | null;
  avgProfitPct: number | null;
  avgLossPct: number | null;
  maxConsecutiveLoss: number | null;
  monthlyReturns: Record<string, number> | null;
  // 세션 내 레짐별 성과
  regimeBreakdown: Record<string, RegimeStat> | null;
  // 세션 내 청산 경로별 성과
  exitReasonBreakdown: Record<string, RegimeStat> | null;
}

export interface RegimeStat {
  trades: number;
  wins: number;
  winRatePct: number;
  totalPnl: number;
}

export interface PerformanceSummary {
  totalRealizedPnl: number | null;
  totalUnrealizedPnl: number | null;
  totalPnl: number | null;
  totalInitialCapital: number;
  returnRatePct: number | null;
  totalFee: number;
  totalTrades: number;
  winCount: number;
  lossCount: number;
  winRatePct: number;
  // 리스크 조정 지표
  mddPct: number | null;
  sharpeRatio: number | null;
  sortinoRatio: number | null;
  calmarRatio: number | null;
  winLossRatio: number | null;
  recoveryFactor: number | null;
  avgProfitPct: number | null;
  avgLossPct: number | null;
  maxConsecutiveLoss: number | null;
  monthlyReturns: Record<string, number> | null;
  // 레짐별 성과
  regimeBreakdown: Record<string, RegimeStat> | null;
  // 청산 경로별 성과 — STOP_LOSS/TAKE_PROFIT/STRATEGY_SELL/FORCED_STOP/PHANTOM
  exitReasonBreakdown: Record<string, RegimeStat> | null;
  sessions: SessionPerformance[];
}

// ─── 서버 리소스 메트릭 ──────────────────────────────────────────────────────

export interface SystemMetrics {
  cpuUsagePct: number;   // -1 이면 측정 불가
  memUsedMb: number;
  memTotalMb: number;
  memUsagePct: number;
  heapUsedMb: number;
  heapMaxMb: number;
  heapUsagePct: number;
  diskUsedGb: number;
  diskTotalGb: number;
  diskUsagePct: number;
}

export interface RegimeChangeLog {
  id: number;
  coinPair: string;
  timeframe: string;
  fromRegime: string | null;
  toRegime: string;
  strategyChangesJson: string | null;
  detectedAt: string;
}

export interface SignalStatsBucket {
  evaluated4h: number;
  winRate4h: number | null;
  avgReturn4h: number | null;
  evaluated24h: number;
  winRate24h: number | null;
  avgReturn24h: number | null;
}

export interface SignalStatsOverall extends SignalStatsBucket {
  totalSignals: number;
}

export interface SignalStatsByStrategy extends SignalStatsBucket {
  strategyName: string;
  coinPair: string;
  totalSignals: number;
}

export interface SignalStatsByRegime extends SignalStatsBucket {
  regime: string;
  totalSignals: number;
}

export interface BlockedSignalBucket extends SignalStatsBucket {
  totalSignals: number;
}

export type FilterVerdict = 'FILTER_HURTING' | 'FILTER_HELPING' | 'NEUTRAL' | 'INSUFFICIENT';

export interface BlockedReasonStat extends SignalStatsBucket {
  reason: string;
  totalBlocked: number;
  verdict: FilterVerdict;
}

export interface BlockedVsExecutedStats {
  executed: BlockedSignalBucket;
  blocked: BlockedSignalBucket;
  byBlockReason: BlockedReasonStat[];
}

export interface SignalStatsByHour extends SignalStatsBucket {
  hour: number;        // 0-23 (KST)
  totalSignals: number;
}

export interface SignalStatsResponse {
  overall: SignalStatsOverall;
  byStrategy: SignalStatsByStrategy[];
  byRegime: SignalStatsByRegime[];
  blockedVsExecuted: BlockedVsExecutedStats;
  byHour: SignalStatsByHour[];
}

export interface NightlySchedulerConfig {
  enabled: boolean;
  runHour: number;
  runMinute: number;
  timeframe: string;
  startDate: string;
  endDate: string;
  coinPairs: string[];
  strategyTypes: string[];
  includeBacktest: boolean;
  includeWalkForward: boolean;
  inSampleRatio: number;
  windowCount: number;
  initialCapital: number;
  slippagePct: number;
  feePct: number;
  // 읽기 전용
  lastTriggeredAt?: string;
  lastBatchJobId?: number;
  lastWfJobId?: number;
  nextRunAt?: string;
}

export interface BacktestJob {
  id: number;
  jobType: string;            // SINGLE | BULK | MULTI_STRATEGY | WALK_FORWARD_BATCH
  status: string;             // PENDING | RUNNING | COMPLETED | FAILED
  coinPair?: string;
  strategyName?: string;
  timeframe?: string;
  totalChunks?: number;
  completedChunks?: number;
  progressPct?: number;
  backtestRunId?: number;
  errorMessage?: string;
  createdAt: string;
  updatedAt: string;
}

export interface AccountSummary {
  apiKeyConfigured: boolean;
  message?: string;
  error?: string;
  totalAssetKrw?: number;
  availableKrw?: number;
  lockedKrw?: number;
  totalKrwBalance?: number;
  totalCoinValueKrw?: number;
  totalBuyCostKrw?: number;
  totalUnrealizedPnl?: number;
  totalUnrealizedPnlPct?: number;
  holdings?: UpbitHolding[];
  fetchedAt?: string;
}

// ─────────────────────────────────────────────────────────────────────────────
// 전략 로그 · 세션 차트 (2026-09-15)
//
// 이전에는 이 응답들을 `as any` 로 받아 쓰고 있었다. 백엔드가 실제로 내려주는 필드
// 중 **화면이 읽는 것만** 선언한다 — 없는 필드를 상상해 넣지 않는다.
// 새 필드를 쓰게 되면 그때 여기에 추가할 것.
// ─────────────────────────────────────────────────────────────────────────────

/** `strategy_log` 한 행. 화면은 판단 근거 표시에만 쓴다. */
export interface StrategyLogEntry {
  id: number;
  strategyName: string | null;
  coinPair: string | null;
  signal: string | null;
  reason: string | null;
  marketRegime: string | null;
  timeframe: string | null;
  sessionType: string | null;
  sessionId: number | null;
  createdAt: string | null;
  /** 실제로 주문이 나갔는지. false 면 `blockedReason` 에 차단 사유가 있다. */
  wasExecuted?: boolean | null;
  blockedReason?: string | null;
  /** 사후수익 백필 결과 (2026-09-07 이후) */
  return4hPct?: number | null;
  return24hPct?: number | null;
  /** 신호 발생 시점의 가격 */
  signalPrice?: number | null;
}

/** 세션 차트용 캔들. 종가만 그리므로 최소 필드다. */
export interface SessionChartCandle {
  time: number;
  close: number | string;
}

/**
 * 세션 차트에 겹쳐 그리는 체결.
 *
 * `fmtOrderQuantity`(lib/utils)가 시장가 매수의 KRW/수량 구분을 위해 `orderType`·
 * `filledQuantity`를 읽으므로 함께 선언한다.
 */
export interface SessionChartOrder {
  side: OrderSide;
  orderType?: string | null;
  price?: number | null;
  quantity?: number | null;
  filledQuantity?: number | null;
  fee?: number | null;
  realizedPnl?: number | null;
  signalReason?: string | null;
  filledAt?: string | number | null;
}

/** `GET .../chart` 응답 */
export interface SessionChartResponse {
  candles?: SessionChartCandle[];
  orders?: SessionChartOrder[];
}

/** 차트에 주입하는 한 점 — 캔들에 해당 시각 체결을 붙인 형태. */
export interface SessionChartPoint {
  time: number;
  close: number;
  buyOrder: SessionChartOrder | null;
  sellOrder: SessionChartOrder | null;
}

/**
 * Recharts Tooltip 커스텀 컴포넌트 props.
 *
 * recharts 가 내보내는 `TooltipProps` 는 제네릭 제약이 버전마다 달라 화면 코드에서
 * 그대로 쓰기 번거롭다. 여기서는 **우리가 실제로 읽는 세 가지**만 선언한다.
 */
export interface ChartTooltipProps<T = SessionChartPoint> {
  active?: boolean;
  payload?: Array<{ payload?: T }>;
  label?: string | number;
}

/** Recharts 커스텀 dot 렌더러가 받는 props 중 우리가 쓰는 부분. */
export interface ChartDotProps<T = SessionChartPoint> {
  cx?: number;
  cy?: number;
  payload?: T;
  index?: number;
}

// ─── LLM 호출 로그 (2026-09-15) ──────────────────────────────────────────────

/** `llm_call_log` 목록 행. */
export interface LlmCallLogItem {
  id: number;
  taskName: string | null;
  providerName: string | null;
  modelUsed: string | null;
  promptTokens: number | null;
  completionTokens: number | null;
  totalTokens: number | null;
  durationMs: number | null;
  success: boolean | null;
  errorMessage: string | null;
  responsePreview: string | null;
  calledAt: string | null;
}

/** 상세 조회 — 목록 행에 프롬프트·응답 전문이 더해진다. */
export interface LlmCallLogDetail extends LlmCallLogItem {
  systemPrompt: string | null;
  userPrompt: string | null;
  responseContent: string | null;
}

/**
 * 토큰 사용량 집계 한 줄.
 *
 * 집계 축에 따라 `task` 또는 `provider` 중 하나가 채워진다 — 화면은 `keyLabel` 로
 * 어느 쪽을 읽을지 고른다. (목록 행의 `taskName`/`providerName` 과 키 이름이 다르다.)
 */
export interface LlmTokenBreakdownRow {
  task?: string | null;
  provider?: string | null;
  promptTokens?: number | null;
  completionTokens?: number | null;
}

/** LLM 사용량 통계 응답. */
export interface LlmUsageStats {
  todayCallCount?: number;
  todayTotalTokens?: number;
  weekCallCount?: number;
  weekTotalTokens?: number;
  totalCallCount?: number;
  byTask?: LlmTokenBreakdownRow[];
  byProvider?: LlmTokenBreakdownRow[];
}

/** LLM 로그 목록 응답 (Spring Page 가 아니라 items/totalPages 형태다). */
export interface LlmCallLogPage {
  items?: LlmCallLogItem[];
  totalPages?: number;
}

// ── 읽기 API 1단계(backend 12af16c0) — 세션 주문 허용 필드·DYNAMIC 주문 페이지·시험 누적 한도 ─────────────
// 🔴 숫자(BigDecimal)는 직렬화 설정에 따라 숫자 또는 문자열로 올 수 있어 화면은 num()/Val 로만 해석한다. NULL 은 '모름' 이다.

type Dec = number | string | null;

/** 세션 주문 1행 — OrderView. responseJson·clientOrderId·intentOwner·failedReason 원문·거래소 주문번호 전체값은 오지 않는다. */
export interface SessionOrderView {
  id: number;
  sessionKind: string | null;
  sessionId: number | null;
  positionId: number | null;
  coinPair: string | null;
  side: string | null;
  orderType: string | null;
  state: string | null;
  price: Dec;
  quantity: Dec;
  filledQuantity: Dec;
  reservedKrw: Dec;
  executedFunds: Dec;
  appliedExecutedFunds: Dec;
  appliedPaidFee: Dec;
  reportedExecutedFunds: Dec;
  reportedPaidFee: Dec;
  reportedExecutedVolume: Dec;
  reportedState: string | null;
  feeSource: string | null;
  fillPriceSource: string | null;
  fillAccountingPending: boolean | null;
  /** false 는 '확정 표시 없음' — 미정산 확정이 아니다. */
  settlementFinal: boolean | null;
  failureCode: string | null;
  /** 실패 원문이 있었는지 — 원문 자체는 비공개. */
  hasFailedReason: boolean;
  unknownReason: string | null;
  signalReason: string | null;
  hasExchangeOrderId: boolean;
  /** 끝 6자리 앞에 '…'. 짧거나 없으면 null. */
  exchangeOrderIdTail: string | null;
  createdAt: string | null;
  intentCommittedAt: string | null;
  claimedAt: string | null;
  submittedAt: string | null;
  /** 앱이 체결을 확인한 시각(거래소 체결 시각 아님). */
  filledAt: string | null;
  cancelledAt: string | null;
  cancelRequestedAt: string | null;
  cancelConfirmedAt: string | null;
  sellAppliedAt: string | null;
  reportedObservedAt: string | null;
}

export interface DynamicSession extends Record<string, unknown> {
  strategyParams?: Record<string, unknown> | null;
}

/** GET /dynamic-sessions/{id}/orders — 세션 종류·ID·모드를 함께 돌려준다. */
export interface DynamicOrderPage {
  sessionKind: string;
  sessionId: number;
  tradingMode: string | null;
  asOf: string;
  sort: string;
  page: { number: number; size: number; totalElements: number; totalPages: number };
  content: SessionOrderView[];
}

/**
 * GET /trading/supervision-lease — 감시 임대 관문 상태(backend 48f44109 SupervisionLease.view, 읽기 전용).
 * targets 에는 설정한 회원만 온다. remainingMillis 는 **서버 조회 시점** 값이다(화면이 시계로 늘리지 않는다).
 */
export interface SupervisionLeaseTarget {
  target: string;
  valid: boolean;
  leaseHolder: string | null;
  remainingMillis: number;
  renewCount: number | null;
  consecutiveFailures: number;
  lastFailureCode: string | null;
}
export interface SupervisionLeaseView {
  enabled: boolean;
  configValid: boolean;
  configProblem: string | null;
  productBootId: string | null;
  ttlMaxSeconds: number;
  holder: string | null;
  settleGraceSeconds: number | null;
  targets: SupervisionLeaseTarget[];
}

/** GET /trading/trial-cost-cap — 등록 시험 전체의 누적 매수 원가 한도(계좌 잔고·월 손실 한도 아님). */
export interface TrialCostCapView {
  asOf: string;
  enabled: boolean;
  configProblem: string | null;
  configProblemDetail: string | null;
  trialId: string | null;
  capKrw: Dec;
  priorKrw: Dec;
  epoch: string | null;
  feeRate: Dec;
  nonMembers: 'ALLOW' | 'REJECT' | string | null;
  members: { kind: string; id: number; memberValid: boolean; problems: string[] | null }[] | null;
  blockingProblem: string | null;
  usage: {
    includesPriorKrw: boolean;
    boundKrw: Dec;
    confirmedKrw: Dec;
    memberRowsBoundKrw: Dec;
    rows: number;
    confirmedRows: number;
    unconfirmedRows: number;
    provenZeroRows: number;
    remainingBoundKrw: Dec;
    exceeded: boolean;
  } | null;
  rowProblem: string | null;
  lastDecision: unknown;
  lastDecisionSource: string | null;
  snapshot: string | null;
}

/** FD02 단건 자금 변동 원장 — 실자금(LIVE · DYNAMIC REAL) 세션 전용. */
export type CapitalLedgerSessionKind = 'LIVE' | 'DYNAMIC';

export type CapitalLedgerEventType =
  | 'RESERVE'
  | 'RESERVE_RELEASE'
  | 'BUY_REFUND'
  | 'SELL_CREDIT'
  | 'PHANTOM_SELL_CREDIT'
  | 'MANUAL_RELEASE'
  | 'ORPHAN_RESTORE'
  | 'RECONCILE'
  | 'OTHER';

export type CapitalLedgerCoverage = 'NO_EVENTS' | 'SINCE_LEDGER_START' | 'FROM_CREATION';

export interface CapitalLedgerEventItem {
  id: number;
  eventType: CapitalLedgerEventType | string;
  deltaAvailableKrw: number;
  deltaTotalAssetKrw: number | null;
  availableBeforeKrw: number | null;
  availableAfterKrw: number | null;
  orderId: number | null;
  positionId: number | null;
  settlementOrderRef: string | null;
  source: string;
  txMode: 'WITHIN' | 'REQUIRES_NEW' | string;
  createdAt: string;
}

export interface CapitalLedgerSummary {
  coverage: CapitalLedgerCoverage | string;
  totalEventCount: number;
  firstEventId: number | null;
  firstEventAt: string | null;
  openingAvailableKrw: number | null;
  recordedDeltaSumKrw: number;
  latestEventId: number | null;
  latestEventAt: string | null;
  latestAvailableAfterKrw: number | null;
  currentAvailableKrw: number | null;
  currentReadAt: string;
  chainConsistent: boolean | null;
  currentMatchesLatest: boolean | null;
  preLedgerDeltaKrw: number | null;
}

export interface SessionCapitalLedgerResponse {
  sessionKind: CapitalLedgerSessionKind;
  sessionId: number;
  summary: CapitalLedgerSummary;
  count: number;
  hasMore: boolean;
  nextBeforeId: number | null;
  items: CapitalLedgerEventItem[];
}

/** FD06 읽기 전용 공유 계좌 ↔ 실자금 세션 자본 대조 응답 타입. */
export type AccountReconciliationOverallStatus = 'MATCH' | 'MISMATCH' | 'UNJUDGED';
export type AccountReconciliationKrwStatus = 'MATCH' | 'SURPLUS_UNASSIGNED' | 'OVER_ALLOCATED' | 'UNJUDGED';
export type AccountReconciliationCoinStatus = 'MATCH' | 'DUST' | 'UNTRACKED_EXCESS' | 'DB_EXCESS' | 'EXCLUDED_EXTERNAL';
export type AccountReconciliationUnjudgedReason =
  | 'IN_FLIGHT_ORDERS'
  | 'PENDING_FILL_ACCOUNTING'
  | 'POST_AS_OF_FILLS';

export interface AccountReconciliationStoppedRef {
  liveStoppedCount: number;
  liveStoppedAvailableKrw: number;
  dynamicStoppedCount: number;
  dynamicStoppedAvailableKrw: number;
}

export interface AccountReconciliationKrw {
  status: AccountReconciliationKrwStatus | string;
  exchangeAvailableKrw: number;
  exchangeLockedKrw: number;
  exchangeTotalKrw: number;
  liveActiveSessionCount: number;
  liveActiveAvailableKrw: number;
  dynamicActiveSessionCount: number;
  dynamicActiveAvailableKrw: number;
  allocatedSessionKrw: number;
  openBuyCommitmentKrw: number;
  filledSinceAsOfBuyKrw: number;
  expectedTrackedKrw: number;
  unassignedKrw: number;
  toleranceKrw: number;
  stoppedReference: AccountReconciliationStoppedRef;
}

export interface AccountReconciliationCoin {
  currency: string;
  coinPair: string;
  status: AccountReconciliationCoinStatus | string;
  exchangeBalance: number;
  exchangeLocked: number;
  exchangeTotal: number;
  exchangeAvgBuyPrice: number;
  dbTrackedSize: number;
  dbLiveSize: number;
  dbDynamicSize: number;
  dbPositionCount: number;
  dbReservedSlotCount: number;
  diffQty: number;
  estimatedDiffKrw: number | null;
  estimatedValueSource: 'EXCHANGE_AVG_BUY_PRICE' | 'DB_AVG_PRICE' | 'UNKNOWN' | string;
}

export interface AccountReconciliationCoinSummary {
  totalCoins: number;
  matchCount: number;
  dustCount: number;
  untrackedExcessCount: number;
  dbExcessCount: number;
}

export interface AccountReconciliationDiagnostics {
  inFlightOrderCount: number;
  pendingFillAccountingCount: number;
  postAsOfFillCount: number;
}

export interface AccountReconciliationResponse {
  status: AccountReconciliationOverallStatus | string;
  judged: boolean;
  unjudgedReasons: (AccountReconciliationUnjudgedReason | string)[];
  diagnostics: AccountReconciliationDiagnostics;
  asOf: string;
  completedAt: string;
  fromCache: boolean;
  cacheAgeSeconds: number;
  cacheTtlSeconds: number;
  dustThresholdKrw: number;
  krw: AccountReconciliationKrw;
  coinSummary: AccountReconciliationCoinSummary;
  excludedExternalCount?: number;
  coins: AccountReconciliationCoin[];
}
export interface RuntimeSchedulerPool {
    activeCount: number | null;
    poolSize: number | null;
    corePoolSize: number | null;
    queuedTasks: number | null;
}

export interface RuntimeScheduler {
    taskName: string;
    scheduleKind: string | null;
    expectedIntervalMs?: number | null;
    configuredPeriodMs?: number | null;
    runCount: number | null;
    errorCount: number | null;
    runningCount: number | null;
    lastDurationMs: number | null;
    maxDurationMs: number | null;
    lastIntervalLagMs: number | null;
    maxIntervalLagMs: number | null;
    lastErrorType: string | null;
    lastErrorAt: string | null;
}

export interface RuntimeMetrics {
    collectedAt?: string | null;
    schedulerPool?: RuntimeSchedulerPool | null;
    schedulerPools?: Record<string, RuntimeSchedulerPool | null> | null;
    schedulers?: RuntimeScheduler[] | null;
    asyncPools?: { name: string; activeCount: number; poolSize: number; maxPoolSize: number; queueSize: number; queueRemainingCapacity: number }[] | null;
    dbPool?: { activeConnections: number | null; idleConnections: number | null; totalConnections: number | null; threadsAwaitingConnection: number | null; maxPoolSize: number | null } | null;
    exchangeHealth?: { status: string | null; latencyMs: number | null; webSocketConnected?: boolean | null; wsConnected?: boolean | null } | null;
    realtimeProtection?: Record<string, { pendingEvents: number | null; rejected: number | null; overflow: number | null; failures: number | null } | null> | null;
}

export interface DataQuality {
 collectedAt: string;
 summary: { delistedUnassessedBacklogCount?: number | null; tradingInputHealthy: boolean; auxiliarySourcesHealthy: boolean; candleIssueCount: number; missingBarsCount: number; staleBarCount: number; btcGateUnknownCount: number; delistedMarketCount: number; backtestStaleH1Count: number; enabledNewsSourceCount: number; unhealthyNewsSourceCount: number };
 tradingInput: { impact: "DIRECT_TRADING_EVALUATION"; candleIssues: { key: string; category: string; detail: string }[]; delistedMarkets404: string[]; backtestStaleH1Gaps: { coinPair: string; timeframe: string; latestCandleAt: string | null; gapDays: number; barCount: number }[] };
 auxiliarySources: { impact: "AUXILIARY_REPORTING_ONLY"; newsSources: { sourceId: number; displayName: string; sourceType: string; category: string; enabled: boolean; fetchIntervalMin: number; status: string; failureKind: string | null; consecutiveFailures: number; lastAttemptAt: string | null; lastSuccessAt: string | null; last24hCount?: number | null; lastFetchedCount: number; lastSavedCount: number }[] };
}

// ── FD13 판단 근거·설정 출처·국면/차단/실행비용 요약 (GET /api/v1/logs/decision-evidence) ──
export type DecisionEvidenceSessionType = 'LIVE' | 'DYNAMIC' | 'DYN_PAPER' | 'PAPER';
export type DecisionEvidenceSettingSource = 'SESSION_OVERRIDE' | 'GLOBAL_DB' | 'CODE_DEFAULT' | 'UNSET';

export interface DecisionEvidenceSession {
  sessionType: DecisionEvidenceSessionType;
  sessionId: number;
  strategyName: string | null;
  coinPair: string | null;
  timeframe: string | null;
  status: string | null;
  windowDays: number;
  fromUtc: string;
  toUtc: string;
}

export interface DecisionEvidenceSetting {
  key: string;
  /** 서버 Object 값(숫자·문자열·불리언·객체). UNSET 이면 null. */
  value: unknown;
  source: DecisionEvidenceSettingSource;
}

export interface DecisionEvidenceCount {
  key: string;
  count: number;
}

export interface DecisionEvidenceDecisions {
  totalEvaluations: number;
  /** BUY/SELL/HOLD/OTHER 고정 키. */
  signalCounts: Record<'BUY' | 'SELL' | 'HOLD' | 'OTHER', number>;
  executedCount: number;
  blockedCount: number;
  blockedReasons: DecisionEvidenceCount[];
  /** 공란은 UNSPECIFIED. */
  regimeDistribution: Record<string, number>;
  /** 공란은 UNKNOWN. */
  rulesetHashes: Record<string, number>;
}

export interface DecisionEvidenceDrift {
  status: 'NO_SAMPLES' | 'OK';
  sampleCount: number;
  avgSlippageBps: number | null;
  maxAbsSlippageBps: number | null;
  avgLatencyMs: number | null;
}

export interface DecisionEvidence {
  session: DecisionEvidenceSession;
  effectiveSettings: DecisionEvidenceSetting[];
  decisions: DecisionEvidenceDecisions;
  executionDrift: DecisionEvidenceDrift;
}
