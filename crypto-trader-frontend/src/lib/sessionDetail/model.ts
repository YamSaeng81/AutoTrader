/**
 * 세션 상세의 상태 어휘 — LIVE·DYNAMIC 공용. 알려지지 않은 값은 정상값으로 접지 않고 '불명' 으로 남긴다.
 */
import { num, str, type Num } from './format';

export type BadgeTone = 'neutral' | 'info' | 'ok' | 'warn' | 'danger';

export function sessionStatusView(raw: unknown): { label: string; tone: BadgeTone; known: boolean } {
  switch (raw) {
    case 'CREATED': return { label: '대기(생성됨)', tone: 'neutral', known: true };
    case 'RUNNING': return { label: '운영 중', tone: 'ok', known: true };
    case 'STOPPED': return { label: '정지', tone: 'neutral', known: true };
    case 'EMERGENCY_STOPPED': return { label: '비상 정지', tone: 'danger', known: true };
    // soft-delete(서버 status=DELETED): 행·주문·포지션 링크는 보존된다. 제어 대상이 아닌 종료 이력이다.
    case 'DELETED': return { label: '삭제됨(기록 보존)', tone: 'neutral', known: true };
    default: return { label: `상태 불명${str(raw) ? `: ${raw}` : ''}`, tone: 'warn', known: false };
  }
}

/** 자금 모드 — 세션 유형(LIVE/DYNAMIC)과 별개. 값이 없으면 REAL 로 채우지 않는다. */
export function fundModeView(raw: unknown): { label: string; tone: BadgeTone; mode: 'REAL' | 'PAPER' | null } {
  if (raw === 'REAL') return { label: 'REAL 실자금', tone: 'danger', mode: 'REAL' };
  if (raw === 'PAPER') return { label: 'PAPER 모의', tone: 'info', mode: 'PAPER' };
  return { label: '자금 모드 미확인', tone: 'warn', mode: null };
}

export type PosGroup = 'current' | 'closed' | 'unknown';

/** OPEN/CLOSING → 현재 보유, CLOSED → 이력(양수 size 는 과거 수량), 그 외 → 불명. */
export function positionGroup(status: unknown): PosGroup {
  if (status === 'OPEN' || status === 'CLOSING') return 'current';
  if (status === 'CLOSED') return 'closed';
  return 'unknown';
}

/**
 * 종료된 DYNAMIC 세션의 '과거 포지션 참조' 판정 — 세션 포인터(currentPositionId/currentPosition)가 남아 있어도
 * 아래가 **모두** 참일 때만 현재 보유가 아니라 마지막 포지션 참조로 구분한다. 하나라도 어긋나면 null(종전대로 '현재 미확인').
 *
 * 근거: backend DynamicTradingService.stopSession 은 REAL 보유를 비동기 청산하고 포인터를 비운다고 보장하지 않는다
 * (정상 매도의 transitionToScanning 만 비운다). 그래서 포인터 자체는 '현재' 를 뜻하지 않을 수 있고, 판정은 포인터가 가리키는
 * 행의 실제 status(이력 목록·세션 응답 currentPosition.status)로만 한다. 누락·실패·오래된 자료·불일치 ID 를 보유 0 으로 바꾸지 않는다.
 *
 *  ① 세션 STOPPED/EMERGENCY_STOPPED  ② 세션·보유 이력 모두 신선한 정상 응답
 *  ③ 포인터 ID 가 양의 정수이고, currentPosition 이 있으면 그 id 와 같다
 *  ④ 이력 목록에 그 ID 행이 정확히 1개, status=CLOSED  ⑤ currentPosition 이 있으면 그 status 도 CLOSED
 *  ⑥ 이력에 OPEN/CLOSING·상태 불명 행 0건
 */
export function closedPointerReference(a: {
  status: unknown; sessionFresh: boolean; historyFresh: boolean; pointerId: unknown; cur: Record<string, unknown> | null;
  history: Record<string, unknown>[] | undefined;
}): { id: number } | null {
  if (a.status !== 'STOPPED' && a.status !== 'EMERGENCY_STOPPED') return null;
  if (!a.sessionFresh || !a.historyFresh || !a.history) return null;
  const ids = [a.pointerId, a.cur ? a.cur.id : undefined].filter(v => v !== undefined && v !== null);
  if (ids.length === 0) return null;
  const id = ids[0];
  if (typeof id !== 'number' || !Number.isInteger(id) || id <= 0 || ids.some(v => v !== id)) return null;
  if (a.cur && a.cur.status !== 'CLOSED') return null;
  const rows = a.history.filter(p => p.id === id);
  if (rows.length !== 1 || rows[0].status !== 'CLOSED') return null;
  if (a.history.some(p => positionGroup(p.status) !== 'closed')) return null;
  return { id };
}

