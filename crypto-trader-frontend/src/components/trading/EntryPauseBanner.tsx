'use client';

import { useId, useRef, useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { entryPauseApi } from '@/lib/api';
import {
  ENTRY_PAUSE_QUERY_KEY as queryKey, ENTRY_PAUSE_SCOPE,
  formatEntryPauseUpdatedAt, getEntryPauseFallback, getEntryPauseSourceInfo,
  parseEntryPauseStatus, validateEntryPauseReason,
} from '@/lib/entryPause';
import type { EntryPauseStatus } from '@/lib/types';
import { useEntryPauseStatus } from '@/lib/useEntryPauseStatus';

const panel = 'rounded-xl border px-4 py-3';
const neutral = 'border-slate-300 bg-slate-50 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100';
const warning = 'border-red-700 bg-red-50 text-red-950 dark:border-red-400 dark:bg-red-950 dark:text-red-100';
const button = 'rounded-lg px-4 py-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed disabled:opacity-60';
const primary = 'bg-blue-800 text-white hover:bg-blue-900 dark:bg-blue-300 dark:text-blue-950 dark:hover:bg-blue-200';
const danger = 'bg-red-800 text-white hover:bg-red-900 dark:bg-red-300 dark:text-red-950 dark:hover:bg-red-200';

export function EntryPauseBanner() {
  const queryClient = useQueryClient();
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const detailsId = useId();
  const [confirmation, setConfirmation] = useState<EntryPauseStatus | null>(null);
  const [reason, setReason] = useState('');
  const statusQuery = useEntryPauseStatus();
  const mutation = useMutation({
    mutationFn: async ({ paused, reason }: { paused: boolean; reason: string }) =>
      parseEntryPauseStatus(await (paused
        ? entryPauseApi.resume(reason ? { reason } : {})
        : entryPauseApi.pause({ reason }))),
    retry: false,
    onMutate: () => queryClient.cancelQueries({ queryKey }),
    onSuccess: async (status) => {
      await queryClient.cancelQueries({ queryKey });
      queryClient.setQueryData(queryKey, status);
    },
    onError: async (error) => {
      const fallback = getEntryPauseFallback(error);
      if (fallback) {
        await queryClient.cancelQueries({ queryKey });
        queryClient.setQueryData(queryKey, fallback);
      } else {
        await queryClient.invalidateQueries({ queryKey });
      }
    },
    onSettled: () => dialog.current?.close(),
  });

  const status = statusQuery.isError ? undefined : statusQuery.data;
  const validation = validateEntryPauseReason(reason, confirmation?.paused === false);
  const confirmationChanged = confirmation !== status;
  const confirmSource = getEntryPauseSourceInfo(confirmation?.source ?? null);
  const confirmLabel = confirmation?.paused ? '신규 진입 재개' : '신규 진입 일시중지';

  function openConfirmation(current: EntryPauseStatus) {
    mutation.reset();
    setReason('');
    setConfirmation(current);
    dialog.current?.showModal();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!confirmation || confirmationChanged || mutation.isPending || !validation.valid) return;
    mutation.mutate({ paused: confirmation.paused, reason: validation.reason });
  }

  return (
    <>
      {typeof status === 'string' ? (
        <p role="status" className={`${panel} ${neutral} text-sm`}>{status}</p>
      ) : status ? (
        <section aria-label="실자금 신규 진입 제어" className={`${panel} ${status.paused ? warning : neutral}`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            {status.paused ? (
              <h2 className="text-base font-bold">실자금 신규 진입 일시중지 중</h2>
            ) : (
              <span className="rounded-full border border-emerald-700 bg-emerald-100 px-3 py-1 text-sm font-semibold text-emerald-950 dark:border-emerald-400 dark:bg-emerald-950 dark:text-emerald-100">
                신규 진입 허용 중
              </span>
            )}
            <button type="button" className={`${button} ${status.paused ? danger : primary}`}
              disabled={mutation.isPending} onClick={() => openConfirmation(status)}>
              {status.paused ? '신규 진입 재개' : '신규 진입 일시중지'}
            </button>
          </div>
          {status.paused && (
            <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
              <div><dt className="font-semibold">사유</dt><dd className="whitespace-pre-wrap break-all">{status.reason ?? '—'}</dd></div>
              <div><dt className="font-semibold">출처</dt><dd>{getEntryPauseSourceInfo(status.source).label}</dd></div>
              <div><dt className="font-semibold">설정자</dt><dd className="break-all">{status.updatedBy ?? '—'}</dd></div>
              <div><dt className="font-semibold">설정 시각</dt><dd>{formatEntryPauseUpdatedAt(status.updatedAt)}</dd></div>
            </dl>
          )}
          {mutation.isError && (
            <p role="alert" className="mt-2 text-sm font-semibold">변경 요청 결과를 확인할 수 없습니다. 위 상태를 확인하세요.</p>
          )}
        </section>
      ) : (
        <div role="status" className={`${panel} ${neutral} flex flex-wrap items-center justify-between gap-2 text-sm`}>
          {statusQuery.isError ? (
            <>
              <span>신규 진입 상태를 확인할 수 없습니다.</span>
              <button type="button" className={`${button} ${primary}`}
                disabled={statusQuery.isFetching} onClick={() => void statusQuery.refetch()}>다시 조회</button>
            </>
          ) : '신규 진입 상태를 불러오는 중입니다.'}
        </div>
      )}

      <dialog ref={dialog} aria-labelledby={titleId} aria-describedby={detailsId}
        className={`m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg rounded-xl border p-5 shadow-2xl backdrop:bg-black/65 ${neutral}`}
        onCancel={(event) => { if (mutation.isPending) event.preventDefault(); }}
        onClose={() => setConfirmation(null)}>
        <form className="space-y-4" onSubmit={submit}>
          <h2 id={titleId} className="text-lg font-bold">{confirmLabel}</h2>
          <p id={detailsId} className={confirmation?.source === 'CALENDAR_MONTH_LOSS' && confirmation.paused
            ? `${panel} ${warning} text-sm font-semibold` : 'text-sm'}>
            {confirmation?.paused ? confirmSource.resumeMessage : ENTRY_PAUSE_SCOPE}
          </p>
          <label className="block text-sm font-semibold">
            사유 {confirmation?.paused ? '(선택)' : '(필수)'}
            <textarea className={`mt-1 block w-full rounded-lg border p-2 font-normal ${neutral}`}
              rows={3} value={reason} required={confirmation?.paused === false}
              disabled={mutation.isPending} onChange={(event) => setReason(event.target.value)} />
          </label>
          {!validation.valid && reason.length > 0 && <p role="alert" className="text-sm font-semibold">{validation.message}</p>}
          {confirmationChanged && <p role="status" className="text-sm">상태가 바뀌었습니다. 창을 닫고 다시 확인하세요.</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className={`${button} border ${neutral}`}
              disabled={mutation.isPending} onClick={() => dialog.current?.close()}>취소</button>
            <button type="submit" className={`${button} ${danger}`}
              disabled={!validation.valid || confirmationChanged || mutation.isPending}>
              {mutation.isPending ? '처리 중…' : confirmLabel}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
