'use client';

import { ExitReason } from '@/components/ExitReason';

/**
 * LIVE 상세의 기존 가격 차트 — 데이터 정의는 이전 화면 그대로다:
 * `GET /trading/sessions/{id}/chart` 의 candles(time=epoch ms, close)와 orders(filledAt 에 가장 가까운 캔들에 표시).
 * 바뀐 것: 밝은/어두운 테마 색, 체결 표시 의미(filledAt = 앱 체결 확인 시각) 안내, 누락 종가는 선을 끊는다(0 으로 그리지 않음).
 */
import { ComposedChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import type { SessionChartResponse, SessionChartOrder, ChartTooltipProps, ChartDotProps } from '@/lib/types';
import { fmtOrderQuantity } from '@/lib/utils';
import { num, toDate, fmtKstFull, fmtKstShort, fmtKrwValue } from '@/lib/sessionDetail/format';
import { useTheme } from '@/components/layout/ThemeProvider';

type Point = { time: number; close: number | null; buyOrder: SessionChartOrder | null; sellOrder: SessionChartOrder | null };

export function buildChartPoints(chart: SessionChartResponse): { points: Point[]; unplaced: number; badClose: number } {
  let badClose = 0;
  const points: Point[] = [];
  for (const c of chart.candles ?? []) {
    const t = num(c.time);
    if (!t.ok) continue;
    const close = num(c.close);
    if (!close.ok) badClose++;
    points.push({ time: t.v, close: close.ok ? close.v : null, buyOrder: null, sellOrder: null });
  }
  let unplaced = 0;
  if (points.length > 0) {
    for (const o of chart.orders ?? []) {
      const d = toDate(o.filledAt);
      if (!d) { unplaced++; continue; }
      const ms = d.getTime();
      let best = 0, bestDiff = Infinity;
      for (let i = 0; i < points.length; i++) {
        const diff = Math.abs(points[i].time - ms);
        if (diff < bestDiff) { bestDiff = diff; best = i; }
      }
      if (o.side === 'BUY') points[best].buyOrder = o; else points[best].sellOrder = o;
    }
  }
  return { points, unplaced, badClose };
}

function TooltipBody({ active, payload, label }: ChartTooltipProps<Point>) {
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload;
  const order = d?.buyOrder || d?.sellOrder;
  const isBuy = !!d?.buyOrder;
  const price = num(order?.price);
  return (
    <div className="min-w-[200px] rounded border border-slate-200 bg-white p-2.5 text-xs shadow-sm dark:border-slate-700 dark:bg-slate-900">
      <div className="text-slate-500">{fmtKstFull(label) ?? ''} KST · 캔들 시각</div>
      <div className="mt-0.5 font-medium text-slate-800 dark:text-slate-100">
        종가 {d?.close == null ? '미확인' : `${fmtKrwValue(d.close)}원`}
      </div>
      {order && (
        <div className="mt-2 space-y-0.5 border-t border-slate-200 pt-2 dark:border-slate-700">
          <div className={isBuy ? 'font-semibold text-emerald-700 dark:text-emerald-400' : 'font-semibold text-rose-700 dark:text-rose-400'}>
            {isBuy ? '매수 체결' : '매도 체결'} <span className="font-normal text-slate-500">(가장 가까운 캔들에 표시)</span>
          </div>
          <div className="text-slate-700 dark:text-slate-200">가격 {price.ok ? `${fmtKrwValue(price.v)}원` : '미확인'} · 수량 {fmtOrderQuantity(order)}</div>
          <div className="text-slate-500">앱 체결 확인 {fmtKstFull(order.filledAt) ?? '미확인'} KST</div>
          {order.signalReason && <div className="pt-1 leading-relaxed text-slate-500"><ExitReason reason={order.signalReason} /></div>}
        </div>
      )}
    </div>
  );
}

export function SessionPriceChart({ chart }: { chart: SessionChartResponse }) {
  const { theme } = useTheme();
  const dark = theme === 'dark';
  const { points, unplaced, badClose } = buildChartPoints(chart);
  if (points.length === 0) return <p className="py-3 text-sm text-slate-500">정상 응답 — 표시할 캔들 0건.</p>;

  const grid = dark ? '#1e293b' : '#e2e8f0';
  const axis = dark ? '#94a3b8' : '#64748b';
  const line = dark ? '#94a3b8' : '#475569';
  const H = 260;
  const needsScroll = points.length > 60;
  const width = needsScroll ? Math.min(4000, Math.max(800, points.length * 14)) : undefined;

  const inner = (w?: number) => (
    <ComposedChart width={w} height={H} data={points} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
      <CartesianGrid strokeDasharray="2 4" stroke={grid} />
      <XAxis dataKey="time" type="number" domain={['dataMin', 'dataMax']} scale="time"
        tickFormatter={t => fmtKstShort(t) ?? ''} tick={{ fontSize: 11, fill: axis }} tickCount={6} minTickGap={40} stroke={grid} />
      <YAxis domain={['auto', 'auto']} tickFormatter={v => Number(v).toLocaleString('ko-KR')} tick={{ fontSize: 11, fill: axis }} width={76} stroke={grid} />
      <Tooltip content={<TooltipBody />} />
      <Line type="monotone" dataKey="close" stroke={line} strokeWidth={1.25} connectNulls={false} isAnimationActive={false}
        activeDot={{ r: 4, stroke: line, fill: dark ? '#0f172a' : '#fff' }}
        dot={(p: ChartDotProps<Point>) => {
          const { cx, cy, payload } = p;
          if (!payload || cx == null || cy == null) return <g key={`e-${p.index}`} />;
          if (payload.buyOrder) return <path key={`b-${p.index}`} d={`M${cx},${cy - 7} L${cx + 6},${cy + 4} L${cx - 6},${cy + 4} Z`} fill="#059669" stroke={dark ? '#0f172a' : '#fff'} strokeWidth={1.5} />;
          if (payload.sellOrder) return <path key={`s-${p.index}`} d={`M${cx},${cy + 7} L${cx + 6},${cy - 4} L${cx - 6},${cy - 4} Z`} fill="#e11d48" stroke={dark ? '#0f172a' : '#fff'} strokeWidth={1.5} />;
          return <g key={`e-${p.index}`} />;
        }} />
    </ComposedChart>
  );

  return (
    <div>
      <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
        종가 선 · ▲매수 ▼매도 체결(앱 체결 확인 시각 기준, 가장 가까운 캔들에 표시){needsScroll && ' · 좌우 스크롤'}
        {unplaced > 0 && ` · 체결 시각 없는 주문 ${unplaced}건 미표시`}
        {badClose > 0 && ` · 종가 누락 ${badClose}건(선 끊김)`}
      </p>
      {needsScroll ? (
        <div className="overflow-x-auto"><div style={{ width }}>{inner(width)}</div></div>
      ) : (
        <div style={{ height: H }}><ResponsiveContainer width="100%" height="100%">{inner()}</ResponsiveContainer></div>
      )}
    </div>
  );
}
