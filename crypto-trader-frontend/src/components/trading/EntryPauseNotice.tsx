'use client';

import Link from 'next/link';
import { formatEntryPauseUpdatedAt, getActiveEntryPause, getEntryPauseSourceInfo } from '@/lib/entryPause';
import { useEntryPauseStatus } from '@/lib/useEntryPauseStatus';

export function EntryPauseNotice() {
  const status = getActiveEntryPause(useEntryPauseStatus());
  if (!status) return null;

  const source = status.source === 'MANUAL' ? '수동 일시중지' : getEntryPauseSourceInfo(status.source).label;

  return (
    <section aria-label="실자금 신규 진입 일시중지" className="rounded-lg border border-red-700 bg-red-50 px-4 py-3 text-sm text-red-950 dark:border-red-400 dark:bg-red-950 dark:text-red-100">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="font-bold">신규 진입 일시중지 · {source}</h2>
        <Link href="/trading" className="font-semibold underline underline-offset-2">진입 제어 화면</Link>
      </div>
      <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
        <div className="min-w-0"><dt className="inline font-semibold">사유</dt>{' '}<dd className="inline whitespace-pre-wrap wrap-anywhere">{status.reason ?? '—'}</dd></div>
        <div><dt className="inline font-semibold">설정 시각</dt>{' '}<dd className="inline">{formatEntryPauseUpdatedAt(status.updatedAt)}</dd></div>
      </dl>
      <p className="mt-1">실자금 신규 매수만 차단 중이며 기존 보유의 손절·청산·추적은 정상 유지됩니다</p>
    </section>
  );
}
