import type { RefObject } from 'react';
import { AccessibleDialog } from '@/components/AccessibleDialog';

export function DeleteBacktestDialog({ message, busy, onClose, onDelete, focusFallback }: {
    message: string;
    busy: boolean;
    onClose: () => void;
    onDelete: () => void;
    focusFallback: RefObject<HTMLElement | null>;
}) {
    return (
        <AccessibleDialog title="삭제 확인" onClose={onClose} busy={busy} focusFallback={focusFallback}>
            <p className="text-sm">{message}</p>
            <div className="mt-5 flex flex-wrap justify-end gap-2">
                <button type="button" onClick={onClose} disabled={busy} className="rounded-lg border border-slate-500 px-4 py-2">취소</button>
                <button type="button" onClick={onDelete} disabled={busy} className="rounded-lg bg-rose-700 px-4 py-2 text-white hover:bg-rose-800 disabled:opacity-60">
                    {busy ? '삭제 중…' : '삭제'}
                </button>
            </div>
        </AccessibleDialog>
    );
}
