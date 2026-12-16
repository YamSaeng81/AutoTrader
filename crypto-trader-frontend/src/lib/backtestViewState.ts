export function backtestDetailState({ isPending, isError, error, data }: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data: unknown;
}) {
    if (isPending) return 'loading';
    if (isError) {
        const response = (error as {
            response?: { status?: number; data?: { error?: { code?: string; message?: string } } };
        } | null)?.response;
        const apiError = response?.data?.error;
        // 현재 서버는 존재하지 않는 ID에 BAD_REQUEST를 반환하기도 한다.
        const missingRun = response?.status === 400 && apiError?.code === 'BAD_REQUEST'
            && typeof apiError.message === 'string' && /^백테스트 결과 없음: id=\d+$/.test(apiError.message);
        return response?.status === 404 || missingRun ? 'missing' : 'error';
    }
    return data == null ? 'missing' : 'ready';
}

export function schedulerConfigState({ isPending, isError, data }: {
    isPending: boolean;
    isError: boolean;
    data: unknown;
}) {
    if (isPending) return 'loading';
    return isError || data == null ? 'error' : 'ready';
}
