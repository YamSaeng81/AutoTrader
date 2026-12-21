import axios from 'axios';
import { isProtectedPaper } from './paperSessionProtection.mjs';
import type { DecisionEvidence, DecisionEvidenceSessionType } from './types';
import type { HealthCheckExecution, HealthSnapshot } from './healthCheckView';
import type {
    ApiResponse, BacktestRequest, BacktestResult, TradeRecord, PageResponse, StrategyType,
    StrategyInfo, PaperTradingBalance, PaperPosition, PaperTradingStartRequest,
    MultiStrategyPaperRequest, MultiStrategyBacktestRequest, BatchBacktestRequest,
    WalkForwardRequest, WalkForwardBatchRequest, WalkForwardResult, EntryFilterRequest, VolTargetRequest,
    TradingStatus, Position, LiveOrder, ExchangeHealth, RiskConfig,
    DynamicSession, LiveTradingSession, LiveTradingStartRequest, PerformanceSummary, WsStatusResponse,
    SignalStatsResponse, NightlySchedulerConfig, BacktestJob,
    EntryPauseStatus, EntryPauseRequest, EntryResumeRequest,
    EquitySnapshotSessionKind, EquitySnapshotGranularity, SessionEquitySnapshotSeries,
    CapitalLedgerSessionKind, CapitalLedgerEventType, SessionCapitalLedgerResponse,
} from './types';

// 클라이언트 컴포넌트에서 사용: /api/proxy 경유 → 서버사이드에서 API_TOKEN 주입
// NEXT_PUBLIC_API_TOKEN을 번들에 포함하지 않기 위해 Next.js API Route proxy 사용
const api = axios.create({
    baseURL: '/api/proxy',
    timeout: 30000,
});

function backtestPayload<T extends { entryFilter?: EntryFilterRequest; volTarget?: VolTargetRequest }>(request: T) {
    const { entryFilter, volTarget, ...payload } = request;
    const hasEntryFilter = entryFilter && (
        entryFilter.blockBtcBearMacro || entryFilter.minCoinRet24hPct !== undefined || entryFilter.minVolumeRatio20 !== undefined
    );
    return {
        ...payload,
        ...(hasEntryFilter && { entryFilter }),
        ...(volTarget && { volTarget }),
    };
}

export const backtestApi = {
    run: (req: BacktestRequest) =>
        api.post<ApiResponse<{ jobId: number; message: string }>>('/api/v1/backtest/run-async', backtestPayload(req)).then(r => r.data),
    runMultiStrategy: (req: MultiStrategyBacktestRequest) =>
        api.post<ApiResponse<{ jobId: number; message: string }>>('/api/v1/backtest/multi-strategy-async', req).then(r => r.data),
    runBatch: (req: BatchBacktestRequest) =>
        api.post<ApiResponse<{ jobId: number; total: number; message: string }>>('/api/v1/backtest/batch-async', backtestPayload(req)).then(r => r.data),
    get: (id: string) =>
        api.get<ApiResponse<BacktestResult>>(`/api/v1/backtest/${id}`).then(r => r.data),
    list: () =>
        api.get<ApiResponse<BacktestResult[]>>('/api/v1/backtest/list').then(r => r.data),
    compare: (ids: string[]) =>
        api.get<ApiResponse<BacktestResult[]>>('/api/v1/backtest/compare', { params: { ids: ids.join(',') } }).then(r => r.data),
    trades: (id: string, page = 0, size = 10000) =>
        api.get<ApiResponse<PageResponse<TradeRecord>>>(`/api/v1/backtest/${id}/trades`, { params: { page, size } }).then(r => r.data),
    walkForward: (req: WalkForwardRequest) =>
        api.post<ApiResponse<WalkForwardResult>>('/api/v1/backtest/walk-forward', backtestPayload(req), { timeout: 300000 }).then(r => r.data),
    walkForwardBatch: (req: WalkForwardBatchRequest) =>
        api.post<ApiResponse<{ jobId: number; total: number; message: string }>>('/api/v1/backtest/walk-forward-batch-async', backtestPayload(req)).then(r => r.data),
    walkForwardHistory: () =>
        api.get<ApiResponse<WalkForwardResult[]>>('/api/v1/backtest/walk-forward/history').then(r => r.data),
    delete: (id: string | number) =>
        api.delete<ApiResponse<null>>(`/api/v1/backtest/${id}`).then(r => r.data),
    bulkDelete: (ids: (string | number)[]) =>
        api.delete<ApiResponse<null>>('/api/v1/backtest/bulk', { data: { ids } }).then(r => r.data),
    availableCoins: (timeframe: string) =>
        api.get<ApiResponse<string[]>>('/api/v1/backtest/available-coins', { params: { timeframe } }).then(r => r.data),
};

