export function ObservationQueryError({ message, retry, fetching }: {
    message: string;
    retry: () => void;
    fetching: boolean;
}) {
    return (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-950 dark:text-rose-200">
            <p role="alert">{message}</p>
            <button type="button" onClick={retry} disabled={fetching} className="rounded-lg border border-rose-500 px-3 py-1.5 font-semibold hover:bg-rose-100 dark:hover:bg-rose-900">
                {fetching ? '조회 중…' : '다시 조회'}
            </button>
        </div>
    );
}
