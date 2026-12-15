import type { LiveReadiness, StrategyInfo } from './types';

const READINESS_LABELS: Record<LiveReadiness, string> = {
    ENABLED: '실전 가능',
    EXPERIMENTAL: '실험·관찰',
    BLOCKED: '실전 차단',
    DEPRECATED: '보존·중단',
};

interface StrategyAvailability {
    codeReadiness: LiveReadiness | null;
    codeReadinessLabel: string;
    dbActive: boolean | null;
    timeframeAllowed: boolean;
    selectable: boolean;
    blockReasons: string[];
}

type StrategyAvailabilityInput = Pick<StrategyInfo, 'liveReadiness' | 'allowedTimeframes'>
    & Partial<Pick<StrategyInfo, 'isActive'>>;

/**
 * 카탈로그에서 확인 가능한 신규 세션 선택 조건을 판정한다.
 * 주기 목록이 생략되거나 비어 있으면 제한 없음으로 처리한다. DB 활성 여부가
 * 생략된 경우 확인 불가로 표시하고 선택을 막는다. 운영 분류 누락도 별도로 표시한다.
 * PAPER에서는 실자본 운영 분류 제한을 적용하지 않는다. 실험 전략의 실자본
 * 투입 동의와 서버의 추가 생성 검증은 선택 판정과 별도로 처리한다.
 */
export function getStrategyAvailability(
    strategy: StrategyAvailabilityInput,
    timeframe: string | undefined,
    mode: 'REAL' | 'PAPER' = 'REAL',
): StrategyAvailability {
    const codeReadiness = strategy.liveReadiness ?? null;
    const dbActive = strategy.isActive ?? null;
    const allowedTimeframes = (strategy.allowedTimeframes ?? []).map(tf => tf.toUpperCase());
    const timeframeAllowed = allowedTimeframes.length === 0
        || allowedTimeframes.includes(timeframe?.trim().toUpperCase() ?? '');
    const blockReasons: string[] = [];

    if (dbActive === false) blockReasons.push('DB 비활성(전략 관리에서 비활성화됨)');
    if (dbActive === null) blockReasons.push('DB 활성 여부를 확인할 수 없음');
    if (mode === 'REAL' && (codeReadiness === 'BLOCKED' || codeReadiness === 'DEPRECATED')) {
        blockReasons.push(`코드 분류 ${codeReadiness} (${READINESS_LABELS[codeReadiness]})`);
    }
    if (!timeframeAllowed) blockReasons.push(`${allowedTimeframes.join('/')} 전용 전략`);

    return {
        codeReadiness,
        codeReadinessLabel: codeReadiness ? READINESS_LABELS[codeReadiness] : '미확인',
        dbActive,
        timeframeAllowed,
        selectable: blockReasons.length === 0,
        blockReasons,
    };
}

/** 기존 세션 선택 카탈로그의 핵심 전략 범위를 유지한다. */
export function isSessionStrategy(strategy: StrategyInfo): boolean {
    return (strategy.status === 'AVAILABLE' || strategy.status === 'LIMITED_TEST')
        && strategy.tradable !== false;
}

/** 새 모의투자 세션은 실험 전략을 허용하며 코드 차단과 DB·주기 조건을 적용한다. */
export function getPaperStrategyAvailability(
    strategy: StrategyAvailabilityInput & Pick<StrategyInfo, 'name'>,
    timeframe: string,
): StrategyAvailability {
    return getStrategyAvailability({
        ...strategy,
        allowedTimeframes: strategy.name === 'DAILY_SMA20' ? ['H1'] : strategy.allowedTimeframes,
    }, timeframe);
}

/** 재검증용으로 기존 핵심 전략과 구현된 보존 전략을 노출한다. */
export function isResearchStrategy(strategy: StrategyInfo): boolean {
    return isSessionStrategy(strategy) || (
        strategy.visibility === 'LEGACY_HIDDEN'
        && strategy.liveReadiness === 'DEPRECATED'
        && (strategy.status === 'AVAILABLE' || strategy.status === 'LIMITED_TEST')
    );
}

/** 연구 화면에 표시할 문구만 반환한다. */
export function getResearchStrategyBadges(
    strategy?: Pick<StrategyAvailabilityInput, 'liveReadiness' | 'isActive'>,
) {
    const readiness = strategy?.liveReadiness;
    const dbActive = strategy?.isActive;
    return {
        codeLabel: readiness ? `코드 분류 ${readiness} (${READINESS_LABELS[readiness]})` : '코드 분류 미확인',
        dbLabel: dbActive === true ? 'DB 활성' : dbActive === false ? 'DB 비활성' : 'DB 활성 미확인',
        notice: dbActive === false ? '현재 DB 비활성 — 재검증 후 전략 관리에서 활성화 가능' : null,
    };
}