interface StrategyTypeOption {
    type: StrategyType;
    name: string;
    description: string;
    params: { name: string; type: string; default: number; description: string }[];
}

export const systemApi = {
    strategyTypes: () => api.get<ApiResponse<StrategyTypeOption[]>>('/api/v1/strategies/types').then(r => r.data),
    coins: () => api.get<ApiResponse<string[]>>('/api/v1/data/coins').then(r => r.data),
};

export const strategyApi = {
    list: () =>
        api.get<ApiResponse<StrategyInfo[]>>('/api/v1/strategies').then(r => r.data),
    get: (name: string) =>
        api.get<ApiResponse<StrategyInfo>>(`/api/v1/strategies/${name}`).then(r => r.data),
    walkForwardGateStatus: () =>
        api.get<ApiResponse<import('./types').WalkForwardGateStatusResponse>>('/api/v1/strategies/walk-forward-gate-status').then(r => r.data),
    create: (config: unknown) =>
        api.post<ApiResponse<unknown>>('/api/v1/strategies', config).then(r => r.data),
    update: (id: string, config: unknown) =>
        api.put<ApiResponse<unknown>>(`/api/v1/strategies/${id}`, config).then(r => r.data),
    toggle: (id: string) =>
        api.patch<ApiResponse<unknown>>(`/api/v1/strategies/${id}/toggle`).then(r => r.data),
    toggleActive: (name: string) =>
        api.patch<ApiResponse<StrategyInfo>>(`/api/v1/strategies/${name}/active`).then(r => r.data),
};

export const dataApi = {
    collect: (req: { coinPair: string; timeframe: string; startDate: string; endDate: string }) =>
        api.post<ApiResponse<{ status: string; coinPair: string; timeframe: string }>>('/api/v1/data/collect', req).then(r => r.data),
    batchCollect: (req: { coinPairs: string[]; timeframe: string; startDate: string; endDate: string }) =>
        api.post<ApiResponse<{ status: string; coinCount: number; coinPairs: string[]; timeframe: string }>>('/api/v1/data/collect/batch', req).then(r => r.data),
    coins: () =>
        api.get<ApiResponse<string[]>>('/api/v1/data/coins').then(r => r.data),
    markets: () =>
        api.get<ApiResponse<{ market: string; koreanName: string; englishName: string }[]>>('/api/v1/data/markets').then(r => r.data),
    summary: () =>
        api.get<ApiResponse<{ coinPair: string; timeframe: string; from: string; to: string; count: number }[]>>('/api/v1/data/summary').then(r => r.data),
    deleteCandles: (coinPair: string, timeframe?: string) =>
        api.delete<ApiResponse<{ coinPair: string; timeframe: string; deletedCount: number }>>(
            '/api/v1/data/candles',
            { params: timeframe ? { coinPair, timeframe } : { coinPair } }
        ).then(r => r.data),
};

export const logApi = {
    strategyLogs: (page = 0, size = 50, sessionType = 'ALL', sessionId?: number) =>
        api.get<ApiResponse<{ content: unknown[]; totalElements: number; totalPages: number; number: number }>>('/api/v1/logs/strategy', {
            params: {
                page,
                size,
                sessionType: sessionType === 'ALL' ? undefined : sessionType,
                sessionId: sessionId ?? undefined,
            }
        }).then(r => r.data),

    /**
     * 세션 하나의 누적 로그를 LLM 에 보내 전략 분석을 요청한다.
     * 응답은 즉시 돌아오고(접수 여부만), 분석 결과는 텔레그램으로 온다.
     * sessionType 은 반드시 세션의 실제 구분을 넘길 것 — 모의 동적 세션은 'DYN_PAPER' 이다.
     */
    llmAnalysis: (sessionType: string, sessionId: number, hours = 24) =>
        api.post<ApiResponse<{ accepted: boolean; message: string; logCount: number; positionCount: number }>>(
            '/api/v1/logs/llm-analysis', null,
            { params: { sessionType, sessionId, hours } },
        ).then(r => r.data),

    signalStats: (days = 30, sessionType = 'ALL') =>
        api.get<ApiResponse<SignalStatsResponse>>('/api/v1/logs/signal-stats', {
            params: {
                days,
                sessionType: sessionType === 'ALL' ? undefined : sessionType,
            }
        }).then(r => r.data),
};

const entryPausePath = '/api/v1/trading/entry-pause';

