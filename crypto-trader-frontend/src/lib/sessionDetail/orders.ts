/**
 * 세션 주문 읽기 계약(backend 12af16c0 OrderView) — LIVE·DYNAMIC 공용 판정.
 *
 * 🔴 응답 범위 검사: 행의 sessionKind/sessionId 와 (DYNAMIC) 봉투의 sessionKind/sessionId/tradingMode/page/sort 가
 *    선택한 세션·요청과 맞지 않으면 자료로 쓰지 않는다(ApiFailure 'scope'). 이전 세션·다른 페이지의 자료를 현재 값으로 쓰지 않는다.
 * 🔴 주문 행의 존재는 체결 완료가 아니다 — 상태·체결 수량·정산 표시를 따로 읽는다.
 * 🔴 실패 원문·거래소 주문번호 전체값은 계약상 오지 않는다. 다른 API(전역 주문·주문 상세)에서 다시 가져오지 않는다.
 */
import type { DynamicOrderPage, PageResponse, SessionOrderView } from '@/lib/types';
import { num, str } from './format';
import { ApiFailure, isObj } from './query';
import type { BadgeTone } from './model';

export const ORDER_SORTS = [
  { v: 'createdAt,desc', label: '생성 최신순' },
  { v: 'createdAt,asc', label: '생성 오래된순' },
  { v: 'id,desc', label: '주문 ID 큰 순' },
  { v: 'id,asc', label: '주문 ID 작은 순' },
] as const;
export type OrderSort = (typeof ORDER_SORTS)[number]['v'];
export const ORDER_PAGE_SIZE = 20;

/** DYNAMIC 자금 모드 → 주문 조회 범위(session_kind). 모르면 null — 조회하지 않는다. */
export const dynamicOrderKind = (mode: 'REAL' | 'PAPER' | null) => (mode === 'REAL' ? 'DYNAMIC' : mode === 'PAPER' ? 'DYN_PAPER' : null);

const scope = (code: string) => new ApiFailure('scope', code);

function checkRows(rows: unknown[], kind: string, sid: number) {
  for (const r of rows) {
    if (!isObj(r) || typeof r.id !== 'number') throw new ApiFailure('shape', 'SHAPE');
    if (r.sessionKind !== kind || r.sessionId !== sid) throw scope('ROW_SESSION_MISMATCH');
  }
}

/** LIVE GET /trading/sessions/{id}/orders — Page<OrderView>. 행 범위(LIVE, sid)·요청 페이지 번호를 확인한다. */
export function checkLivePage(d: unknown, sid: number, page: number): PageResponse<SessionOrderView> {
  if (!isObj(d) || !Array.isArray(d.content)) throw new ApiFailure('shape', 'SHAPE');
  if (typeof d.number === 'number' && d.number !== page) throw scope('PAGE_MISMATCH');
  checkRows(d.content, 'LIVE', sid);
  return d as unknown as PageResponse<SessionOrderView>;
}

/** DYNAMIC GET /dynamic-sessions/{id}/orders — 봉투의 세션 종류·ID·모드·페이지·정렬과 행 범위를 확인한다. */
export function checkDynamicPage(d: unknown, want: { sid: number; kind: string; mode: string; page: number; sort: string }): DynamicOrderPage {
  if (!isObj(d) || !Array.isArray(d.content) || !isObj(d.page)) throw new ApiFailure('shape', 'SHAPE');
  if (d.sessionId !== want.sid) throw scope('SESSION_ID_MISMATCH');
  if (d.sessionKind !== want.kind) throw scope('SESSION_KIND_MISMATCH');
  if (d.tradingMode !== want.mode) throw scope('TRADING_MODE_MISMATCH');
  if (d.page.number !== want.page) throw scope('PAGE_MISMATCH');
  if (d.sort !== want.sort) throw scope('SORT_MISMATCH');
  checkRows(d.content, want.kind, want.sid);
  return d as unknown as DynamicOrderPage;
}

/** 주문 행의 상태 보조 표시 — 상태값 자체는 orderStateView. 취소·실패인데 체결 수량이 있으면 일부 체결을 숨기지 않는다. */
export function partialFillNote(o: Pick<SessionOrderView, 'state' | 'filledQuantity'>): string | null {
  const f = num(o.filledQuantity);
  if (o.state === 'PARTIAL_FILLED') return '일부만 체결 — 잔량 진행 중';
  if ((o.state === 'CANCELLED' || o.state === 'FAILED') && f.ok && f.v > 0) return '취소/실패 전 일부 체결';
  if (o.state === 'FILLED' && !f.ok) return '체결 상태지만 체결 수량 미기록';
  return null;
}

/** 실패 표시 — 코드가 있으면 코드, 없고 원문만 있었으면 '실패 원문 비공개'. 원문은 계약상 오지 않는다. */
export function failureView(o: Pick<SessionOrderView, 'failureCode' | 'hasFailedReason'>): string | null {
  const code = str(o.failureCode);
  if (code) return `실패 코드 ${code}`;
  if (o.hasFailedReason === true) return '실패 원문 비공개';
  return null;
}

/** 거래소 제출 식별값 — 존재 여부와 마스킹 꼬리만. */
export function exchangeIdView(o: Pick<SessionOrderView, 'hasExchangeOrderId' | 'exchangeOrderIdTail'>): { label: string; tail: string | null; tone: BadgeTone } {
  if (o.hasExchangeOrderId === true) return { label: '제출 식별값 있음', tail: str(o.exchangeOrderIdTail), tone: 'neutral' };
  if (o.hasExchangeOrderId === false) return { label: '식별값 없음', tail: null, tone: 'neutral' };
  return { label: '식별값 여부 미확인', tail: null, tone: 'warn' };
}

/**
 * 정산 표시. 🔴 settlementFinal=false 는 '확정 표시 없음'(정산 서비스가 표시를 세우지 않는 경로가 있다) — 미정산 확정 아님.
 * 정정: 거래소 보고값(reported_*)과 장부 반영값(applied_*)이 둘 다 있고 다르면 '보고·반영 차이' — 어느 쪽이 맞는지 화면이 정하지 않는다.
 */
export function settlementView(o: SessionOrderView): { label: string; tone: BadgeTone; notes: string[] } {
  const notes: string[] = [];
  const diff = (a: unknown, b: unknown) => { const x = num(a), y = num(b); return x.ok && y.ok && Math.abs(x.v - y.v) > 1e-9; };
  if (diff(o.reportedExecutedFunds, o.appliedExecutedFunds)) notes.push('체결대금 보고·반영 차이');
  if (diff(o.reportedPaidFee, o.appliedPaidFee)) notes.push('수수료 보고·반영 차이');
  if (o.feeSource === 'ESTIMATED') notes.push('수수료 추정값');
  if (str(o.fillPriceSource)) notes.push(`가정 체결가 원천 ${String(o.fillPriceSource)}`);
  if (o.fillAccountingPending === true) return { label: '정산 대기', tone: 'warn', notes };
  if (o.settlementFinal === true) return { label: notes.some(n => n.includes('차이')) ? '정산 확정 · 정정 기록' : '정산 확정', tone: notes.some(n => n.includes('차이')) ? 'warn' : 'ok', notes };
  if (o.settlementFinal === false) return { label: '확정 표시 없음', tone: 'neutral', notes };
  return { label: '정산 표시 미확인', tone: 'warn', notes };
}
