/**
 * 감시 임대 상태 판정 — GET /api/v1/trading/supervision-lease 응답만 쓴다(읽기 전용).
 *
 * 🔴 제품 계약(backend 48f44109 SupervisionLease):
 *   - 설정 4키가 전부 비면 비활성(기존 동작). 하나라도 있으면 전부 필요 — 부분·형식 오류는 **모든 REAL 신규 매수**를 거절한다.
 *   - 유효 설정에서 임대가 필요한 것은 회원(targets)뿐. 회원의 신규 매수는 살아 있는 임대가 있을 때만 승인 단계로 간다.
 *   - 매도·보호 청산·정지·정리는 임대와 무관하다. PAPER 는 실자금 보호 대상이 아니다.
 * 🔴 화면 원칙:
 *   - 조회 실패·형식 오류·503·구판 404·오래된 자료는 '현재 미확인'이다. 0·비활성·허용으로 바꾸지 않는다.
 *   - remainingMillis 는 서버 조회 시점 값이다. 화면 시계로 늘리거나 줄여 '지금 남은 시간'처럼 보이지 않는다.
 *     관측 뒤 그 시간이 지나면 '마지막 확인 시 유효 / 현재 미확인'으로 낮춘다(연장 0).
 *   - 임대 유효는 매수 신호·누적 한도·기타 승인을 보장하지 않는다.
 *   - (12-02 후속) 서버 정의와 모순인 응답(비활성/무효인데 대상 행, 같은 대상 중복, 유효 설정의 필수 값 결측)은 형식 실패 = 현재 미확인.
 *     브라우저 벽시계가 관측 시각보다 뒤로 가거나 단조 시계 경과와 어긋나면 경과를 믿지 않고 현재 미확인으로 낮춘다.
 */
import type { SupervisionLeaseTarget, SupervisionLeaseView } from '@/lib/types';
import type { Detail } from './query';
import { describeFailure, isObj } from './query';
import type { BadgeTone } from './model';

const isStrOrNull = (v: unknown) => v === null || typeof v === 'string';
const isNat = (v: unknown) => typeof v === 'number' && Number.isFinite(v) && v >= 0 && Math.floor(v) === v;

function isTarget(t: unknown): t is SupervisionLeaseTarget {
  return isObj(t) && typeof t.target === 'string' && typeof t.valid === 'boolean' && isStrOrNull(t.leaseHolder)
    && isNat(t.remainingMillis) && (t.renewCount === null || isNat(t.renewCount)) && isNat(t.consecutiveFailures)
    && isStrOrNull(t.lastFailureCode) && (t.valid || t.remainingMillis === 0);
}

/**
 * 엄격 형식 검사 — 하나라도 어긋나면 조회 실패(형식)로 본다. 빈 값을 채워 넣지 않는다.
 * 서버 정의(48f44109 view): 비활성·무효 설정은 회원 0(targets 빈 배열)·holder/유예 null, 유효 설정은 holder·유예·회원 1개 이상.
 * 그와 어긋나는 응답(비활성인데 대상 있음, 같은 대상 중복, 유효 설정의 필수 값 결측)은 상태를 고르지 않고 형식 실패다.
 */
export function isLeaseView(d: unknown): d is SupervisionLeaseView {
  if (!isObj(d) || typeof d.enabled !== 'boolean' || typeof d.configValid !== 'boolean') return false;
  if (d.configValid && !d.enabled) return false;                          // 비활성인데 유효 — 서버 정의와 모순
  if (!isStrOrNull(d.configProblem) || !isStrOrNull(d.productBootId) || !isStrOrNull(d.holder)) return false;
  if (!isNat(d.ttlMaxSeconds) || d.ttlMaxSeconds === 0 || !(d.settleGraceSeconds === null || isNat(d.settleGraceSeconds))) return false;
  if (!Array.isArray(d.targets) || !d.targets.every(isTarget)) return false;
  if (d.enabled && !d.configValid && d.configProblem === null) return false;   // 무효 사유 누락
  const names = d.targets.map(t => t.target);
  if (new Set(names).size !== names.length) return false;                // 같은 대상 중복(유효/무효 상충 포함)
  if (!d.configValid) {
    // 비활성·무효: 회원이 없고 holder·유예도 없다. 대상 행이 있으면 어느 쪽도 믿을 수 없다.
    if (d.targets.length > 0 || d.holder !== null || d.settleGraceSeconds !== null) return false;
    if (!d.enabled && d.configProblem !== null) return false;
  } else {
    // 유효 설정의 필수 값: 사유 없음, holder·productBootId·유예 값, 회원 1개 이상.
    if (d.configProblem !== null || !d.holder || !d.productBootId || d.settleGraceSeconds === null || d.targets.length === 0) return false;
  }
  return true;
}

