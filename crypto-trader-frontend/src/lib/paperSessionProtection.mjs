export const PROTECTED_PAPER_MIN = 522;
export const PROTECTED_PAPER_MAX = 587;
/** @param {unknown} id */
export function isProtectedPaper(id) {
  return typeof id === 'number' && Number.isInteger(id) && id >= PROTECTED_PAPER_MIN && id <= PROTECTED_PAPER_MAX;
}

/** @param {unknown} id */
export function canStopPaperSession(id) {
  return typeof id === 'number' && Number.isSafeInteger(id) && id > 0 && !isProtectedPaper(id);
}

/** @template {{id: number, status: string}} T
 * @param {readonly T[]} sessions
 */
export function runningUnprotectedPaperSessions(sessions) {
  return sessions.filter(session => session.status === 'RUNNING' && canStopPaperSession(session.id));
}

/** @template T
 * @param {readonly number[]} ids
 * @param {(id: number) => Promise<T>} stop
 */
export async function stopSelectedPaperSessions(ids, stop) {
  if (ids.length === 0 || !ids.every(canStopPaperSession)) {
    throw new Error('중단할 세션 번호를 확인할 수 없습니다.');
  }
  return Promise.allSettled([...new Set(ids)].map(id => stop(id)));
}
