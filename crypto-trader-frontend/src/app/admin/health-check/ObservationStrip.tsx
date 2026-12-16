'use client';

import { useEffect, useState } from 'react';
import { adminHealthCheckApi } from '@/lib/api';
import { historyAxisState, runtimeAxisState, qualityAxisBadge } from '@/lib/healthCheckView';

const AXIS_LABELS = ['건전성 점검', '런타임 풀', '데이터 품질'] as const;

/** 건전성·런타임·데이터 품질 3축 요약 스트립을 읽기 전용으로 표시한다. */
export function ObservationStrip({ refreshTick = 0 }: { refreshTick?: number }) {
    const [states, setStates] = useState<import('@/lib/healthCheckView').ObservationAxisBadge[]>(Array.from({ length: 3 }, () => ({ label: 'Loading', tone: 'neutral' })));

    useEffect(() => {
        let active = true;
        const update = (index: number, value: import('@/lib/healthCheckView').ObservationAxisBadge) => {
            if (active) {
                setStates(previous => previous.map((item, idx) => (idx === index ? value : item)));
            }
        };

        void adminHealthCheckApi.history(1)
            .then(result => update(0, historyAxisState(result.data, result.success ? '' : 'error')))
            .catch(() => update(0, historyAxisState(null, 'error')));
        void adminHealthCheckApi.runtimeMetrics()
            .then(result => update(1, runtimeAxisState(result.data, result.success ? '' : 'error')))
            .catch(() => update(1, runtimeAxisState(null, 'error')));
        void adminHealthCheckApi.dataQuality()
            .then(result => update(2, qualityAxisBadge(result.data?.summary ?? null, result.success ? '' : 'error')))
            .catch(() => update(2, qualityAxisBadge(null, 'error')));

        return () => { active = false; };
    }, [refreshTick]);

    return (
        <div aria-label="3축 관측 요약" className="grid gap-2 sm:grid-cols-3">
            {states.map((state, index) => {
                const tone = state.tone === 'danger' ? 'bg-rose-50 text-rose-900 dark:bg-rose-950 dark:text-rose-200'
                    : state.tone === 'warn' ? 'bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-200'
                    : state.tone === 'ok' ? 'bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200'
                    : 'bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200';
                return (
                    <a aria-label={`${AXIS_LABELS[index]}: ${state.label}`} href={['#health-history', '#runtime-observation', '#data-quality-observation'][index]} key={AXIS_LABELS[index]} className={`rounded-lg p-3 text-sm font-medium ${tone}`}>
                        {AXIS_LABELS[index]} · {state.label}
                    </a>
                );
            })}
        </div>
    );
}
