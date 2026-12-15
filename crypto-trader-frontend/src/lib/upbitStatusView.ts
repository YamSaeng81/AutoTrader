import type { ApiResponse } from './types';

export function classifyUpbitQuery<T>(
    response: ApiResponse<T> | undefined,
    { isError, isPending }: { isError: boolean; isPending: boolean },
) {
    if (isError || response?.success === false) return { state: 'error' } as const;
    if (isPending) return { state: 'loading' } as const;
    if (response?.data == null) return { state: 'empty' } as const;
    return { state: 'ready', data: response.data } as const;
}
