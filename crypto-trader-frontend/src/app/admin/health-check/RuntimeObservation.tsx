'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { adminHealthCheckApi } from '@/lib/api';
import { formatObservationKst, formatRuntimeNumber as number, normalizeRuntimeMetrics, runtimeErrorMessage } from '@/lib/healthCheckView';
import type { RuntimeMetrics } from '@/lib/types';

const card = 'rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-900';

export function RuntimeObservation({ refreshTick = 0 }: { refreshTick?: number }) {
    const [data, setData] = useState<RuntimeMetrics | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const epoch = useRef(0);
    const load = useCallback(async () => {
        const current = ++epoch.current;
        setLoading(true);
        setError('');
        try {
            const result = await adminHealthCheckApi.runtimeMetrics();
            if (current !== epoch.current) return;
            if (!result.success) throw new Error(result.error?.message || '런타임 관측 조회에 실패했습니다.');
            setData(result.data);
        } catch (failure) {
            if (current === epoch.current) setError(runtimeErrorMessage(failure));
        } finally {
            if (current === epoch.current) setLoading(false);
        }
    }, []);
    useEffect(() => { void load(); return () => { epoch.current += 1; }; }, [load, refreshTick]);
    const view = normalizeRuntimeMetrics(data);
    const db = view?.dbPool;
    const exchange = view?.exchangeHealth;
    const ws = exchange?.webSocketConnected ?? exchange?.wsConnected;

    return <section id="runtime-observation" aria-labelledby="runtime-title" aria-busy={loading} className="space-y-3 text-sm text-slate-800 dark:text-slate-200">
        <div className="flex items-center justify-between gap-3">
            <h2 id="runtime-title" className="text-lg font-semibold">런타임 관측</h2>
            <button type="button" onClick={() => void load()} disabled={loading} className="rounded bg-slate-100 px-3 py-2 font-medium dark:bg-slate-800 disabled:cursor-wait">관측 새로고침</button>
        </div>
        {loading ? <p role="status">런타임 관측을 불러오는 중입니다.</p> : error ? <p role="alert" className="rounded bg-red-50 p-3 text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p> : !view || ![view.collectedAt, view.schedulerPool, view.schedulerPools && Object.keys(view.schedulerPools).length, view.schedulers?.length, view.dbPool, view.exchangeHealth, view.realtimeProtection && Object.keys(view.realtimeProtection).length].some(Boolean) ? <p>런타임 관측 데이터가 없습니다.</p> : <>
            <p className="text-xs">수집 시각: {formatObservationKst(view.collectedAt)} · 누락 항목은 관측 불가로 표시합니다.</p>
            <div className="grid gap-3 sm:grid-cols-2">
                {view.pools.map(({ name, metrics }) => <div key={name} className={card}>
                    <h3 className="font-semibold break-all">{name} ({name === 'taskScheduler' ? '기본 풀' : '5초 핵심 풀'})</h3>
                    <p>활성 {number(metrics?.activeCount)} / 풀 {number(metrics?.poolSize)} / 코어 {number(metrics?.corePoolSize)}</p>
                    <p>예약 대기 {number(metrics?.queuedTasks)}</p>
                </div>)}
                <div className={card}><h3 className="font-semibold">DB 커넥션 풀</h3><p>활성 {number(db?.activeConnections)} / 유휴 {number(db?.idleConnections)} / 전체 {number(db?.totalConnections)}</p><p>대기 {number(db?.threadsAwaitingConnection)} / 최대 {number(db?.maxPoolSize)}</p></div>
                <div className={card}><h3 className="font-semibold">거래소 헬스</h3><p>상태 {exchange?.status || '관측 불가'} / 지연 {number(exchange?.latencyMs, ' ms')}</p><p>WebSocket {ws == null ? '관측 불가' : ws ? '연결' : '연결 끊김'}</p></div>
                {['LIVE', 'DYNAMIC'].map(engine => {
                    const queue = view.realtimeProtection?.[engine];
                    return <div className={card} key={engine}><h3 className="font-semibold">{engine} 실시간 보호 큐</h3><p>대기 {number(queue?.pendingEvents)} / 거절 {number(queue?.rejected)}</p><p>초과 {number(queue?.overflow)} / 실패 {number(queue?.failures)}</p></div>;
                })}
            </div>
            <p className="text-xs">5초 핵심 작업 4종과 오류·지연 이력이 있는 작업. 미수집 작업은 관측 불가로 표시합니다.</p>
            <div className="overflow-x-auto rounded border border-slate-200 dark:border-slate-700">
                <table className="w-full text-left text-xs"><caption className="sr-only">스케줄러 작업 런타임 요약</caption>
                    <thead className="bg-slate-100 dark:bg-slate-800"><tr>{['작업 / 주기', '실행 / 오류 / 실행 중', '실행 시간 최근 / 최대', '지연 최근 / 최대', '최근 오류 / 시각'].map(label => <th key={label} scope="col" className="p-2 whitespace-nowrap">{label}</th>)}</tr></thead>
                    <tbody>{view.tasks.map(({ taskName, metrics: task }) => <tr key={taskName} className="border-t border-slate-200 dark:border-slate-700">
                        <th scope="row" className="p-2 font-medium break-all">{taskName}<span className="block font-normal">{task?.scheduleKind || '관측 불가'} · {number(task?.expectedIntervalMs ?? task?.configuredPeriodMs, ' ms')}</span></th>
                        <td className="p-2">{number(task?.runCount)} / {number(task?.errorCount)} / {number(task?.runningCount)}</td>
                        <td className="p-2">{number(task?.lastDurationMs, ' ms')} / {number(task?.maxDurationMs, ' ms')}</td>
                        <td className="p-2">{number(task?.lastIntervalLagMs, ' ms')} / {number(task?.maxIntervalLagMs, ' ms')}</td>
                        <td className="p-2 break-all">{task ? task.lastErrorType || '없음' : '관측 불가'}<span className="block">{task?.lastErrorAt || '—'}</span></td>
                    </tr>)}</tbody>
                </table>
            </div>
        </>}
    </section>;
}
