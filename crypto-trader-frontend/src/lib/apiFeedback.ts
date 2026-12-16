import { isAxiosError } from 'axios';

export function apiErrorMessage(error: unknown, fallback: string): string {
    if (isAxiosError(error)) {
        const data = error.response?.data;
        const message = data?.error?.message ?? data?.message;
        return typeof message === 'string' && message.trim() ? message : fallback;
    }
    return error instanceof Error && error.message ? error.message : fallback;
}

export function requireApiSuccess<T extends { success: boolean; error: { message: string } | null }>(
    response: T, fallback: string,
): T {
    if (!response.success) throw new Error(response.error?.message || fallback);
    return response;
}