export function positionStatusView(status: unknown, row?: Record<string, unknown>): { label: string; tone: BadgeTone } {
  if (status === 'OPEN') return { label: '보유 중', tone: 'info' };
  if (status === 'CLOSING') return { label: '청산 진행 중', tone: 'warn' };
  if (status === 'CLOSED') {
    switch (row ? closedTradeKind(row) : 'traded') {
      case 'no-trade': return { label: '무거래(예약 거절·주문 0)', tone: 'neutral' };
      case 'zero-with-source': return { label: '청산됨 · 기록 수량 0', tone: 'neutral' };
      case 'unverified': return { label: '거래 여부 미확인 · 기록 수량 0', tone: 'warn' };
      default: return { label: '청산됨', tone: 'neutral' };
    }
  }
  return { label: `불명${str(status) ? `: ${status}` : ''}`, tone: 'warn' };
}

/**
 * CLOSED 행의 거래 원천 분류.
 * 🔴 수량 0 은 '기록 수량 0' 일 뿐 무거래의 증거가 아니다(실제 매도 경로는 CLOSED 에도 과거 수량을 남기기도, 0 으로 두기도 한다).
 *   - no-trade: backend 무거래 확정 규칙(OrderRepository.CONFIRMED_NO_TRADE)과 같은 근거 — exitReason=ENTRY_REJECTED · 수량 0 · 주문 0건(orderCount=0).
 *   - zero-with-source: 수량은 0/누락이지만 주문·체결·실현값 원천이 응답에 있음 → 값을 숨기지 않는다.
 *   - unverified: 근거 부족 → '거래 여부 미확인'. 값은 있는 그대로(누락이면 미확인) 보인다.
 *   - traded: 양수 기록 수량.
 */
export type ClosedKind = 'traded' | 'zero-with-source' | 'no-trade' | 'unverified';
export function closedTradeKind(p: Record<string, unknown>): ClosedKind {
  const size = num(p.size);
  if (size.ok && size.v > 0) return 'traded';
  const orders = num(p.orderCount);
  if (size.ok && size.v === 0 && p.exitReason === 'ENTRY_REJECTED' && orders.ok && orders.v === 0) return 'no-trade';
  const hasSource = (orders.ok && orders.v > 0) || p.exitPrice != null || p.realizedPnl != null || p.sellAt != null || p.buyAt != null;
  return hasSource ? 'zero-with-source' : 'unverified';
}

const ORDER_STATE: Record<string, { label: string; tone: BadgeTone; open: boolean }> = {
  PENDING: { label: '접수 대기', tone: 'warn', open: true },
  SUBMITTED: { label: '거래소 제출', tone: 'warn', open: true },
  PARTIAL_FILLED: { label: '부분 체결', tone: 'warn', open: true },
  FILLED: { label: '체결', tone: 'ok', open: false },
  CANCELLED: { label: '취소', tone: 'neutral', open: false },
  FAILED: { label: '실패', tone: 'danger', open: false },
  UNKNOWN: { label: '상태 미확정', tone: 'danger', open: true },
};

/** 주문 상태. 모르는 상태는 '미결로 간주' — 끝난 주문으로 접지 않는다. */
export function orderStateView(raw: unknown): { label: string; tone: BadgeTone; open: boolean } {
  if (typeof raw === 'string' && ORDER_STATE[raw]) return ORDER_STATE[raw];
  return { label: `불명${str(raw) ? `: ${raw}` : ''}`, tone: 'danger', open: true };
}

/**
 * 판단 로그 한 건의 '실행 결과' — 신호와 주문 승인·체결은 다르다.
 * wasExecuted 는 "주문을 냈는가" 이지 체결 확정이 아니다.
 */
export function decisionView(log: { signal?: unknown; wasExecuted?: unknown; blockedReason?: unknown }): { label: string; tone: BadgeTone } {
  const sig = log.signal;
  if (sig === 'HOLD') return { label: '관망(HOLD) — 주문 대상 아님', tone: 'neutral' };
  if (sig !== 'BUY' && sig !== 'SELL') return { label: `신호 불명${str(sig) ? `: ${sig}` : ''}`, tone: 'warn' };
  if (log.wasExecuted === true) return { label: '주문 진행(체결은 주문 탭 확인)', tone: 'ok' };
  if (log.wasExecuted === false) {
    const why = str(log.blockedReason);
    return why ? { label: `차단: ${why}`, tone: 'warn' } : { label: '미실행 — 사유 기록 없음', tone: 'warn' };
  }
  return { label: '실행 여부 미기록', tone: 'warn' };
}

export function signalTone(sig: unknown): BadgeTone {
  return sig === 'BUY' ? 'ok' : sig === 'SELL' ? 'danger' : sig === 'HOLD' ? 'neutral' : 'warn';
}

