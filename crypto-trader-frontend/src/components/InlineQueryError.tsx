export function InlineQueryError({ message, retry, fetching }: {
    message: string;
    retry: () => void;
    fetching: boolean;
}) {
    return (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-rose-700 bg-rose-50 p-3 text-sm text-rose-900 dark:border-rose-400 dark:bg-rose-950 dark:text-rose-200">
            <p role="alert">{message}</p>
            <button type="button" onClick={retry} disabled={fetching}
                className="rounded-md border border-current px-3 py-1 font-semibold hover:bg-rose-100 disabled:opacity-60 dark:hover:bg-rose-900">
                {fetching ? '다시 불러오는 중…' : '재시도'}
            </button>
        </div>
    );
}
