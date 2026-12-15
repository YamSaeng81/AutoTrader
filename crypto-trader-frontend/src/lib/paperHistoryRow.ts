// 모의 이력 행 판정 (2026-12-01, 검토 review-paper-history-ui-20261201 F1~F3).
//
// 표·카드·체크박스·전체 선택·버튼·클릭 직전 검사가 모두 이 한 함수의 결과만 쓴다.
// - STOPPED 만 확인된 정지 상태다. RUNNING 은 실행 중, 그 밖의 값(PAUSED·UNKNOWN·null·누락)은 '상태 미확인: 원값'.
// - 청산 대기 판정은 목록 응답 계약(PaperTradingController.putValuation)을 따른다: pendingCloseCount(정수)와
//   valuationStatus(아래 두 문구 중 하나)가 항상 함께 온다. 누락·형식 오류·서로 어긋남은 '청산 상태 미확인'.
// - 삭제 요청 대상 = 정지 확인 + 청산 대기 0 확인(두 필드 일치) + 보존 대상(522~587) 아님 + 정수 id.
//   이것은 화면이 요청을 보낼지 정하는 기준일 뿐이고, 서버의 최종 삭제 검사를 통과한다는 뜻은 아니다.
import { isProtectedPaper } from '@/lib/sessionDetail/model';

/** 서버 원문(PaperTradingController.VALUATION_DONE / VALUATION_PENDING)과 글자 그대로 같아야 한다. */
export const VALUATION_DONE = '평가 완료';
export const VALUATION_PENDING = '평가 불가 — 청산 대기(미정산 보유, 유효 시세 없음)';

export type Lifecycle = 'RUNNING' | 'STOPPED' | 'UNKNOWN';
export type Settlement = 'NONE' | 'PENDING' | 'UNKNOWN';

export type RowClass = {
    lifecycle: Lifecycle;
    /** 상태 미확인일 때 보일 원값 */
    rawStatus: string;
    settlement: Settlement;
    /** settlement 가 PENDING 일 때만 값이 있다 */
    pendingCount: number | null;
    isProtected: boolean;
    /** 화면이 삭제 요청을 보낼 수 있는 행인가 (서버 최종 검사는 별도) */
    requestable: boolean;
    /** 요청할 수 없는 이유(툴팁·접근성 이름) — requestable 이면 null */
    blockReason: string | null;
    /** 화면에 바로 보이는 짧은 이유 */
    blockShort: string | null;
};

function rawOf(v: unknown): string {
    if (v === null) return 'null';
    if (v === undefined) return '없음';
    return typeof v === 'string' ? (v === '' ? '빈 값' : v) : JSON.stringify(v);
}

export function classifyRow(s: Record<string, unknown> | null | undefined): RowClass {
    const status = s?.status;
    const lifecycle: Lifecycle = status === 'RUNNING' ? 'RUNNING' : status === 'STOPPED' ? 'STOPPED' : 'UNKNOWN';

    const pc = s?.pendingCloseCount;
    const vs = s?.valuationStatus;
    let settlement: Settlement = 'UNKNOWN';
    if (typeof pc === 'number' && Number.isInteger(pc) && pc >= 0) {
        if (pc === 0 && vs === VALUATION_DONE) settlement = 'NONE';
        else if (pc > 0 && vs === VALUATION_PENDING) settlement = 'PENDING';
    }
    const pendingCount = settlement === 'PENDING' ? (pc as number) : null;

    const id = s?.id;
    const validId = typeof id === 'number' && Number.isInteger(id);
    const isProtected = isProtectedPaper(id);

    // 이유는 가장 강한 것 하나만 보인다(보존 > 실행 중 > 상태 미확인 > 청산 대기 > 청산 상태 미확인).
    let blockReason: string | null = null;
    let blockShort: string | null = null;
    if (isProtected) { blockReason = '보존 대상(522~587) — 삭제할 수 없습니다'; blockShort = '보존 대상'; }
    else if (lifecycle === 'RUNNING') { blockReason = '실행 중인 세션은 삭제할 수 없습니다'; blockShort = '실행 중'; }
    else if (lifecycle === 'UNKNOWN') { blockReason = `상태를 확인할 수 없어 삭제를 요청하지 않습니다(상태: ${rawOf(status)})`; blockShort = '상태 미확인'; }
    else if (settlement === 'PENDING') { blockReason = `청산 대기 ${pendingCount}건이 있어 삭제를 요청하지 않습니다`; blockShort = '청산 대기'; }
    else if (settlement === 'UNKNOWN') { blockReason = '청산 대기 여부를 확인할 수 없어 삭제를 요청하지 않습니다'; blockShort = '청산 상태 미확인'; }
    else if (!validId) { blockReason = '세션 번호를 확인할 수 없어 삭제를 요청하지 않습니다'; blockShort = '번호 미확인'; }

    return {
        lifecycle, rawStatus: rawOf(status), settlement, pendingCount, isProtected,
        requestable: blockReason === null, blockReason, blockShort,
    };
}

export type ParsedList =
    | { ok: true; rows: Record<string, unknown>[] }
    | { ok: false; reason: 'success-false' | 'not-list' | 'bad-row' };

/**
 * 목록 응답 검사 — HTTP 200 이어도 success !== true 이거나 data 가 배열이 아니거나 행이 객체가 아니면 조회 실패다.
 * 성공한 빈 배열만 확정 빈 목록이다. 오류 원문은 돌려주지 않는다(화면에 보이지 않는다).
 */
export function parseSessionList(res: unknown): ParsedList {
    const r = res as { success?: unknown; data?: unknown } | null | undefined;
    if (!r || typeof r !== 'object' || r.success !== true) return { ok: false, reason: 'success-false' };
    if (!Array.isArray(r.data)) return { ok: false, reason: 'not-list' };
    if (r.data.some(x => !x || typeof x !== 'object' || Array.isArray(x))) return { ok: false, reason: 'bad-row' };
    return { ok: true, rows: r.data as Record<string, unknown>[] };
}

/** 이력 조회 결과에서 보호 세션과 번호를 확인할 수 없는 행을 제외한다. */
export function visiblePaperHistoryRows<T extends { id?: unknown }>(rows: readonly T[]): T[] {
    return rows.filter(row => typeof row.id === 'number' && Number.isSafeInteger(row.id)
        && row.id > 0 && !isProtectedPaper(row.id));
}

/**
 * 클릭 직전 검사 — 최신 목록에서 ids 를 다시 판정한다. 하나라도 요청 대상이 아니면(목록에서 사라진 것 포함) 그 목록을 돌려주고
 * 호출 쪽은 요청을 보내지 않는다. 금지 행을 말없이 빼고 나머지만 보내지 않는다.
 */
export function recheckIds(ids: number[], rows: Record<string, unknown>[]): { id: number; why: string }[] {
    const byId = new Map<unknown, Record<string, unknown>>(rows.map(r => [r.id, r]));
    const out: { id: number; why: string }[] = [];
    for (const id of ids) {
        if (isProtectedPaper(id)) { out.push({ id, why: '보존 대상' }); continue; }
        const row = byId.get(id);
        if (!row) { out.push({ id, why: '최신 목록에 없음' }); continue; }
        const c = classifyRow(row);
        if (!c.requestable) out.push({ id, why: c.blockShort ?? '요청 대상 아님' });
    }
    return out;
}