export const entryPauseApi = {
    get: (signal?: AbortSignal) =>
        api.get<ApiResponse<EntryPauseStatus>>(entryPausePath, { signal }).then(r => r.data),
    pause: (request: EntryPauseRequest) =>
        api.post<ApiResponse<EntryPauseStatus>>(entryPausePath, request).then(r => r.data),
    resume: (request: EntryResumeRequest = {}) =>
        api.post<ApiResponse<EntryPauseStatus>>(`${entryPausePath}/resume`, request).then(r => r.data),
};

export const sessionEquitySnapshotApi = {
    get: (kind: EquitySnapshotSessionKind, sessionId: number, granularity: EquitySnapshotGranularity, signal?: AbortSignal) =>
        api.get<ApiResponse<SessionEquitySnapshotSeries>>(
            `/api/v1/trading/equity-snapshots/${kind}/${sessionId}`,
            { params: { granularity, limit: 200 }, signal },
        ).then(r => r.data),
};

export const tradingApi = {
    // 세션 관리
    createSession: (req: LiveTradingStartRequest) =>
        api.post<ApiResponse<LiveTradingSession>>('/api/v1/trading/sessions', req).then(r => r.data),
    createMulti: (req: import('./types').MultiStrategyLiveTradingRequest) =>
        api.post<ApiResponse<LiveTradingSession[]>>('/api/v1/trading/sessions/multi', req).then(r => r.data),
    listSessions: () =>
        api.get<ApiResponse<LiveTradingSession[]>>('/api/v1/trading/sessions').then(r => r.data),
    sessionIndex: () =>
        api.get<ApiResponse<import('./types').SessionIndexEntry[]>>('/api/v1/trading/sessions/index').then(r => r.data),
    getSession: (id: number) =>
        api.get<ApiResponse<LiveTradingSession>>(`/api/v1/trading/sessions/${id}`).then(r => r.data),
    startSession: (id: number) =>
        api.post<ApiResponse<LiveTradingSession>>(`/api/v1/trading/sessions/${id}/start`).then(r => r.data),
    stopSession: (id: number) =>
        api.post<ApiResponse<LiveTradingSession>>(`/api/v1/trading/sessions/${id}/stop`).then(r => r.data),
    emergencyStopSession: (id: number) =>
        api.post<ApiResponse<LiveTradingSession>>(`/api/v1/trading/sessions/${id}/emergency-stop`).then(r => r.data),
    deleteSession: (id: number) =>
        api.delete<ApiResponse<null>>(`/api/v1/trading/sessions/${id}`).then(r => r.data),
    getSessionPositions: (id: number) =>
        api.get<ApiResponse<Position[]>>(`/api/v1/trading/sessions/${id}/positions`).then(r => r.data),
    /** 세션 주문 — 허용 필드 OrderView 페이지(backend 12af16c0). sort 는 createdAt|id[,asc|desc], 생략 시 서버 기본 createdAt,desc. */
    getSessionOrders: (id: number, page = 0, size = 20, sort?: string) =>
        api.get<ApiResponse<PageResponse<import('./types').SessionOrderView>>>(`/api/v1/trading/sessions/${id}/orders`, { params: sort ? { page, size, sort } : { page, size } }).then(r => r.data),
    /** 등록 시험 누적 매수 원가 한도(읽기 전용, 실패=503 TRIAL_COST_CAP_READ_FAILED). */
    getTrialCostCap: () =>
        api.get<ApiResponse<import('./types').TrialCostCapView>>('/api/v1/trading/trial-cost-cap').then(r => r.data),
    /** 감시 임대 상태(읽기 전용 GET). 부여·갱신 POST 는 화면에 두지 않는다 — 외부 감시기만 보낸다. */
    getSupervisionLease: () =>
        api.get<ApiResponse<import('./types').SupervisionLeaseView>>('/api/v1/trading/supervision-lease').then(r => r.data),
    getSessionChart: (id: number) =>
        api.get<ApiResponse<{ candles: unknown[]; orders: unknown[] }>>(`/api/v1/trading/sessions/${id}/chart`).then(r => r.data),

    // 전체 상태
    getStatus: () =>
        api.get<ApiResponse<TradingStatus>>('/api/v1/trading/status').then(r => r.data),
    emergencyStopAll: () =>
        api.post<ApiResponse<TradingStatus>>('/api/v1/trading/emergency-stop').then(r => r.data),

    // 전체 포지션/주문
    getPositions: () =>
        api.get<ApiResponse<Position[]>>('/api/v1/trading/positions').then(r => r.data),
    getOrders: (page = 0, size = 20, sessionIds?: number[], dateFrom?: string, dateTo?: string) => {
        const params = new URLSearchParams();
        params.set('page', String(page));
        params.set('size', String(size));
        sessionIds?.forEach(id => params.append('sessionId', String(id)));
        if (dateFrom) params.set('dateFrom', dateFrom);
        if (dateTo) params.set('dateTo', dateTo);
        return api
            .get<ApiResponse<PageResponse<LiveOrder>>>(`/api/v1/trading/orders?${params.toString()}`)
            .then(r => r.data);
    },
    cancelOrder: (id: number) =>
        api.delete<ApiResponse<null>>(`/api/v1/trading/orders/${id}`).then(r => r.data),

    // 리스크 / 거래소
    getRiskConfig: () =>
        api.get<ApiResponse<RiskConfig & { maxPortfolioDrawdownPct?: number | null }>>('/api/v1/trading/risk/config').then(r => r.data),
    updateRiskConfig: (config: Omit<RiskConfig, 'id'>) =>
        api.put<ApiResponse<RiskConfig>>('/api/v1/trading/risk/config', config).then(r => r.data),
    getExchangeHealth: () =>
        api.get<ApiResponse<ExchangeHealth>>('/api/v1/trading/health/exchange').then(r => r.data),

    // 성과 통계
    // closedSince: "YYYY-MM-DD" — 지정 시 그 이후 청산된 포지션만 집계 (P0 체결가 버그 이전
    // 오염 데이터 제외용, 2026-07-02 감사)
    getPerformance: (closedSince?: string, signal?: AbortSignal) =>
        api.get<ApiResponse<PerformanceSummary>>('/api/v1/trading/performance', {
            params: closedSince ? { closedSince } : undefined,
            signal,
        }).then(r => r.data),

    /** 벤치마크(매수 후 보유) 대비 알파 — 시장 대비 실제로 잘하고 있는지 판정용 */
    getBenchmarkAlpha: () =>
        api.get<ApiResponse<BenchmarkAlpha>>('/api/v1/trading/benchmark-alpha').then(r => r.data),
};

