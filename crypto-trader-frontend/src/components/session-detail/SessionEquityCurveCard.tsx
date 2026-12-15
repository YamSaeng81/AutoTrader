'use client';

import { useId, useMemo, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { sessionEquitySnapshotApi } from '@/lib/api';
import {
  classifySessionEquityError, formatEquityKst, getSessionEquityQuery,
  isProtectedPaperSession, normalizeSessionEquityCurve, type SessionEquityQuery,
} from '@/lib/sessionEquityCurve';
import type { SessionEquitySnapshot } from '@/lib/types';

interface CardProps {
  detailKind: 'LIVE' | 'DYNAMIC' | 'PAPER';
  sessionId: number;
  fundMode?: string | null;
}

const muted = 'text-[#475569] dark:text-[#cbd5e1]';
const chartColors = '[--equity-axis:#475569] [--equity-line:#1d4ed8] dark:[--equity-axis:#cbd5e1] dark:[--equity-line:#93c5fd]';
const money = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 2 });
const compactMoney = new Intl.NumberFormat('ko-KR', { notation: 'compact', maximumFractionDigits: 1 });

function krw(value: number | null) {
  return value === null ? '미판정' : `${money.format(value)}원`;
}

function Card({ children }: { children: ReactNode }) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} className="min-w-0 rounded-2xl border border-slate-200 bg-white p-4 text-[#0f172a] dark:border-slate-700 dark:bg-[#0f172a] dark:text-[#f1f5f9] sm:p-6">
      <h2 id={heading} className="text-base font-semibold">세션 순자산 추이</h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Note({ children }: { children: ReactNode }) {
  return <p role="status" className={`text-sm ${muted}`}>{children}</p>;
}

export function SessionEquityCurveCard({ detailKind, sessionId, fundMode }: CardProps) {
  if (isProtectedPaperSession(detailKind, sessionId)) {
    return <Card><Note>보호 세션(522~587)은 평가 시점까지 순자산 스냅숏을 수집·표시하지 않습니다.</Note></Card>;
  }

  const target = getSessionEquityQuery(detailKind, sessionId, fundMode);
  if (!target) return null;

  return <Card><EquityCurve target={target} /></Card>;
}

function EquityCurve({ target }: { target: SessionEquityQuery }) {
  const { kind, sessionId, granularity } = target;
  const query = useQuery({
    queryKey: ['session-equity-snapshots', kind, sessionId, granularity],
    queryFn: async ({ signal }) => {
      const response = await sessionEquitySnapshotApi.get(kind, sessionId, granularity, signal);
      const series = response.data;
      if (!response.success || !series || series.sessionKind !== kind ||
          series.sessionId !== sessionId || series.granularity !== granularity) {
        throw new Error('세션 순자산 스냅숏 응답이 유효하지 않습니다.');
      }
      return series;
    },
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const series = query.data;
  const curve = useMemo(() => series && normalizeSessionEquityCurve(series.items), [series]);

  if (query.isError) {
    const state = classifySessionEquityError(isAxiosError(query.error) ? query.error.response?.status : undefined);
    if (state === 'unavailable') return <Note>서버 업데이트 후 세션별 순자산 추이가 표시됩니다.</Note>;
    if (state === 'protected') return <Note>보호 세션은 순자산 스냅숏을 수집·표시하지 않습니다.</Note>;
    return (
      <div className="flex flex-wrap items-center gap-3">
        <Note>순자산 스냅숏을 불러오지 못했습니다.</Note>
        <button
          type="button"
          className="rounded-md border border-current px-3 py-1.5 text-sm font-semibold text-[#1d4ed8] focus-visible:outline-2 focus-visible:outline-offset-2 dark:text-[#93c5fd]"
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          {query.isFetching ? '조회 중…' : '재시도'}
        </button>
      </div>
    );
  }
  if (!curve || !series) return <Note>순자산 스냅숏을 불러오는 중입니다.</Note>;
  if (series.count === 0 || curve.points.length === 0) {
    return <Note>아직 수집된 순자산 스냅숏이 없습니다.</Note>;
  }

  const realFunds = kind === 'LIVE' || kind === 'DYNAMIC';
  return (
    <>
      <p className={`text-sm ${muted}`}>판정 완료 {curve.judgedCount}건 · 미판정 {curve.unjudgedCount}건</p>
      {curve.judgedCount > 0 && (
        <>
          <div className={`mt-3 h-56 min-w-0 sm:h-64 ${chartColors}`}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={curve.points} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--equity-axis)" strokeOpacity={0.25} />
                <XAxis
                  dataKey="timestamp" type="number" scale="time" domain={['dataMin', 'dataMax']}
                  tickFormatter={formatEquityKst} minTickGap={36} tickCount={4}
                  stroke="var(--equity-axis)" tick={{ fontSize: 11 }}
                />
                <YAxis
                  width={65} domain={['auto', 'auto']} tickFormatter={value => compactMoney.format(value)}
                  stroke="var(--equity-axis)" tick={{ fontSize: 11 }}
                />
                <Tooltip
                  filterNull={false}
                  content={({ active, payload }) => {
                    const point: SessionEquitySnapshot | undefined = payload?.[0]?.payload;
                    if (!active || !point) return null;
                    return (
                      <div className="rounded-lg border border-slate-400 bg-white p-2 text-xs text-[#0f172a] shadow-sm dark:bg-[#0f172a] dark:text-[#f1f5f9]">
                        <p>{formatEquityKst(point.takenAt)} KST</p>
                        <p className="font-semibold">순자산 {krw(point.equityKrw)}</p>
                      </div>
                    );
                  }}
                />
                <Line
                  name="순자산 (원)" type="linear" dataKey="equityKrw" connectNulls={false}
                  stroke="var(--equity-line)" strokeWidth={2} dot={{ r: 2, strokeWidth: 1 }}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className={`text-right text-xs ${muted}`}>시간 KST · 단위 원</p>
        </>
      )}
      {curve.latestJudged ? <LatestSnapshot point={curve.latestJudged} realFunds={realFunds} /> :
        <Note>판정 완료된 순자산 스냅숏이 없습니다.</Note>}
    </>
  );
}

function LatestSnapshot({ point, realFunds }: { point: SessionEquitySnapshot; realFunds: boolean }) {
  const rows = [
    ['순자산', krw(point.equityKrw)],
    ['가용 현금', krw(point.availableKrw)],
    ['보유 평가액', krw(point.holdingsMarkKrw)],
    ['열린 / 청산대기 포지션', `${point.openPositions}개 / ${point.closingPositions}개`],
  ];
  if (realFunds && point.openBuyCommitKrw > 0) {
    rows.push(['미체결 매수 예약액', krw(point.openBuyCommitKrw)]);
  }
  return (
    <div className="mt-4">
      <h3 className={`text-sm ${muted}`}>최근 판정 · {formatEquityKst(point.takenAt)} KST</h3>
      <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        {rows.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className={`text-xs ${muted}`}>{label}</dt>
            <dd className="break-words text-sm font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
