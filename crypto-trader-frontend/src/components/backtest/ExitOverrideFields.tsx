import type { BacktestRequest } from '@/lib/types';

type ExitOverrideInput = {
    maxHoldHours: string;
    stopLossPct: string;
};

export function toExitOverrides(values: ExitOverrideInput): Pick<BacktestRequest, 'maxHoldHours' | 'stopLossPct'> {
    return {
        maxHoldHours: values.maxHoldHours === '' ? undefined : Number(values.maxHoldHours),
        stopLossPct: values.stopLossPct === '' ? undefined : Number(values.stopLossPct),
    };
}

interface ExitOverrideFieldsProps {
    values: ExitOverrideInput;
    onChange: (values: ExitOverrideInput) => void;
    includesDailySma: boolean;
}

const inputClass = 'w-full p-3 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/50';

export function ExitOverrideFields({ values, onChange, includesDailySma }: ExitOverrideFieldsProps) {
    return (
        <fieldset className="space-y-3">
            <legend className="text-sm font-semibold text-slate-700 dark:text-slate-200">고급 청산 설정 (선택)</legend>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <label className="space-y-2 text-sm text-slate-700 dark:text-slate-200">
                    <span className="block">최대 보유시간 (시간)</span>
                    <input
                        className={inputClass}
                        type="number"
                        min={0}
                        max={2147483647}
                        step={1}
                        placeholder="기본 24 (0=무제한)"
                        value={values.maxHoldHours}
                        onChange={e => onChange({ ...values, maxHoldHours: e.target.value })}
                    />
                </label>
                <label className="space-y-2 text-sm text-slate-700 dark:text-slate-200">
                    <span className="block">손절 하한 (%)</span>
                    <input
                        className={inputClass}
                        type="number"
                        min={0.1}
                        max={50}
                        step="any"
                        placeholder="기본 5.0%"
                        value={values.stopLossPct}
                        onChange={e => onChange({ ...values, stopLossPct: e.target.value })}
                    />
                </label>
            </div>
            {includesDailySma && (
                <p className="text-xs text-amber-700 dark:text-amber-400">
                    DAILY_SMA20 실전과 맞추려면 최대 보유시간 0(무제한) 권장
                </p>
            )}
        </fieldset>
    );
}
