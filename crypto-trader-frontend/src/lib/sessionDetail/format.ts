/**
 * 세션 상세(LIVE·DYNAMIC) 전용 표시 규칙 — FE02/FE03 1차.
 *
 * 🔴 원칙: 값이 없거나(null/undefined/'') 숫자가 아니거나(NaN/Infinity) 하면 **0 으로 바꾸지 않는다.**
 * 기존 DYNAMIC 상세의 `n()/fmt()/fmtPct()` 는 누락을 0 으로 바꿔 "확정 0" 과 "미수신" 을 섞었다.
 * 여기서는 판정 결과(`Num`)를 먼저 만들고, 표시는 그 결과에서만 만든다. 표시 반올림은 원값을 바꾸지 않는다.
 */
import { parseUtc } from '@/lib/utils';

export type Num =
  | { ok: true; v: number; raw: unknown }
  | { ok: false; reason: 'missing' | 'invalid'; raw: unknown };

/** 원값 판정. 숫자 문자열(BigDecimal 직렬화)도 받는다. 빈 문자열·NaN·무한대는 숫자가 아니다. */
export function num(raw: unknown): Num {
  if (raw === null || raw === undefined || raw === '') return { ok: false, reason: 'missing', raw };
  let v: number;
  if (typeof raw === 'number') v = raw;
  else if (typeof raw === 'string' && raw.trim() !== '') v = Number(raw);
  else v = Number.NaN;
  if (!Number.isFinite(v)) return { ok: false, reason: 'invalid', raw };
  return { ok: true, v, raw };
}

export const MISSING_LABEL = { missing: '미확인', invalid: '값 오류' } as const;

/** 원값을 사람이 대조할 수 있는 문자열로 — title·상세용. */
export function rawText(raw: unknown): string {
  if (raw === null) return 'null';
  if (raw === undefined) return '없음(필드 누락)';
  if (typeof raw === 'string') return raw === '' ? '빈 문자열' : raw;
  if (typeof raw === 'number') return String(raw);
  try { return JSON.stringify(raw); } catch { return String(raw); }
}

const MINUS = '−';

function signPrefix(v: number, signed: boolean): string {
  if (v < 0) return MINUS;
  if (signed && v > 0) return '+';
  return '';
}

/**
 * KRW 금액. |v|≥100 은 정수, 1≤|v|<100 은 소수 2자리, 0<|v|<1 은 유효숫자 2자리까지.
 * 작은 비영값을 "0" 으로 보이지 않게 한다. 확정 0 은 "0".
 */
export function fmtKrwValue(v: number, signed = false): string {
  const a = Math.abs(v);
  let body: string;
  if (a === 0) return '0';
  if (a >= 100) body = Math.round(a).toLocaleString('ko-KR');
  else if (a >= 1) body = a.toLocaleString('ko-KR', { maximumFractionDigits: 2 });
  else body = a.toLocaleString('ko-KR', { maximumSignificantDigits: 2 });
  // 반올림 결과가 "0" 이면 비영값임을 드러낸다
  if (body === '0') body = '<1';
  return signPrefix(v, signed) + body;
}

/** 비율(%) — 값 자체가 % 단위. 비영값이 반올림으로 0.00 이 되면 "<0.01" 로 쓴다. */
export function fmtPctValue(v: number, signed = true, decimals = 2): string {
  const a = Math.abs(v);
  if (a === 0) return '0%';
  let body = a.toFixed(decimals);
  if (Number(body) === 0) body = `<${(1 / 10 ** decimals).toFixed(decimals)}`;
  return `${signPrefix(v, signed)}${body}%`;
}

/** 코인 수량 — 최대 8자리, 뒤쪽 0 제거. */
export function fmtQtyValue(v: number): string {
  if (v === 0) return '0';
  const s = Math.abs(v).toFixed(8).replace(/\.?0+$/, '');
  return (v < 0 ? MINUS : '') + (s === '0' ? '<0.00000001' : s);
}

export type Tone = 'pos' | 'neg' | 'zero' | 'unknown';

export function toneOf(n: Num): Tone {
  if (!n.ok) return 'unknown';
  return n.v > 0 ? 'pos' : n.v < 0 ? 'neg' : 'zero';
}

// ── 시각 ───────────────────────────────────────────────────────────────────────

/** 백엔드 시각(Instant 'Z' 또는 LocalDateTime) → Date. 해석 불가면 null. */
export function toDate(raw: unknown): Date | null {
  if (typeof raw === 'number' && Number.isFinite(raw)) return new Date(raw);
  if (typeof raw !== 'string' || raw === '') return null;
  const d = parseUtc(raw);
  return d && !Number.isNaN(d.getTime()) ? d : null;
}

const pad = (x: number) => String(x).padStart(2, '0');

/** KST 'YYYY-MM-DD HH:mm:ss'. 해석 불가면 null — 호출부가 미확인으로 표시한다. */
export function fmtKstFull(raw: unknown): string | null {
  const d = toDate(raw);
  if (!d) return null;
  const k = new Date(d.getTime() + 9 * 3600_000);
  return `${k.getUTCFullYear()}-${pad(k.getUTCMonth() + 1)}-${pad(k.getUTCDate())} `
    + `${pad(k.getUTCHours())}:${pad(k.getUTCMinutes())}:${pad(k.getUTCSeconds())}`;
}

/** KST 'MM-DD HH:mm' — 표 안 짧은 표기. */
export function fmtKstShort(raw: unknown): string | null {
  const full = fmtKstFull(raw);
  return full ? full.slice(5, 16) : null;
}

/** 경과 시간 표기 — '35초 전', '12분 전', '3시간 5분 전'. */
export function fmtAgo(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return '방금';
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}초 전`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}분 전`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}시간 ${m % 60}분 전`;
  return `${Math.floor(h / 24)}일 전`;
}

/** 분 단위 기간 — 원천이 숫자가 아니면 null. */
export function fmtMinutes(raw: unknown): string | null {
  const n = num(raw);
  if (!n.ok) return null;
  const m = Math.max(0, Math.floor(n.v));
  if (m < 60) return `${m}분`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}시간 ${m % 60}분`;
  return `${Math.floor(h / 24)}일 ${h % 24}시간`;
}

/** 'KRW-BTC' → 'BTC'. 문자열이 아니면 null. */
export function coinLabel(raw: unknown): string | null {
  return typeof raw === 'string' && raw !== '' ? raw.replace(/^KRW-/, '') : null;
}

/** 문자열 필드 — 비었으면 null. */
export function str(raw: unknown): string | null {
  return typeof raw === 'string' && raw !== '' ? raw : null;
}

/** 숫자면 그 값, 아니면 null — 조건 판정용(표시는 Val 로). */
export function numOrNull(raw: unknown): number | null {
  const n = num(raw);
  return n.ok ? n.v : null;
}