/** 관측 경과 허용 오차 — 벽시계 경과와 단조 경과가 이보다 다르면 시계 불연속으로 본다. */
export const CLOCK_JUMP_TOLERANCE_MS = 2000;

/**
 * 관측 뒤 경과(ms). 벽시계가 뒤로 가면(음수) 또는 단조 경과와 어긋나면 null(판정 불가) — 경과를 늘려 잡지 않는다.
 * monoElapsed 가 있으면 둘 중 큰 값을 쓴다(벽시계 후퇴로 유효 표시가 연장되지 않게).
 */
export function observedElapsed(now: number, updatedAt: number, monoElapsed?: number | null): number | null {
  const wall = now - updatedAt;
  if (!Number.isFinite(wall) || wall < 0) return null;
  if (monoElapsed === undefined || monoElapsed === null) return wall;
  if (!Number.isFinite(monoElapsed) || monoElapsed < 0 || Math.abs(wall - monoElapsed) > CLOCK_JUMP_TOLERANCE_MS) return null;
  return Math.max(wall, monoElapsed);
}

export type LeaseSubject = { kind: 'LIVE' | 'DYNAMIC'; id: number; mode: 'REAL' | 'PAPER' | null; status: unknown };

export type LeaseState =
  | 'checking' | 'unknown' | 'paper' | 'mode-unknown' | 'disabled' | 'config-invalid' | 'non-member' | 'blocked' | 'valid';

export type LeaseVerdict = {
  state: LeaseState;
  tone: BadgeTone;
  label: string;
  detail: string;
  /** 판정에 쓴 자료가 마지막 성공 응답이면 그 값(현재 값 아님). */
  lastSeen?: SupervisionLeaseView;
  me?: SupervisionLeaseTarget | null;
};

const BLOCKED_NOTE = '매도·보호 청산·정지는 임대와 무관합니다.';
const NO_GUARANTEE = '임대가 유효해도 매수 신호·누적 한도·기타 승인을 보장하지 않습니다.';

/**
 * 세션 한 개 기준 판정. now·updatedAt 은 브라우저 시계(ms) — 관측 경과 판단에만 쓴다.
 * monoElapsed: 같은 응답을 처음 본 뒤의 단조 시계 경과(+수신 지연). 주어지면 벽시계 후퇴·불연속을 '현재 미확인'으로 낮춘다.
 */
