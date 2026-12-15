import { useId } from 'react';
import {
    defaultVolTargetInput,
    volTargetDailyVolLimits,
    volTargetScaleLimits,
    type VolTargetInput,
} from '@/lib/tradingFormOptions';

interface VolTargetFieldsProps {
    values: VolTargetInput | null;
    onChange: (values: VolTargetInput | null) => void;
    error?: string;
}

const inputClass = 'w-full rounded-xl border border-slate-200 bg-white p-3 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100';
const labelClass = 'space-y-2 text-sm text-slate-700 dark:text-slate-200';

export function VolTargetFields({ values, onChange, error }: VolTargetFieldsProps) {
    const messageId = useId();

    return (
        <fieldset className="space-y-3 rounded-xl border border-slate-200 p-4 dark:border-slate-700">
            <legend className="sr-only">VolTarget 설정</legend>
            <label className="flex items-center gap-2 text-sm font-semibold text-slate-700 dark:text-slate-200">
                <input
                    type="checkbox"
                    className="h-4 w-4 accent-indigo-600 dark:accent-indigo-400"
                    checked={values !== null}
                    aria-describedby={messageId}
                    onChange={e => onChange(e.target.checked ? defaultVolTargetInput : null)}
                />
                역변동성 포지션 사이징 (VolTarget)
            </label>
            {values && (
                <div className="grid gap-4 sm:grid-cols-2">
                    <label className={labelClass}>
                        <span className="block">목표 일변동성</span>
                        <select
                            className={inputClass}
                            value={values.preset}
                            onChange={e => onChange({ ...values, preset: e.target.value as VolTargetInput['preset'] })}
                        >
                            <option value="conservative">보수 2.5%</option>
                            <option value="balanced">균형 3.0%</option>
                            <option value="custom">직접입력</option>
                        </select>
                    </label>
                    {values.preset === 'custom' && (
                        <label className={labelClass}>
                            <span className="block">목표 일변동성 (%)</span>
                            <input
                                className={inputClass}
                                type="number"
                                {...volTargetDailyVolLimits}
                                step="any"
                                value={values.targetDailyVolPct}
                                aria-describedby={messageId}
                                onChange={e => onChange({ ...values, targetDailyVolPct: e.target.value })}
                            />
                        </label>
                    )}
                    <label className={labelClass}>
                        <span className="block">최소 비중 배수</span>
                        <input
                            className={inputClass}
                            type="number"
                            {...volTargetScaleLimits}
                            step="any"
                            value={values.minScale}
                            aria-describedby={messageId}
                            onChange={e => onChange({ ...values, minScale: e.target.value })}
                        />
                    </label>
                </div>
            )}
            <p id={messageId} aria-live="polite" className={error ? 'text-sm text-rose-700 dark:text-rose-300' : 'text-xs text-slate-600 dark:text-slate-300'}>
                {error ?? 'H1 전용 · DAILY_SMA20 적용 불가'}
            </p>
        </fieldset>
    );
}
