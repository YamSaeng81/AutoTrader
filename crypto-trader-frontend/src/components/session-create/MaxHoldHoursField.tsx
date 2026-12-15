import { useId } from 'react';
import { MAX_HOLD_HOURS } from '@/lib/tradingFormOptions';

interface MaxHoldHoursFieldProps {
    value: string;
    onChange: (value: string) => void;
    error?: string;
    hint?: string;
}

export function MaxHoldHoursField({ value, onChange, error, hint }: MaxHoldHoursFieldProps) {
    const id = useId();
    return (
        <div className="space-y-1.5">
            <label htmlFor={id} className="block text-sm font-semibold text-slate-700 dark:text-slate-200">
                최대 보유시간 (시간)
            </label>
            <input
                id={id}
                type="number"
                min={0}
                max={MAX_HOLD_HOURS}
                step={1}
                value={value}
                onChange={e => onChange(e.target.value)}
                aria-describedby={`${id}-hint`}
                aria-invalid={Boolean(error)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 dark:border-slate-600 dark:bg-slate-700 dark:text-slate-100"
            />
            <p id={`${id}-hint`} aria-live="polite" className={error ? 'text-xs text-rose-700 dark:text-rose-300' : 'text-xs text-slate-600 dark:text-slate-300'}>
                {error ?? hint ?? '빈 값은 세션 기본값을 사용합니다. 0은 무제한입니다.'}
            </p>
        </div>
    );
}
