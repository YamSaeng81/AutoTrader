'use client';

import { useQuery } from '@tanstack/react-query';
import { entryPauseApi } from '@/lib/api';
import { ENTRY_PAUSE_QUERY_KEY, getEntryPauseFallback, parseEntryPauseStatus } from '@/lib/entryPause';

export function useEntryPauseStatus() {
  return useQuery({
    queryKey: ENTRY_PAUSE_QUERY_KEY,
    queryFn: async ({ signal }) => {
      try {
        return parseEntryPauseStatus(await entryPauseApi.get(signal));
      } catch (error) {
        const fallback = getEntryPauseFallback(error);
        if (fallback) return fallback;
        throw error;
      }
    },
    retry: false,
    refetchInterval: 30_000,
  });
}