export function leaseVerdict(d: Detail<SupervisionLeaseView>, who: LeaseSubject, now: number, monoElapsed?: number | null): LeaseVerdict {
  const running = who.status === 'RUNNING';
  const prefix = running ? '실행 중 · ' : '';
  // PAPER 는 임대 판정 밖 — 조회 결과와 무관하게 대상 아님이다(실자금 아님).
  if (who.mode === 'PAPER') return { state: 'paper', tone: 'info', label: 'PAPER — 실자금 감시 임대 대상 아님', detail: '모의 세션은 임대 관문을 지나지 않습니다.' };
  if (d.state === 'loading' || d.state === 'idle') return { state: 'checking', tone: 'neutral', label: '감시 임대 확인 중', detail: '아직 응답이 없습니다 — 판정하지 않습니다.' };
  if (d.state === 'error') {
    const old = d.failure.kind === 'http' && d.failure.httpStatus === 404 ? ' 임대 기능이 없는 이전 배포일 수 있으나 추정하지 않습니다.' : '';
    return { state: 'unknown', tone: 'warn', label: `${prefix}감시 임대 조회 실패 — 현재 미확인`,
      detail: `${describeFailure(d.failure)}.${old} 신규 매수 허용·차단을 판정하지 않습니다.` };
  }
  const v = d.data;
  if (d.stale) {
    const why = d.stale.reason === 'refetch-failed' ? `갱신 실패(${describeFailure(d.stale.failure)})` : '갱신 지연';
    return { state: 'unknown', tone: 'warn', label: `${prefix}감시 임대 오래된 자료 — 현재 미확인`,
      detail: `${why}. 아래는 마지막 성공 응답 값이며 현재 상태가 아닙니다.`, lastSeen: v, me: findMe(v, who) };
  }
  if (who.mode === null) return { state: 'mode-unknown', tone: 'warn', label: '임대 판정 보류 — REAL/PAPER 구분 불명', detail: '세션 자금 모드를 몰라 임대 대상 여부를 판정하지 않습니다.' };
  const elapsed = observedElapsed(now, d.updatedAt, monoElapsed);
  if (elapsed === null) {
    return { state: 'unknown', tone: 'warn', label: `${prefix}브라우저 시계 후퇴·불연속 — 현재 미확인`,
      detail: '관측 뒤 경과 시간을 믿을 수 없어 판정하지 않습니다. 아래는 마지막 성공 응답 값이며 현재 상태가 아닙니다.', lastSeen: v, me: findMe(v, who) };
  }
  if (!v.enabled) return { state: 'disabled', tone: 'neutral', label: '감시 임대 관문 비활성(기존 동작)', detail: '임대 설정이 비어 있어 이 관문은 신규 매수를 막지 않습니다(다른 검사는 별개).' };
  if (!v.configValid) {
    return { state: 'config-invalid', tone: 'danger', label: `${prefix}감시 임대 설정 무효 — 모든 REAL 신규 매수 차단`,
      detail: `${v.configProblem ?? '사유 없음'}. 부분·형식 오류 설정은 회원 여부와 관계없이 모든 실자금 신규 매수를 거절합니다. ${BLOCKED_NOTE}` };
  }
  const me = findMe(v, who);
  if (!me) {
    return { state: 'non-member', tone: 'neutral', label: '감시 임대 대상 아님(비회원)',
      detail: `${who.kind} #${who.id} 는 임대 회원이 아니어서 이 관문을 지나지 않습니다(다른 검사는 별개).`, me: null };
  }
  if (!me.valid) {
    const why = me.renewCount === null ? '현재 기동에서 부여 기록 없음 — 감시기가 연결되지 않았거나 최초 부여 전'
      : `부여 기록 ${me.renewCount}회 있으나 현재 유효하지 않음(만료 또는 기동 변경)`;
    const fails = me.consecutiveFailures > 0 ? ` 최근 연속 실패 ${me.consecutiveFailures}회${me.lastFailureCode ? ` · ${me.lastFailureCode}` : ''}.` : '';
    return { state: 'blocked', tone: 'danger', label: `${prefix}임대 없음/만료 — 신규 매수 차단`, detail: `${why}.${fails} ${BLOCKED_NOTE}`, me };
  }
  // 유효: 서버 조회 시점 남은 시간이 관측 뒤 이미 지났으면 현재는 모른다(시계로 연장하지 않음).
  if (elapsed >= me.remainingMillis) {
    return { state: 'unknown', tone: 'warn', label: `${prefix}마지막 확인 시 임대 유효 — 현재 미확인`,
      detail: '관측 때 남은 시간이 이미 지났습니다. 다음 조회 결과를 기다립니다.', lastSeen: v, me };
  }
  const fails = me.consecutiveFailures > 0 ? ` 최근 연속 갱신 실패 ${me.consecutiveFailures}회${me.lastFailureCode ? ` · ${me.lastFailureCode}` : ''}.` : '';
  return { state: 'valid', tone: fails ? 'warn' : 'ok', label: `${prefix}마지막 확인 시 임대 유효`, detail: `${NO_GUARANTEE}${fails}`, me };
}

function findMe(v: SupervisionLeaseView, who: LeaseSubject): SupervisionLeaseTarget | null {
  return v.targets.find(t => t.target === `${who.kind}:${who.id}`) ?? null;
}
