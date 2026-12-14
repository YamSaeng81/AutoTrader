import { useId } from 'react';
import type { EntryFilterRequest, Timeframe } from '@/lib/types';

export interface EntryFilterInput {
    blockBtcBearMacro: boolean;
    minCoinRet24hPct: string;
    minVolumeRatio20: string;
}

const emptyFilter: EntryFilterInput = {
    blockBtcBearMacro: false,
    minCoinRet24hPct: '',
    minVolumeRatio20: '',
};

const recommendedFilter: EntryFilterInput = {
    ...emptyFilter,
    blockBtcBearMacro: true,
    minCoinRet24hPct: '3.0',
};

const numberFields = [
    { key: 'minCoinRet24hPct', label: 'F2 · 코인 24시간 수익률 하한 (%)', min: 0, max: 20 },
    { key: 'minVolumeRatio20', label: 'F3 · 직전 20봉 평균 대비 거래량 하한 (배)', min: 1, max: 10 },
] as const;

const dailySmaMessage = 'DAILY_SMA20에는 진입 품질 필터를 적용할 수 없습니다.';
const h1Message = 'F1(BTC 약세 차단)과 추천 프리셋은 H1에서만 사용할 수 있습니다.';

export function parseEntryFilter(values: EntryFilterInput | null, timeframe: Timeframe, includesDailySma: boolean): {
    value?: EntryFilterRequest;
    error?: string;
} {
    if (!values) return {};
    if (includesDailySma) return { error: dailySmaMessage };
    if (values.blockBtcBearMacro && timeframe !== 'H1') return { error: h1Message };

    const value: EntryFilterRequest = {};
    if (values.blockBtcBearMacro) value.blockBtcBearMacro = true;

    for (const { key, label, min, max } of numberFields) {
        if (!values[key].trim()) continue;
        const number = Number(values[key]);
        if (!Number.isFinite(number) || number < min || number > max) {
            return { error: `${label} 범위는 ${min.toFixed(1)}~${max.toFixed(1)}입니다.` };
        }
        value[key] = number;
    }

    return Object.keys(value).length ? { value } : {};
}

interface EntryFilterFieldsProps {
    values: EntryFilterInput | null;
    onChange: (values: EntryFilterInput | null) => void;
    timeframe: Timeframe;
    includesDailySma: boolean;
    error?: string;
}

const checkboxClass = 'h-4 w-4 accent-indigo-600 dark:accent-indigo-400 disabled:opacity-60';

export function EntryFilterFields({ values, onChange, timeframe, includesDailySma, error }: EntryFilterFieldsProps) {
    const messageId = useId();
    const isH1 = timeframe === 'H1';
    const message = error ?? (includesDailySma ? dailySmaMessage : values && !isH1 ? h1Message : undefined);

    return (
        <fieldset className="space-y-3 rounded-xl border border-slate-200 p-4 dark:border-slate-700">
            <legend className="sr-only">진입 품질 설정</legend>
            <label className="flex items-center gap-2 text-sm font-semibold text-slate-700 dark:text-slate-200">
                <input
                    type="checkbox"
                    className={checkboxClass}
                    checked={values !== null}
                    disabled={includesDailySma && !values}
                    aria-describedby={message ? messageId : undefined}
                    onChange={e => onChange(e.target.checked ? emptyFilter : null)}
                />
                진입 품질 필터 (옵트인)
            </label>
            {values && !includesDailySma && (
                <>
                    <button
                        type="button"
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-800"
                        disabled={!isH1}
                        aria-describedby={!isH1 ? messageId : undefined}
                        onClick={() => onChange(recommendedFilter)}
                    >
                        추천 F1+F2 · BTC 약세 차단 + 24h ≥ +3.0%
                    </button>
                    <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200">
                        <input
                            type="checkbox"
                            className={checkboxClass}
                            checked={values.blockBtcBearMacro}
                            disabled={!isH1 && !values.blockBtcBearMacro}
                            aria-describedby={!isH1 ? messageId : undefined}
                            onChange={e => onChange({ ...values, blockBtcBearMacro: e.target.checked })}
                        />
                        F1 · BTC 약세 차단 (H1 전용)
                    </label>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                        {numberFields.map(({ key, label, min, max }) => (
                            <label key={key} className="space-y-2 text-sm text-slate-700 dark:text-slate-200">
                                <span className="block">{label}</span>
                                <input
                                    className="w-full rounded-xl border border-slate-200 bg-white p-3 font-medium text-slate-800 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100 dark:placeholder:text-slate-400"
                                    type="number"
                                    min={min}
                                    max={max}
                                    step="any"
                                    placeholder={`${min.toFixed(1)}~${max.toFixed(1)} (선택)`}
                                    value={values[key]}
                                    aria-describedby={error ? messageId : undefined}
                                    onChange={e => onChange({ ...values, [key]: e.target.value })}
                                />
                            </label>
                        ))}
                    </div>
                </>
            )}
            <p id={messageId} aria-live="polite" className={error ? 'text-sm text-rose-700 dark:text-rose-300' : 'text-xs text-amber-800 dark:text-amber-300'}>
                {message}
            </p>
        </fieldset>
    );
}
