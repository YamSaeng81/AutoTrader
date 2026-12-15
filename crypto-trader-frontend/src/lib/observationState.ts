/** HTTP 성공 응답에서도 데이터가 없거나 API가 실패를 반환하면 조회 오류로 처리한다. */
export function requireObservationData<T>(response: { success: boolean; data?: T | null }): T {
    if (!response.success || response.data == null) throw new Error('조회 응답을 확인할 수 없습니다.');
    return response.data;
}

/** 조회 오류와 검색 범위에 따른 빈 결과의 의미를 구분한다. */
export function observationState(options: {
    isError: boolean;
    isPending: boolean;
    total: number;
    visible: number;
    filtered?: boolean;
}) {
    if (options.isError) return 'error';
    if (options.isPending) return 'loading';
    if (options.visible > 0) return 'ready';
    if (options.filtered) return 'filtered-empty';
    return options.total === 0 ? 'empty' : 'page-empty';
}

/** 평가 건수가 없으면 서버의 기본 0도 미확정으로 처리한다. */
export function evaluatedMetric(value: number | null | undefined, evaluated: number): number | null {
    return evaluated > 0 && typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** 차트, 표, 요약에서 미확정 값은 같은 기호로 표시한다. */
export function formatSignalMetric(value: number | null, unit: 'rate' | 'return' | 'rounded-rate'): string {
    if (value === null) return '—';
    if (unit === 'return') return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
    if (unit === 'rounded-rate') return `${Math.round(value * 100)}%`;
    return `${(value * 100).toFixed(1)}%`;
}
