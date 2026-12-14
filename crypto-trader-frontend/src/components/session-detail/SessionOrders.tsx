'use client';

import { ExitReason } from '@/components/ExitReason';

/**
 * 세션 주문 표·페이지 — LIVE·DYNAMIC 공용(backend 12af16c0 OrderView 계약).
 * 🔴 주문 행은 체결 완료가 아니다. 실패 원문·거래소 주문번호 전체값은 계약상 없으며, 다른 API 로 다시 가져오지 않는다.
 * 페이지·정렬 변경은 화면 상태만 바꾸고 GET 만 보낸다. 새 페이지 자료가 올 때까지 이전 페이지 행을 보여 주지 않는다(조회 키 분리).
 */
import type { SessionOrderView } from '@/lib/types';
import { fmtOrderQuantity } from '@/lib/utils';
import { num, str } from '@/lib/sessionDetail/format';
import { orderStateView } from '@/lib/sessionDetail/model';
import { ORDER_SORTS, type OrderSort, partialFillNote, failureView, exchangeIdView, settlementView } from '@/lib/sessionDetail/orders';
import { Badge, Val, Time, Unknown, DataTable, type Col } from './ui';

export type OrderPageData = { rows: SessionOrderView[]; total: unknown; totalPages: unknown; page: number; asOf?: unknown };

const sideBadge = (side: unknown) => (
  <Badge tone={side === 'BUY' ? 'ok' : side === 'SELL' ? 'danger' : 'warn'}>
    {side === 'BUY' ? '매수' : side === 'SELL' ? '매도' : `불명${str(side) ? ` ${String(side)}` : ''}`}
  </Badge>
);

export function OrderTable({ rows, compact, empty = '정상 응답 — 주문 0건.' }: { rows: SessionOrderView[]; compact?: boolean; empty?: string }) {
  const cols: Col<SessionOrderView>[] = [
    { key: 't', head: '주문 생성', cell: o => <Time raw={o.createdAt} meaning="주문 행 created_at" /> },
    { key: 'd', head: '방향', cell: o => sideBadge(o.side) },
    {
      key: 's', head: '상태', cell: o => {
        const v = orderStateView(o.state); const p = partialFillNote(o);
        return <span className="flex flex-col items-start gap-0.5"><Badge tone={v.tone}>{v.label}</Badge>{p && <span className="text-xs text-amber-800 dark:text-amber-300">{p}</span>}</span>;
      },
    },
    { key: 'p', head: '가격', align: 'right', cell: o => (o.price == null ? <span className="text-slate-500">시장가·미확정</span> : <Val raw={o.price} />) },
    { key: 'q', head: '요청', align: 'right', mobileHide: compact, cell: o => (num(o.quantity).ok ? <span className="tabular-nums">{fmtOrderQuantity(o as unknown as Parameters<typeof fmtOrderQuantity>[0])}</span> : <Unknown n={num(o.quantity)} />) },
    { key: 'f', head: '체결 수량', align: 'right', cell: o => <Val raw={o.filledQuantity} kind="qty" /> },
    { key: 'a', head: '앱 체결 확인', cell: o => (o.filledAt ? <Time raw={o.filledAt} meaning="filled_at — 앱이 체결을 확인한 시각(거래소 체결 시각 아님)" /> : <span className="text-slate-500">—</span>) },
    ...(compact ? [] : [
      {
        key: 'r', head: '사유·실패', className: 'max-w-xs', cell: (o: SessionOrderView) => {
          const f = failureView(o);
          return (
            <span className="text-slate-600 dark:text-slate-300">
              <ExitReason reason={str(o.signalReason)} />
              {f && <span className="block text-rose-700 dark:text-rose-400">{f}</span>}
              {str(o.unknownReason) && <span className="block text-amber-800 dark:text-amber-300">불명 근거 {String(o.unknownReason)}</span>}
            </span>
          );
        },
      },
      {
        key: 'x', head: '거래소 제출', mobileHide: true, cell: (o: SessionOrderView) => {
          const v = exchangeIdView(o);
          return <span className="text-xs"><span className={v.tone === 'warn' ? 'text-amber-800 dark:text-amber-300' : 'text-slate-600 dark:text-slate-300'}>{v.label}</span>{v.tail && <span className="ml-1 font-mono text-slate-500" title="끝 6자리만 표시(전체값 비공개)">{v.tail}</span>}</span>;
        },
      },
      { key: 'm', head: '반영 대금·수수료', align: 'right', mobileHide: true, cell: (o: SessionOrderView) => <span className="text-xs"><Val raw={o.appliedExecutedFunds} /><br /><Val raw={o.appliedPaidFee} /></span> },
      {
        key: 'z', head: '정산', cell: (o: SessionOrderView) => {
          const v = settlementView(o);
          return <span className="flex flex-col items-start gap-0.5"><Badge tone={v.tone}>{v.label}</Badge>{v.notes.map(n => <span key={n} className="text-xs text-slate-500">{n}</span>)}</span>;
        },
      },
    ] as Col<SessionOrderView>[]),
  ];
  return <DataTable rows={rows} cols={cols} rowKey={o => String(o.id)} caption="주문" empty={empty} />;
}

/** 정렬·이전/다음. 총 페이지를 모르면 다음 버튼은 막지 않되 빈 페이지는 '이 페이지 0건' 으로 표시한다. */
export function OrderPager({ page, totalPages, sort, onPage, onSort, label }: {
  page: number; totalPages: unknown; sort: OrderSort; onPage: (p: number) => void; onSort: (s: OrderSort) => void; label: string;
}) {
  const tp = num(totalPages);
  const last = tp.ok ? Math.max(0, tp.v - 1) : null;
  const btn = 'rounded border border-slate-300 px-2 py-1 text-xs outline-none hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-sky-500 disabled:opacity-40 dark:border-slate-700 dark:hover:bg-slate-800';
  return (
    <div role="group" aria-label={`${label} 페이지`} className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
      <label className="flex items-center gap-1">정렬
        <select value={sort} onChange={e => onSort(e.target.value as OrderSort)}
          className="rounded border border-slate-300 bg-white px-1.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-900">
          {ORDER_SORTS.map(s => <option key={s.v} value={s.v}>{s.label}</option>)}
        </select>
      </label>
      <button type="button" className={btn} disabled={page <= 0} onClick={() => onPage(page - 1)}>이전</button>
      <span className="tabular-nums">{page + 1} / {tp.ok ? Math.max(1, tp.v) : '?'} 쪽</span>
      <button type="button" className={btn} disabled={last !== null && page >= last} onClick={() => onPage(page + 1)}>다음</button>
    </div>
  );
}
