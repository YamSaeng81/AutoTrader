import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { strategyApi } from '@/lib/api';
import { requireApiSuccess } from '@/lib/apiFeedback';

// ─── Query Keys ──────────────────────────────────────────────────────────────
export const strategyKeys = {
  all: ['strategies'] as const,
  lists: () => [...strategyKeys.all, 'list'] as const,
  detail: (name: string) => [...strategyKeys.all, name] as const,
};

// ─── 전략 목록 조회 ────────────────────────────────────────────────────────────
export function useStrategies() {
  return useQuery({
    queryKey: strategyKeys.all,
    queryFn: async () => requireApiSuccess(await strategyApi.list(), '전략 목록을 불러오지 못했습니다.'),
    select: (res) => res?.data ?? [],
  });
}

// ─── 전략 타입 활성화 여부 토글 mutation ──────────────────────────────────────
export function useToggleStrategyActive() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => requireApiSuccess(
      await strategyApi.toggleActive(name), '전략 활성 상태를 변경하지 못했습니다.',
    ),
    onSuccess: async ({ data: updated }, name) => {
      if (updated) {
        await queryClient.cancelQueries({ queryKey: strategyKeys.all, exact: true });
        queryClient.setQueryData<Awaited<ReturnType<typeof strategyApi.list>>>(strategyKeys.all, current =>
          current?.data
            ? { ...current, data: current.data.map(strategy => strategy.name === name ? updated : strategy) }
            : current,
        );
      }
      await queryClient.invalidateQueries({ queryKey: strategyKeys.all });
    },
  });
}
