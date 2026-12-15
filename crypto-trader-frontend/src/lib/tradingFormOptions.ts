import type { EntryFilterRequest, VolTargetRequest } from './types';

export interface EntryFilterInput {
    blockBtcBearMacro: boolean;
    minCoinRet24hPct: string;
    minVolumeRatio20: string;
}

// Keep the input limits aligned with EntryFilterProfile, which validates the flattened keys.
export const entryFilterNumberFields = [
    { key: 'minCoinRet24hPct', label: 'F2 · 코인 24시간 수익률 하한 (%)', min: 0, max: 20 },
    { key: 'minVolumeRatio20', label: 'F3 · 직전 20봉 평균 대비 거래량 하한 (배)', min: 1, max: 10 },
] as const;

export const entryFilterDailySmaMessage = 'DAILY_SMA20에는 진입 품질 필터를 적용할 수 없습니다.';
export const entryFilterH1Message = 'F1(BTC 약세 차단)과 추천 프리셋은 H1에서만 사용할 수 있습니다.';

export function parseEntryFilter(values: EntryFilterInput | null, timeframe: string, includesDailySma: boolean): {
    value?: EntryFilterRequest;
    error?: string;
} {
    if (!values) return {};
    if (includesDailySma) return { error: entryFilterDailySmaMessage };
    if (values.blockBtcBearMacro && timeframe !== 'H1') return { error: entryFilterH1Message };

    const value: EntryFilterRequest = {};
    if (values.blockBtcBearMacro) value.blockBtcBearMacro = true;

    for (const { key, label, min, max } of entryFilterNumberFields) {
        if (!values[key].trim()) continue;
        const number = Number(values[key]);
        if (!Number.isFinite(number) || number < min || number > max) {
            return { error: `${label} 범위는 ${min.toFixed(1)}~${max.toFixed(1)}입니다.` };
        }
        value[key] = number;
    }

    return Object.keys(value).length ? { value } : {};
}

// The API receives maxHoldHours as a Java Integer.
export const MAX_HOLD_HOURS = 2_147_483_647;

export function parseMaxHoldHours(input: string, isMultiPaper = false): { value?: number; error?: string } {
    if (!input.trim()) return {};
    if (isMultiPaper) {
        return { error: '최대 보유시간을 지정하려면 모의투자 전략을 한 개만 선택하세요.' };
    }
    const value = Number(input);
    if (!Number.isInteger(value) || value < 0 || value > MAX_HOLD_HOURS) {
        return { error: '최대 보유시간은 0부터 2,147,483,647까지의 정수로 입력하세요.' };
    }
    return { value };
}

export interface VolTargetInput {
    preset: 'conservative' | 'balanced' | 'custom';
    targetDailyVolPct: string;
    minScale: string;
}

export const volTargetPresets = { conservative: 2.5, balanced: 3.0 } as const;
export const volTargetDailyVolLimits = { min: 0.5, max: 10.0 } as const;
export const volTargetScaleLimits = { min: 0.10, max: 1.00 } as const;
const defaultMinScale = 0.25;

export const defaultVolTargetInput: VolTargetInput = {
    preset: 'conservative',
    targetDailyVolPct: String(volTargetPresets.conservative),
    minScale: String(defaultMinScale),
};

export function parseVolTarget(values: VolTargetInput | null, timeframe: string, includesDailySma: boolean): {
    value?: VolTargetRequest;
    error?: string;
} {
    if (!values) return {};
    if (includesDailySma) return { error: 'DAILY_SMA20에는 VolTarget을 적용할 수 없습니다.' };
    if (timeframe.toUpperCase() !== 'H1') return { error: 'VolTarget은 H1 타임프레임에서만 사용할 수 있습니다.' };

    const targetDailyVolPct = values.preset === 'custom'
        ? Number(values.targetDailyVolPct)
        : volTargetPresets[values.preset];
    if (!Number.isFinite(targetDailyVolPct) || targetDailyVolPct < volTargetDailyVolLimits.min || targetDailyVolPct > volTargetDailyVolLimits.max) {
        return { error: '목표 일변동성은 0.5~10.0% 사이로 입력하세요.' };
    }

    const minScale = Number(values.minScale);
    if (!Number.isFinite(minScale) || minScale < volTargetScaleLimits.min || minScale > volTargetScaleLimits.max) {
        return { error: '최소 비중 배수는 0.10~1.00 사이로 입력하세요.' };
    }

    return { value: { targetDailyVolPct, minScale } };
}

/** Flatten configured strategy options and preserve omitted options in the session request. */
export function sessionCreationOptions(
    entryFilter: EntryFilterRequest | undefined,
    maxHoldHours: number | undefined,
    strategyParams?: Record<string, unknown>,
    volTarget?: VolTargetRequest,
): { maxHoldHours?: number; strategyParams?: Record<string, unknown> } {
    if (entryFilter) {
        strategyParams = {
            ...strategyParams,
            'entryFilter.blockBtcBearMacro': entryFilter.blockBtcBearMacro ?? false,
        };
        for (const { key } of entryFilterNumberFields) {
            if (entryFilter[key] !== undefined) strategyParams[`entryFilter.${key}`] = entryFilter[key];
        }
    }

    if (volTarget) {
        strategyParams = {
            ...strategyParams,
            'volTarget.targetDailyVolPct': volTarget.targetDailyVolPct,
            'volTarget.minScale': volTarget.minScale ?? defaultMinScale,
        };
    }

    return {
        ...(strategyParams !== undefined && { strategyParams }),
        ...(maxHoldHours !== undefined && { maxHoldHours }),
    };
}