/* FD13 4차 — 판단 근거 조회(보호 세션 사전 차단 + 응답 일치 검증). */
export class DecisionEvidenceProtectedError extends Error {
  constructor() {
    super('보호 검증 세션(522~587)은 중간 성과/판단 근거를 열람하지 않습니다');
    this.name = 'DecisionEvidenceProtectedError';
  }
}

export type DecisionEvidenceGetter = (
  url: string,
  config: { params: { sessionType: DecisionEvidenceSessionType; sessionId: number; days: number }; signal?: AbortSignal },
) => Promise<{ data: ApiResponse<DecisionEvidence> }>;

const VALID_DECISION_EVIDENCE_SESSION_TYPES = new Set<DecisionEvidenceSessionType>(['LIVE', 'DYNAMIC', 'DYN_PAPER', 'PAPER']);

/**
 * 보호 세션·잘못된 입력은 네트워크 요청 전에 거절한다. 응답의 세션 종류·번호·기간이 요청과 어긋나면 오류로 본다.
 */
export async function fetchDecisionEvidence(
  get: DecisionEvidenceGetter,
  sessionType: DecisionEvidenceSessionType,
  sessionId: number,
  days: number,
  signal?: AbortSignal,
): Promise<DecisionEvidence> {
  const normalizedType = String(sessionType ?? '').trim().toUpperCase();
  if (!VALID_DECISION_EVIDENCE_SESSION_TYPES.has(normalizedType as DecisionEvidenceSessionType)) {
    throw new Error('유효하지 않은 세션 종류입니다.');
  }
  const safeType = normalizedType as DecisionEvidenceSessionType;
  if (safeType === 'PAPER' && isProtectedPaper(sessionId)) throw new DecisionEvidenceProtectedError();
  if (!Number.isSafeInteger(sessionId) || sessionId <= 0) throw new Error('세션 번호가 올바르지 않습니다.');
  if (!Number.isInteger(days) || days < 1 || days > 90) throw new Error('조회 기간은 1~90일이어야 합니다.');
  const { data: body } = await get('/api/v1/logs/decision-evidence', {
    params: { sessionType: safeType, sessionId, days }, signal,
  });
  const ev = body?.data;
  if (!body?.success || !ev || !ev.session || ev.session.sessionType !== safeType ||
      ev.session.sessionId !== sessionId || ev.session.windowDays !== days ||
      !Array.isArray(ev.effectiveSettings) || !ev.decisions || !ev.executionDrift) {
    throw new Error('판단 근거 응답이 유효하지 않습니다.');
  }
  return ev;
}

/** FD13 — 세션 판단 근거 요약. 보호 66세션(PAPER #522..587)은 요청을 보내지 않고 즉시 거절한다. */
export const decisionEvidenceApi = {
    get: (sessionType: DecisionEvidenceSessionType, sessionId: number, days: number, signal?: AbortSignal) =>
        fetchDecisionEvidence((url, config) => api.get<ApiResponse<DecisionEvidence>>(url, config),
            sessionType, sessionId, days, signal),
};
export const getDecisionEvidence = decisionEvidenceApi.get;