/** 숫자 원값 합계 — 누락/오류 건수는 따로 센다(0 으로 합치지 않는다). */
export function sumNums(values: unknown[]): { sum: number; okCount: number; badCount: number } {
  let sum = 0, okCount = 0, badCount = 0;
  for (const raw of values) {
    const n = num(raw);
    if (n.ok) { sum += n.v; okCount++; } else badCount++;
  }
  return { sum, okCount, badCount };
}

/** 비율 원값(0.8 또는 80) → % 숫자. 0~1 은 비율로, 1 초과는 이미 % 로 본다(backend normalizeRatio 와 같은 규칙). */
export function ratioToPct(raw: unknown): Num {
  const n = num(raw);
  if (!n.ok) return n;
  return { ok: true, v: n.v <= 1 ? n.v * 100 : n.v, raw };
}

/** DYNAMIC 세션 단계(scanState) — 상세·목록 공용. 운영 중이 아니면 단계 없음, 모르는 값은 불명. */
export function scanStateView(raw: unknown, running: boolean): { label: string; tone: BadgeTone } {
  if (raw === 'SCANNING') return { label: '스캔 단계', tone: 'info' };
  if (raw === 'POSITION_MONITORING') return { label: '보유 감시 단계', tone: 'warn' };
  if (raw == null && !running) return { label: '단계 없음(미운영)', tone: 'neutral' };
  return { label: `단계 불명${str(raw) ? `: ${raw}` : ''}`, tone: 'warn' };
}

/** 감시목록 원문(watchlistJson) — null 은 미수신(0종목과 다름), 형식 오류는 해석하지 않는다. */
export type Watch = { state: 'ok'; coins: string[] } | { state: 'missing' } | { state: 'invalid' };
export function parseWatchlist(raw: unknown): Watch {
  if (raw == null || raw === '') return { state: 'missing' };
  if (typeof raw !== 'string') return { state: 'invalid' };
  try {
    const v: unknown = JSON.parse(raw);
    return Array.isArray(v) && v.every(x => typeof x === 'string') ? { state: 'ok', coins: v as string[] } : { state: 'invalid' };
  } catch { return { state: 'invalid' }; }
}

/** 세션 상태 묶음 — 목록 필터용. 알려지지 않은 상태는 'unknown' 으로 따로 둔다(정지·운영·종료로 접지 않음). */
export type StatusGroup = 'running' | 'created' | 'stopped' | 'deleted' | 'unknown';
export function statusGroup(raw: unknown): StatusGroup {
  if (raw === 'RUNNING') return 'running';
  if (raw === 'CREATED') return 'created';
  if (raw === 'STOPPED' || raw === 'EMERGENCY_STOPPED') return 'stopped';
  if (raw === 'DELETED') return 'deleted';
  return 'unknown';
}

/** 목록 단계 — 운용 중 / 시작 전 / 종료 이력 / 상태 불명. 종료 이력 = 정지·비상정지·삭제됨(기록 보존). */
export type Lifecycle = 'running' | 'created' | 'ended' | 'unknown';
export function lifecycleOf(raw: unknown): Lifecycle {
  const g = statusGroup(raw);
  return g === 'stopped' || g === 'deleted' ? 'ended' : g;
}

/**
 * 삭제 보호(2026-12-01) — 화면 표시용. 서버(SessionDeletionGuard)가 같은 규칙을 강제하고, 화면은 이유를 미리 보여 줄 뿐이다.
 * LIVE/DYNAMIC: 확인된 PAPER 이고 시작 전·종료 상태일 때만 삭제 버튼을 쓸 수 있다. REAL·모드 미확인은 원장 보존으로 막는다.
 * (잔여 포지션·주문·정산·정리 대기는 화면이 모른다 — 서버가 거절한다.)
 */
export function sessionDeleteBlock(mode: unknown, status: unknown): string | null {
  if (mode === 'REAL') return '삭제 불가 — REAL 실자금 세션은 원장 보존 대상';
  if (mode !== 'PAPER') return '삭제 불가 — 자금 모드 미확인(실자금일 수 있음)';
  if (status !== 'CREATED' && status !== 'STOPPED' && status !== 'EMERGENCY_STOPPED') return '삭제 불가 — 시작 전·종료 상태가 아님';
  return null;
}

/** 보존 대상 모의 세션(paper_trading 522~587) — 단건·다건 삭제 불가. 다른 종류의 세션 번호에는 쓰지 않는다. */
export const PROTECTED_PAPER_MIN = 522;
export const PROTECTED_PAPER_MAX = 587;
export function isProtectedPaper(id: unknown): boolean {
  return typeof id === 'number' && Number.isInteger(id) && id >= PROTECTED_PAPER_MIN && id <= PROTECTED_PAPER_MAX;
}
