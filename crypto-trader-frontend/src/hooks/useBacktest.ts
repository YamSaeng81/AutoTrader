import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { requireObservationData } from '@/lib/observationState';
import { requireApiSuccess } from '@/lib/apiFeedback';
import { backtestApi } from '@/lib/api';
import type { TradeRecord, PageResponse } from '@/lib/types';

// ─── Query Keys ──────────────────────────────────────────────────────────────
export const backtestKeys = {
  all: ['backtest'] as const,
  lists: () => [...backtestKeys.all, 'list'] as const,
  detail: (id: string) => [...backtestKeys.all, id] as const,
  trades: (id: string, page?: number) => [...backtestKeys.all, id, 'trades', page ?? 0] as const,
  compare: (ids: string[]) => [...backtestKeys.all, 'compare', ids.join(',')] as const,
};

// ─── 백테스트 목록 조회 ────────────────────────────────────────────────────────
export function useBacktests() {
  return useQuery({
    queryKey: backtestKeys.lists(),
    queryFn: async () => requireObservationData(await backtestApi.list()),
  });
}

// ─── 백테스트 상세 조회 ────────────────────────────────────────────────────────
export function useBacktestDetail(id: string) {
  return useQuery({
    queryKey: backtestKeys.detail(id),
    queryFn: async () => {
      const response = await backtestApi.get(id);
      if (!response.success) throw new Error('백테스트 결과 조회에 실패했습니다.');
      return response;
    },
    enabled: !!id,
    select: (res) => res?.data ?? null,
  });
}

// ─── 백테스트 매매 기록 조회 ──────────────────────────────────────────────────
export function useBacktestTrades(id: string, page = 0) {
  return useQuery({
    queryKey: backtestKeys.trades(id, page),
    queryFn: async () => {
      const response = await backtestApi.trades(id, page);
      if (!response.success || !Array.isArray(response.data?.content)) {
        throw new Error('거래 내역 조회에 실패했습니다.');
      }
      return response;
    },
    enabled: !!id,
    select: (res) => (res?.data as unknown as PageResponse<TradeRecord>) ?? null,
  });
}

// ─── 백테스트 실행 mutation ────────────────────────────────────────────────────
export function useRunBacktest() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: backtestApi.run,
    onSuccess: (response) => {
      // 작업 접수 후 백엔드에서 실행하며, 완료 시 텔레그램 알림을 보낸다.
      if (response.success) {
        queryClient.invalidateQueries({ queryKey: backtestKeys.lists() });
      }
    },
  });
}

// ─── 백테스트 단건 삭제 mutation ──────────────────────────────────────────────
export function useDeleteBacktest() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: string | number) => requireApiSuccess(await backtestApi.delete(id), '삭제에 실패했습니다.'),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: backtestKeys.lists() }),
  });
}

// ─── 백테스트 다건 삭제 mutation ──────────────────────────────────────────────
export function useBulkDeleteBacktests() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (ids: (string | number)[]) => requireApiSuccess(await backtestApi.bulkDelete(ids), '일괄 삭제에 실패했습니다.'),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: backtestKeys.lists() }),
  });
}

// ─── 전략 비교 조회 ────────────────────────────────────────────────────────────
export function useCompareBacktests(ids: string[]) {
  return useQuery({
    queryKey: backtestKeys.compare(ids),
    queryFn: () => backtestApi.compare(ids),
    enabled: ids.length >= 2,
  });
}
