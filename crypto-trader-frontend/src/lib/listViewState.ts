/** 조회 오류와 성공한 빈 목록을 구분하고, 갱신 오류에서 기존 목록은 유지한다. */
export function getListViewState({
  total,
  visible = total,
  isError,
}: {
  total: number | undefined;
  visible?: number;
  isError: boolean;
}): 'loading' | 'error' | 'empty' | 'filtered-empty' | 'ready' {
  if (total === undefined) return isError ? 'error' : 'loading';
  if (total === 0) return 'empty';
  if (visible === 0) return 'filtered-empty';
  return 'ready';
}