/** FD02 — 실자금(LIVE · DYNAMIC REAL) 단건 세션 자금 변동 원장 조회 API. */
export const capitalLedgerApi = {
    get: (
        kind: CapitalLedgerSessionKind,
        sessionId: number,
        options?: {
            eventType?: CapitalLedgerEventType;
            beforeId?: number;
            limit?: number;
            signal?: AbortSignal;
        },
    ) => {
        const params: Record<string, string | number> = {};
        if (options?.eventType) params.eventType = options.eventType;
        if (options?.beforeId != null) params.beforeId = options.beforeId;
        if (options?.limit != null) params.limit = options.limit;
        return api
            .get<ApiResponse<SessionCapitalLedgerResponse>>(
                `/api/v1/trading/capital-ledger/${kind}/${sessionId}`,
                { params, signal: options?.signal },
            )
            .then(r => r.data);
    },
};

/** GET /api/v1/trading/benchmark-alpha 응답 */
export interface BenchmarkAlpha {
    available: boolean;
    reason?: string;
    periodStart?: string;
    measuredAt?: string;
    system?: {
        liveSessions: number;
        liveReturnPct: number;
        dynamicSessions: number;
        dynamicReturnPct: number;
        totalInitialCapital: number;
        totalAssetKrw: number;
        totalReturnPct: number;
    };
    benchmark?: { coinPair: string; returnPct: number | null; available: boolean }[];
    alpha?: {
        altAvgReturnPct: number | null;
        btcReturnPct: number | null;
        vsAltAvgPct: number | null;
        vsBtcPct: number | null;
    };
}

export const paperTradingApi = {
    sessions: () =>
        api.get<ApiResponse<import('./types').PaperSession[]>>('/api/v1/paper-trading/sessions').then(r => r.data),
    start: (req: PaperTradingStartRequest) =>
        api.post<ApiResponse<import('./types').PaperSession>>('/api/v1/paper-trading/sessions', req).then(r => r.data),
    startMulti: (req: MultiStrategyPaperRequest) =>
        api.post<ApiResponse<import('./types').PaperSession[]>>('/api/v1/paper-trading/sessions/multi', req).then(r => r.data),
    getSession: (id: string | number) =>
        api.get<ApiResponse<PaperTradingBalance>>(`/api/v1/paper-trading/sessions/${id}`).then(r => r.data),
    positions: (id: string | number, status = 'OPEN') =>
        api.get<ApiResponse<PaperPosition[]>>(`/api/v1/paper-trading/sessions/${id}/positions`, { params: { status } }).then(r => r.data),
    orders: (id: string | number, page = 0) =>
        api.get<ApiResponse<PageResponse<unknown>>>(`/api/v1/paper-trading/sessions/${id}/orders`, { params: { page } }).then(r => r.data),
    stop: (id: string | number) =>
        api.post<ApiResponse<unknown>>(`/api/v1/paper-trading/sessions/${id}/stop`).then(r => r.data),
    chart: (id: string | number) =>
        api.get<ApiResponse<{ candles: unknown[]; orders: unknown[] }>>(`/api/v1/paper-trading/sessions/${id}/chart`).then(r => r.data),
    deleteHistory: (id: string | number) =>
        api.delete<ApiResponse<null>>(`/api/v1/paper-trading/history/${id}`).then(r => r.data),
    bulkDeleteHistory: (ids: (string | number)[]) =>
        api.delete<ApiResponse<null>>('/api/v1/paper-trading/history/bulk', { data: { ids } }).then(r => r.data),

    // 성과 통계
    getPerformance: () =>
        api.get<ApiResponse<PerformanceSummary>>('/api/v1/paper-trading/performance').then(r => r.data),
};

export const accountApi = {
    summary: () =>
        api.get<ApiResponse<import('./types').AccountSummary>>('/api/v1/account/summary').then(r => r.data),
    reconciliation: (refresh = false) =>
        api.get<ApiResponse<import('./types').AccountReconciliationResponse>>(
            '/api/v1/trading/account-reconciliation',
            refresh ? { params: { refresh: true } } : undefined,
        ).then(r => r.data),
};

export const logsApi = {
    regimeHistory: (size = 100, signal?: AbortSignal) =>
        api.get<ApiResponse<import('./types').RegimeChangeLog[]>>(`/api/v1/logs/regime-history?size=${size}`, { signal }).then(r => r.data),
    strategyWeights: () =>
        api.get<ApiResponse<Record<string, unknown>>>('/api/v1/logs/strategy-weights').then(r => r.data),
    optimizeWeights: () =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/logs/strategy-weights/optimize').then(r => r.data),
};

