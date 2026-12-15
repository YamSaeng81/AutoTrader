import type { ApiResponse, LiveTradingSession } from './types';

export function requireTradingSessions(response: ApiResponse<LiveTradingSession[]> | undefined): LiveTradingSession[] {
  if (response?.success && Array.isArray(response.data)) return response.data;
  throw new Error(response?.error?.message || '세션 목록 응답을 확인할 수 없습니다.');
}

/** 실자금과 모드 미확인 세션을 차단하고, 확인된 PAPER의 시작 전·종료 상태만 허용한다. */
export function sessionDeleteBlock(mode: unknown, status: unknown): string | null {
  if (mode === 'REAL') return '삭제 불가 — REAL 실자금 세션은 원장 보존 대상';
  if (mode !== 'PAPER') return '삭제 불가 — 자금 모드 미확인(실자금일 수 있음)';
  if (status !== 'CREATED' && status !== 'STOPPED' && status !== 'EMERGENCY_STOPPED') return '삭제 불가 — 시작 전·종료 상태가 아님';
  return null;
}

/** 확인창을 연 뒤 세션이 사라지거나 상태가 바뀌면 최신 목록으로 삭제를 차단한다. */
export function getHistoryDeleteBlock(
  sessions: readonly Pick<LiveTradingSession, 'id' | 'sessionType' | 'status'>[] | undefined,
  id: number,
): string | null {
  const session = sessions?.find(row => row.id === id);
  return session
    ? sessionDeleteBlock(session.sessionType, session.status)
    : '최신 목록에서 해당 세션을 확인할 수 없습니다. 이력을 새로고침해 주세요.';
}

/** HTTP 오류의 서버 거절 사유, 일반 오류 메시지, 기본 문구 순으로 선택한다. */
export function historyErrorMessage(error: unknown, fallback: string): string {
  if (error && typeof error === 'object' && 'response' in error) {
    const response = error.response;
    if (response && typeof response === 'object' && 'data' in response) {
      const data = response.data;
      if (data && typeof data === 'object') {
        const detail = 'error' in data && data.error && typeof data.error === 'object'
          ? data.error
          : data;
        if ('message' in detail && typeof detail.message === 'string' && detail.message.trim()) {
          return detail.message.trim();
        }
      }
    }
  }
  if (error instanceof Error && error.message.trim()) return error.message.trim();
  return fallback;
}
