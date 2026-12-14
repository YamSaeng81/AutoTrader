import { useId } from 'react';
import type { BacktestRequest, ProfitTrailingRequest } from '@/lib/types';

type ProfitTrailingInput = Record<keyof ProfitTrailingRequest, string>;

const trailingPresets = [
    { label: '보수형', values: { activationPct: '2.5', distancePct: '1.5', breakevenBufferPct: '0.5' } },
    { label: '표준형', values: { activationPct: '3.0', distancePct: '2.0', breakevenBufferPct: '0.5' } },
];

const trailingFields = [
    { key: 'activationPct', label: '활성화 수익률 (%)' },
    { key: 'distancePct', label: '트레일링 거리 (%)' },
    { key: 'breakevenBufferPct', label: '손익분기 버퍼 (%)' },
] as const;

type ExitOverrideInput = {
    maxHoldHours: string;
    stopLossPct: string;
    profitTrailing: ProfitTrailingInput | null;
};

export const defaultExitOverrideInput: ExitOverrideInput = {
    maxHoldHours: '',
    stopLossPct: '',
    profitTrailing: null,
};

function meetsActivationMinimum(activation: number, distance: number, buffer: number) {
    if (activation < 1) return false;
    if (activation > 10) return true;

    // Compare decimal percentages exactly at the boundary (e.g. 1.4 = 1.1 + 0.3).
    const parts = [activation, distance, buffer].map(value => String(value).split('.'));
    const scale = Math.max(...parts.map(([, fraction = '']) => fraction.length));
    const [activationUnits, distanceUnits, bufferUnits] = parts.map(([whole, fraction = '']) =>
        BigInt(whole + fraction.padEnd(scale, '0'))
    );
    return activationUnits >= distanceUnits + bufferUnits;
}

function validateProfitTrailing(input: ProfitTrailingInput) {
    const activationPct = Number(input.activationPct);
    const distancePct = Number(input.distancePct);
    const breakevenBufferPct = Number(input.breakevenBufferPct);

    if (Object.values(input).some(value => !value.trim() || !Number.isFinite(Number(value)))) {
        return { error: '이익 구간 트레일링 설정에 숫자 3개를 모두 입력하세요.' };
    }
    if (distancePct < 1 || distancePct > 5) {
        return { error: '트레일링 거리는 1.0~5.0%로 입력하세요.' };
    }
    if (breakevenBufferPct < 0.3 || breakevenBufferPct > 5) {
        return { error: '손익분기 버퍼는 0.3~5.0%로 입력하세요.' };
    }
    if (activationPct > 20) {
        return { error: '활성화 수익률은 20.0% 이하여야 합니다.' };
    }
    if (!meetsActivationMinimum(activationPct, distancePct, breakevenBufferPct)) {
        return { error: '활성화 수익률은 트레일링 거리와 손익분기 버퍼의 합 이상이어야 합니다.' };
    }
    return { value: { activationPct, distancePct, breakevenBufferPct } };
}

export function toExitOverrides(values: ExitOverrideInput): Pick<BacktestRequest, 'maxHoldHours' | 'stopLossPct' | 'profitTrailing'> | null {
    const trailing = values.profitTrailing ? validateProfitTrailing(values.profitTrailing) : null;
    if (trailing?.error) return null;

    return {
        maxHoldHours: values.maxHoldHours === '' ? undefined : Number(values.maxHoldHours),
        stopLossPct: values.stopLossPct === '' ? undefined : Number(values.stopLossPct),
        ...(trailing?.value && { profitTrailing: trailing.value }),
    };
}

interface ExitOverrideFieldsProps {
    values: ExitOverrideInput;
    onChange: (values: ExitOverrideInput) => void;
    includesDailySma: boolean;
}

const inputClass = 'w-full p-3 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/50';

export function ExitOverrideFields({ values, onChange, includesDailySma }: ExitOverrideFieldsProps) {
    const errorId = useId();
    const { profitTrailing } = values;
    const error = profitTrailing ? validateProfitTrailing(profitTrailing).error : undefined;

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
            <div className="space-y-3 rounded-xl border border-slate-200 p-4 dark:border-slate-700">
                <label className="flex items-center gap-2 text-sm font-semibold text-slate-700 dark:text-slate-200">
                    <input
                        type="checkbox"
                        className="h-4 w-4 accent-indigo-600 dark:accent-indigo-400"
                        checked={profitTrailing !== null}
                        onChange={e => onChange({ ...values, profitTrailing: e.target.checked ? trailingPresets[1].values : null })}
                    />
                    이익 구간 트레일링 손절 (옵트인)
                </label>
                {profitTrailing && (
                    <>
                        <div className="flex flex-wrap gap-2">
                            {trailingPresets.map(({ label, values: preset }) => (
                                <button
                                    key={label}
                                    type="button"
                                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-800"
                                    onClick={() => onChange({ ...values, profitTrailing: preset })}
                                >
                                    {label} {preset.activationPct}% / {preset.distancePct}% / {preset.breakevenBufferPct}%
                                </button>
                            ))}
                        </div>
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                            {trailingFields.map(({ key, label }) => (
                                <label key={key} className="space-y-2 text-sm text-slate-700 dark:text-slate-200">
                                    <span className="block">{label}</span>
                                    <input
                                        className={inputClass}
                                        type="number"
                                        step="any"
                                        value={profitTrailing[key]}
                                        aria-describedby={error ? errorId : undefined}
                                        onChange={e => onChange({ ...values, profitTrailing: { ...profitTrailing, [key]: e.target.value } })}
                                    />
                                </label>
                            ))}
                        </div>
                        <p id={errorId} aria-live="polite" className="text-sm text-rose-700 dark:text-rose-300">{error}</p>
                    </>
                )}
            </div>
            {includesDailySma && (
                <p className="text-xs text-amber-700 dark:text-amber-400">
                    DAILY_SMA20 실전과 맞추려면 최대 보유시간 0(무제한) 권장
                </p>
            )}
        </fieldset>
    );
}
