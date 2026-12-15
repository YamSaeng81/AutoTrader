import type { AccountSummary, ExchangeHealth, PerformanceSummary, TradingStatus } from './types';

type QuerySnapshot<T> = {
    status: 'pending' | 'error' | 'success';
    data?: T | null;
};

type Summary = {
    value: string;
    sub?: string;
    tone?: 'positive' | 'negative' | 'warning' | 'active';
};

type Session = { status: string };
type Strategy = { isActive: boolean };

const loading: Summary = { value: '조회 중' };
const failed: Summary = { value: '조회 실패' };

export const formatKrwAmount = (n: number) => new Intl.NumberFormat('ko-KR').format(Math.round(n));
const formatPct = (n: number) => `${n >= 0 ? '+' : ''}${n.toFixed(2)}%`;

function accountSummary(account: QuerySnapshot<AccountSummary>): Summary {
    if (account.status === 'pending') return loading;
    const data = account.data;
    if (account.status === 'error' || !data || data.error) return failed;
    if (data.apiKeyConfigured === false) return { value: '—', sub: '계좌 미연동' };
    if (data.totalAssetKrw == null) return failed;
    return {
        value: `${formatKrwAmount(data.totalAssetKrw)} KRW`,
        sub: data.totalUnrealizedPnlPct == null ? undefined : `평가손익 ${formatPct(data.totalUnrealizedPnlPct)}`,
    };
}

function livePnlSummary(
    trading: QuerySnapshot<Pick<TradingStatus, 'totalPnl'>>,
    sessions: QuerySnapshot<readonly Session[]>,
    performance: QuerySnapshot<Pick<PerformanceSummary, 'returnRatePct'>>,
    runningLive: number,
): Summary {
    if (trading.status === 'pending') return loading;
    const pnl = trading.data?.totalPnl;
    if (trading.status === 'error' || pnl == null) return failed;

    let sub: string;
    if (sessions.status === 'error') sub = '실전 세션 조회 실패';
    else if (sessions.status === 'pending') sub = '실전 세션 조회 중';
    else if (runningLive === 0) sub = '진행 중인 세션 없음';
    else if (performance.status === 'pending') sub = '수익률 조회 중';
    else if (performance.status === 'error' || performance.data?.returnRatePct == null) sub = '수익률 조회 실패';
    else sub = `수익률 ${formatPct(performance.data.returnRatePct)}`;

    return {
        value: `${pnl >= 0 ? '+' : ''}${formatKrwAmount(pnl)} KRW`,
        sub,
        tone: pnl >= 0 ? 'positive' : 'negative',
    };
}

function activeSummary(
    live: QuerySnapshot<readonly Session[]>,
    paper: QuerySnapshot<readonly Session[]>,
    strategies: QuerySnapshot<readonly Strategy[]>,
    runningLive: number,
): Summary {
    const queries = [live, paper, strategies];
    if (queries.some(query => query.status === 'error')) return failed;
    if (queries.some(query => query.status === 'pending')) return loading;
    if (!live.data || !paper.data || !strategies.data) return failed;

    const runningPaper = paper.data.filter(session => session.status === 'RUNNING').length;
    const activeCount = runningLive + runningPaper;
    return {
        value: `${activeCount}개 구동 중`,
        sub: `실전 ${runningLive} · 모의 ${runningPaper} · 전략 ${strategies.data.filter(strategy => strategy.isActive).length}종 활성`,
        tone: activeCount > 0 ? 'active' : undefined,
    };
}

function healthSummary(health: QuerySnapshot<ExchangeHealth>): Summary {
    if (health.status === 'pending') return loading;
    if (health.status === 'error' || !health.data) return failed;
    const { status, latencyMs, webSocketConnected } = health.data;
    return {
        value: status === 'UP' ? 'Normal' : status === 'DEGRADED' ? 'Warning' : status,
        sub: `거래소 응답 ${latencyMs}ms · WS ${webSocketConnected ? '연결됨' : '끊김'}`,
        tone: status === 'UP' ? 'positive' : status === 'DEGRADED' ? 'warning' : 'negative',
    };
}

export function getDashboardSummary({ account, trading, live, performance, paper, strategies, health }: {
    account: QuerySnapshot<AccountSummary>;
    trading: QuerySnapshot<Pick<TradingStatus, 'totalPnl'>>;
    live: QuerySnapshot<readonly Session[]>;
    performance: QuerySnapshot<Pick<PerformanceSummary, 'returnRatePct'>>;
    paper: QuerySnapshot<readonly Session[]>;
    strategies: QuerySnapshot<readonly Strategy[]>;
    health: QuerySnapshot<ExchangeHealth>;
}) {
    const runningLive = live.data?.filter(session => session.status === 'RUNNING').length ?? 0;
    return {
        account: accountSummary(account),
        livePnl: livePnlSummary(trading, live, performance, runningLive),
        active: activeSummary(live, paper, strategies, runningLive),
        health: healthSummary(health),
    };
}
