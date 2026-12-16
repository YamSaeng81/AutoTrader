"use client";

import { useEffect, useId, useRef, type ReactNode, type RefObject } from 'react';

export function AccessibleDialog({ title, children, onClose, busy, wide, focusFallback }: {
    title: string;
    children: ReactNode;
    onClose: () => void;
    busy?: boolean;
    wide?: boolean;
    focusFallback?: RefObject<HTMLElement | null>;
}) {
    const ref = useRef<HTMLDialogElement>(null);
    const titleId = useId();

    useEffect(() => {
        const dialog = ref.current;
        const opener = document.activeElement;
        const fallback = focusFallback?.current;
        const previousOverflow = document.body.style.overflow;
        dialog?.showModal();
        document.body.style.overflow = 'hidden';
        return () => {
            dialog?.close();
            document.body.style.overflow = previousOverflow;
            if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
            if (document.activeElement !== opener) fallback?.focus();
        };
    }, [focusFallback]);

    return (
        <dialog ref={ref} role="dialog" aria-labelledby={titleId}
            onCancel={event => {
                event.preventDefault();
                if (!busy) onClose();
            }}
            onClick={event => {
                if (event.target === event.currentTarget && !busy) onClose();
            }}
            className={`m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] ${wide ? 'max-w-3xl' : 'max-w-md'} overflow-y-auto rounded-2xl bg-transparent text-slate-900 backdrop:bg-black/60 dark:text-slate-100`}
        >
            <div className="rounded-2xl border border-slate-500 bg-white p-4 sm:p-6 shadow-xl dark:border-slate-500 dark:bg-slate-900">
                <h2 id={titleId} className="mb-4 text-lg font-bold">{title}</h2>
                {children}
            </div>
        </dialog>
    );
}

export function ConfirmStopDialog({ message, onClose, onConfirm }: {
    message: string;
    onClose: () => void;
    onConfirm: () => void;
}) {
    return (
        <AccessibleDialog title="세션 정지 확인" onClose={onClose}>
            <p className="text-sm">{message}</p>
            <div className="mt-5 flex flex-wrap justify-end gap-2">
                <button type="button" onClick={onClose} className="rounded-lg bg-slate-100 px-4 py-2 dark:bg-slate-800">취소</button>
                <button type="button" onClick={onConfirm} className="rounded-lg bg-rose-700 px-4 py-2 text-white hover:bg-rose-800">정지</button>
            </div>
        </AccessibleDialog>
    );
}
