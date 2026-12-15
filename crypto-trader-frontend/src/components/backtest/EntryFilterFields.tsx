import { useId } from 'react';
import {
    entryFilterDailySmaMessage,
    entryFilterH1Message,
    entryFilterNumberFields,
    type EntryFilterInput,
} from '@/lib/tradingFormOptions';

export { parseEntryFilter, type EntryFilterInput } from '@/lib/tradingFormOptions';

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

interface EntryFilterFieldsProps {
    values: EntryFilterInput | null;
    onChange: (values: EntryFilterInput | null) => void;
    timeframe: string;
    includesDailySma: boolean;
    error?: string;
}

const checkboxClass = 'h-4 w-4 accent-indigo-600 dark:accent-indigo-400 disabled:opacity-60';

export function EntryFilterFields({ values, onChange, timeframe, includesDailySma, error }: EntryFilterFieldsProps) {
    const messageId = useId();
    const isH1 = timeframe === 'H1';
    const message = error ?? (includesDailySma ? entryFilterDailySmaMessage : values && !isH1 ? entryFilterH1Message : undefined);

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
                진입 품질 필터 (선택)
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
                        {entryFilterNumberFields.map(({ key, label, min, max }) => (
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