// ── Admin API ────────────────────────────────────────────────────────────────

export const adminLlmApi = {
    getProviders: () =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/admin/llm/providers').then(r => r.data),
    updateProvider: (providerName: string, body: Record<string, unknown>) =>
        api.put<ApiResponse<string>>(`/api/v1/admin/llm/providers/${providerName}`, body).then(r => r.data),
    getTasks: () =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/admin/llm/tasks').then(r => r.data),
    updateTask: (taskName: string, body: Record<string, unknown>) =>
        api.put<ApiResponse<string>>(`/api/v1/admin/llm/tasks/${taskName}`, body).then(r => r.data),
    testProvider: (providerName: string, prompt: string) =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/admin/llm/test/provider', { providerName, prompt }).then(r => r.data),
    testTask: (task: string, systemPrompt: string, userPrompt: string) =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/admin/llm/test/task', { task, systemPrompt, userPrompt }).then(r => r.data),
    getLogs: (params: { page?: number; size?: number; task?: string; provider?: string }) =>
        api.get<ApiResponse<Record<string, unknown>>>('/api/v1/admin/llm/logs', { params }).then(r => r.data),
    getLogDetail: (id: number) =>
        api.get<ApiResponse<Record<string, unknown>>>(`/api/v1/admin/llm/logs/${id}`).then(r => r.data),
    getTokenStats: () =>
        api.get<ApiResponse<Record<string, unknown>>>('/api/v1/admin/llm/logs/stats').then(r => r.data),
};

export const adminNewsApi = {
    getSources: () =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/admin/news-sources').then(r => r.data),
    createSource: (body: Record<string, unknown>) =>
        api.post<ApiResponse<string>>('/api/v1/admin/news-sources', body).then(r => r.data),
    updateSource: (sourceId: string, body: Record<string, unknown>) =>
        api.put<ApiResponse<string>>(`/api/v1/admin/news-sources/${sourceId}`, body).then(r => r.data),
    deleteSource: (sourceId: string) =>
        api.delete<ApiResponse<string>>(`/api/v1/admin/news-sources/${sourceId}`).then(r => r.data),
    fetchNow: (sourceId: string) =>
        api.post<ApiResponse<Record<string, unknown>>>(`/api/v1/admin/news-sources/${sourceId}/fetch`).then(r => r.data),
    getCache: (params?: { size?: number; category?: string }) =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/admin/news-sources/cache', { params }).then(r => r.data),
};

export const adminReportApi = {
    getConfig: () =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/admin/reports/config').then(r => r.data),
    updateConfig: (updates: Record<string, string>) =>
        api.put<ApiResponse<string>>('/api/v1/admin/reports/config', updates).then(r => r.data),
    trigger: (hours = 12) =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/admin/reports/trigger', { hours }).then(r => r.data),
    getHistory: (size = 20) =>
        api.get<ApiResponse<Record<string, unknown>[]>>(`/api/v1/admin/reports/history?size=${size}`).then(r => r.data),
};

export const adminDiscordApi = {
    getChannels: () =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/admin/discord/channels').then(r => r.data),
    updateChannel: (channelType: string, body: Record<string, unknown>) =>
        api.put<ApiResponse<string>>(`/api/v1/admin/discord/channels/${channelType}`, body).then(r => r.data),
    testChannel: (channelType: string) =>
        api.post<ApiResponse<Record<string, unknown>>>(`/api/v1/admin/discord/test/${channelType}`).then(r => r.data),
    sendBriefing: (channels?: string[]) =>
        api.post<ApiResponse<string>>('/api/v1/admin/discord/briefing',
            channels ? { channels } : undefined).then(r => r.data),
    getLogs: (size = 50) =>
        api.get<ApiResponse<Record<string, unknown>[]>>(`/api/v1/admin/discord/logs?size=${size}`).then(r => r.data),
};

export const adminHealthCheckApi = {
    dataQuality: () => api.get<ApiResponse<import('./types').DataQuality>>('/api/v1/admin/health-check/data-quality').then(r => r.data),
    runtimeMetrics: () =>
        api.get<ApiResponse<import('./types').RuntimeMetrics>>('/api/v1/admin/health-check/runtime-metrics').then(r => r.data),
    history: (limit = 20) =>
        api.get<ApiResponse<HealthSnapshot[]>>('/api/v1/admin/health-check/history', { params: { limit } }).then(r => r.data),
    trigger: () =>
        api.post<ApiResponse<{ triggered: boolean } & HealthCheckExecution>>('/api/v1/admin/health-check/trigger').then(r => r.data),
};

