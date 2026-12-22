/**
 * 한국식(업비트·토스) 수익률·손익 색상 및 부호 포맷 공용 헬퍼.
 *
 * 규칙:
 * - 양수(> 0): 빨강 (#f04452 / dark #ff5c69)
 * - 음수(< 0): 파랑 (#3182f6 / dark #4b94ff)
 * - 0 (=== 0, 표시 자리수 반올림 후 0 포함): 중립 (라이트 #191f28 / 다크 흰색) — 빨간색이나 + 부호를 쓰지 않는다.
 * - null / undefined / '' / NaN / Infinity: 미확인 회색(#8b95a1) — 0 으로 위장하지 않는다.
 */

export type PnlSign = 'pos' | 'neg' | 'zero' | 'unknown';

/** 숫자/숫자 문자열의 손익 부호를 엄격 판정한다. decimals 지정 시 표시 정밀도로 반올림한 뒤 0 여부를 판정한다. */
export function pnlSign(value: number | string | null | undefined, decimals?: number): PnlSign {
    if (value === null || value === undefined || value === '') return 'unknown';
    const raw = typeof value === 'number' ? value : Number(value);
    if (!Number.isFinite(raw)) return 'unknown';
    const n = decimals !== undefined ? Number(raw.toFixed(decimals)) : raw;
    if (n > 0) return 'pos';
    if (n < 0) return 'neg';
    return 'zero';
}

/** 손익/수익률 텍스트 색상 클래스 (+ 빨강, - 파랑, 0 라이트 검정/다크 흰색, 미확인 회색). */
export function pnlTextClass(value: number | string | null | undefined, decimals?: number): string {
    const s = pnlSign(value, decimals);
    if (s === 'pos') return 'text-[#f04452] dark:text-[#ff5c69]';
    if (s === 'neg') return 'text-[#3182f6] dark:text-[#4b94ff]';
    if (s === 'zero') return 'text-[#191f28] dark:text-white';
    return 'text-[#8b95a1]';
}

/** 손익/수익률 배지 색상 클래스 (+ 연빨강, - 연파랑, 0 중립/다크 흰색). */
export function pnlBadgeClass(value: number | string | null | undefined, decimals?: number): string {
    const s = pnlSign(value, decimals);
    if (s === 'pos') return 'border-rose-500/25 bg-rose-500/10 text-[#f04452] dark:border-[#ff5c69]/30 dark:bg-[#ff5c69]/15 dark:text-[#ff5c69]';
    if (s === 'neg') return 'border-[#3182f6]/25 bg-[#e8f3ff] text-[#3182f6] dark:border-[#4b94ff]/30 dark:bg-[#4b94ff]/15 dark:text-[#4b94ff]';
    if (s === 'zero') return 'border-[#e5e8eb] bg-[#f2f4f6] text-[#191f28] dark:border-[#282c38] dark:bg-[#20232d] dark:text-white';
    return 'border-[#e5e8eb] bg-[#f2f4f6] text-[#8b95a1] dark:border-[#282c38] dark:bg-[#20232d] dark:text-[#8b95a1]';
}

/** KpiMetricCard 의 tone 매핑 (+ positive, - negative, 0/미확인 neutral). */
export function pnlKpiTone(value: number | string | null | undefined, decimals?: number): 'positive' | 'negative' | 'neutral' {
    const s = pnlSign(value, decimals);
    if (s === 'pos') return 'positive';
    if (s === 'neg') return 'negative';
    return 'neutral';
}

/** 양수(> 0)일 때만 '+' 접두사를 돌려준다. 0(또는 decimals 반올림 후 0)은 부호 없음. */
export function signedPrefix(value: number, decimals?: number): string {
    if (!Number.isFinite(value)) return '';
    const n = decimals !== undefined ? Number(value.toFixed(decimals)) : value;
    return n > 0 ? '+' : '';
}

/** 퍼센트 포맷 (+1.23%, -1.23%, 0.00%). 반올림 결과가 0.00 이면 부호 없이 '0.00%' 로 표기한다. */
export function formatSignedPct(value: number, decimals = 2): string {
    if (!Number.isFinite(value)) return '—';
    const rounded = Number(value.toFixed(decimals));
    const display = rounded === 0 ? 0 : rounded;
    return `${display > 0 ? '+' : ''}${display.toFixed(decimals)}%`;
}

/** 정수 원화 손익 포맷 (+1,000원, -1,000원, 0원). 반올림 결과가 0 이면 부호 없이 '0원' 으로 표기한다. */
export function formatSignedKrw(value: number, unit = '원'): string {
    if (!Number.isFinite(value)) return '—';
    const rounded = Math.round(value);
    const display = rounded === 0 ? 0 : rounded;
    return `${display > 0 ? '+' : ''}${display.toLocaleString('ko-KR')}${unit}`;
}