export const settingsApi = {
    systemMetrics: () =>
        api.get<ApiResponse<import('./types').SystemMetrics>>('/api/v1/settings/system-metrics').then(r => r.data),
    telegramLogs: (page = 0, size = 50) =>
        api.get<ApiResponse<import('./types').TelegramLogsResponse>>('/api/v1/settings/telegram/logs', { params: { page, size } }).then(r => r.data),
    telegramTest: () =>
        api.post<ApiResponse<{ success: boolean }>>('/api/v1/settings/telegram/test', {}).then(r => r.data),
    upbitStatus: () =>
        api.get<ApiResponse<import('./types').UpbitStatusResponse>>('/api/v1/settings/upbit/status').then(r => r.data),
    upbitOrderChance: (market = 'KRW-ETH') =>
        api.get<ApiResponse<Record<string, unknown>>>('/api/v1/settings/upbit/order-chance', { params: { market } }).then(r => r.data),
    upbitTestOrder: (market: string, side: string, amount: number) =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/settings/upbit/test-order', { market, side, amount }).then(r => r.data),
    upbitExchangeOrders: (market = 'KRW-ETH', state = 'done', limit = 10) =>
        api.get<ApiResponse<{ orders: Record<string, unknown>[]; count: number; error?: string }>>(
            '/api/v1/settings/upbit/exchange-orders', { params: { market, state, limit } }
        ).then(r => r.data),
    upbitTicker: (markets = 'KRW-BTC,KRW-ETH,KRW-XRP,KRW-SOL,KRW-DOGE') =>
        api.get<ApiResponse<Record<string, unknown>[]>>('/api/v1/settings/upbit/ticker', { params: { markets } }).then(r => r.data),
    wsStatus: () =>
        api.get<ApiResponse<WsStatusResponse>>('/api/v1/settings/websocket/status').then(r => r.data),
    wsReconnect: () =>
        api.post<ApiResponse<{ success: boolean; message: string }>>('/api/v1/settings/websocket/reconnect', {}).then(r => r.data),
    serverLogs: (levels: string[] = ['ALL'], keyword = '', lines = 200) =>
        api.get<ApiResponse<{ entries: ServerLogEntry[]; total: number; filtered: number; returned: number }>>(
            '/api/v1/settings/server-logs', { params: { level: levels.join(','), keyword, lines } }
        ).then(r => r.data),
    dbStats: () =>
        api.get<ApiResponse<DbStats>>('/api/v1/settings/db/stats').then(r => r.data),
    dbReset: (target: 'BACKTEST' | 'PAPER_TRADING' | 'LIVE_TRADING', password: string) =>
        api.post<ApiResponse<{ target: string; deleted: Record<string, number>; total: number }>>(
            '/api/v1/settings/db/reset', { target, password }
        ).then(r => r.data),
};

export interface ServerLogEntry {
    timestamp: string;
    level: string;
    logger: string;
    message: string;
}

export interface DbStats {
    backtest:     Record<string, number>;
    paperTrading: Record<string, number>;
    liveTrading:  Record<string, number>;
}

export const dynamicSessionApi = {
    list: () =>
        api.get<ApiResponse<DynamicSession[]>>('/api/v1/dynamic-sessions').then(r => r.data),
    get: (id: number) =>
        api.get<ApiResponse<DynamicSession>>(`/api/v1/dynamic-sessions/${id}`).then(r => r.data),
    /** 보유 코인 이력 (매수/매도 사유·손익 포함, 최신순) */
    positions: (id: number) =>
        api.get<ApiResponse<Record<string, unknown>[]>>(`/api/v1/dynamic-sessions/${id}/positions`).then(r => r.data),
    /** 세션 주문 페이지 — (session_kind, id) 범위, 허용 필드 OrderView(backend 12af16c0). */
    orders: (id: number, page = 0, size = 20, sort?: string) =>
        api.get<ApiResponse<import('./types').DynamicOrderPage>>(`/api/v1/dynamic-sessions/${id}/orders`, { params: sort ? { page, size, sort } : { page, size } }).then(r => r.data),
    create: (req: {
        strategyType: string; timeframe: string; initialCapital: number;
        stopLossPct?: number; investRatio?: number;
        maxHoldHours?: number; strategyParams?: Record<string, unknown>;
        maxCandidateSize?: number; targetWatchSize?: number;
        minAtrPct?: number; maxSpreadPct?: number; watchlistRefreshMin?: number;
        tradingMode?: 'REAL' | 'PAPER';
        allowExperimentalLive?: boolean;
    }) =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/dynamic-sessions', req).then(r => r.data),
    start: (id: number) =>
        api.post<ApiResponse<Record<string, unknown>>>(`/api/v1/dynamic-sessions/${id}/start`).then(r => r.data),
    stop: (id: number) =>
        api.post<ApiResponse<Record<string, unknown>>>(`/api/v1/dynamic-sessions/${id}/stop`).then(r => r.data),
    emergencyStop: (id: number) =>
        api.post<ApiResponse<Record<string, unknown>>>(`/api/v1/dynamic-sessions/${id}/emergency-stop`).then(r => r.data),
    delete: (id: number) =>
        api.delete<ApiResponse<void>>(`/api/v1/dynamic-sessions/${id}`).then(r => r.data),
};

export const schedulerApi = {
    getConfig: () =>
        api.get<ApiResponse<NightlySchedulerConfig>>('/api/v1/scheduler/nightly').then(r => r.data),
    updateConfig: (config: Partial<NightlySchedulerConfig>) =>
        api.put<ApiResponse<NightlySchedulerConfig>>('/api/v1/scheduler/nightly', config).then(r => r.data),
    triggerNow: () =>
        api.post<ApiResponse<Record<string, unknown>>>('/api/v1/scheduler/nightly/trigger').then(r => r.data),
    listJobs: () =>
        api.get<ApiResponse<BacktestJob[]>>('/api/v1/backtest/jobs').then(r => r.data),
    cancelJob: (jobId: number) =>
        api.post<ApiResponse<BacktestJob>>(`/api/v1/backtest/job/${jobId}/cancel`).then(r => r.data),
};

// ── CSV 다운로드 유틸 ─────────────────────────────────────────────────────────

async function downloadCsv(path: string, filename: string) {
    const res = await fetch(`/api/proxy${path}`, { method: 'GET' });
    if (!res.ok) throw new Error(`CSV 다운로드 실패: ${res.status}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}

const today = () => new Date().toISOString().slice(0, 10).replace(/-/g, '');

export const csvExportApi = {
    backtestHistory: () =>
        downloadCsv('/api/v1/export/csv/backtest', `backtest_history_${today()}.csv`),
    backtestTrades: (runId?: number) =>
        downloadCsv(
            `/api/v1/export/csv/backtest/trades${runId ? `?runId=${runId}` : ''}`,
            runId ? `backtest_trades_run${runId}_${today()}.csv` : `backtest_trades_all_${today()}.csv`,
        ),
    walkForwardHistory: () =>
        downloadCsv('/api/v1/export/csv/walk-forward', `walk_forward_history_${today()}.csv`),
    liveTradingSessions: (sessionIds?: number[]) => {
        const qs = sessionIds?.length
            ? `?${sessionIds.map((id) => `sessionIds=${id}`).join('&')}`
            : '';
        return downloadCsv(
            `/api/v1/export/csv/live-trading/sessions${qs}`,
            `live_trading_sessions_${today()}.csv`,
        );
    },
    liveTradingPositions: (sessionIds?: number[]) => {
        const qs = sessionIds?.length
            ? `?${sessionIds.map((id) => `sessionIds=${id}`).join('&')}`
            : '';
        return downloadCsv(
            `/api/v1/export/csv/live-trading/positions${qs}`,
            `live_trading_positions_${today()}.csv`,
        );
    },
    liveTradingOrders: (sessionIds?: number[], dateFrom?: string, dateTo?: string) => {
        const params = new URLSearchParams();
        sessionIds?.forEach(id => params.append('sessionIds', String(id)));
        if (dateFrom) params.set('dateFrom', dateFrom);
        if (dateTo) params.set('dateTo', dateTo);
        const qs = params.toString();
        return downloadCsv(
            `/api/v1/export/csv/live-trading/orders${qs ? `?${qs}` : ''}`,
            `live_trading_orders_${today()}.csv`,
        );
    },
    paperTradingSessions: () =>
        downloadCsv('/api/v1/export/csv/paper-trading/sessions', `paper_trading_sessions_${today()}.csv`),
    paperTradingPositions: () =>
        downloadCsv('/api/v1/export/csv/paper-trading/positions', `paper_trading_positions_${today()}.csv`),
    signalQuality: (days = 90, sessionType = 'ALL') =>
        downloadCsv(
            `/api/v1/export/csv/signal-quality?days=${days}&sessionType=${sessionType}`,
            `signal_quality_${days}d_${today()}.csv`,
        ),
    strategyLogs: (sessionType = 'ALL', sessionId?: number) => {
        const params = new URLSearchParams();
        if (sessionType && sessionType !== 'ALL') params.set('sessionType', sessionType);
        if (sessionId != null) params.set('sessionId', String(sessionId));
        const qs = params.toString();
        return downloadCsv(
            `/api/v1/export/csv/strategy-logs${qs ? `?${qs}` : ''}`,
            `strategy_logs_${today()}.csv`,
        );
    },
};
