export function AdminFeedback({ message, ok = false, retry, retrying }: {
    message: string;
    ok?: boolean;
    retry?: () => void;
    retrying?: boolean;
}) {
    return (
        <div role={ok ? 'status' : 'alert'} className={`flex flex-wrap items-center gap-3 rounded-lg px-3 py-2 text-sm [overflow-wrap:anywhere] ${
            ok ? 'bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-300'
                : 'bg-red-50 text-red-800 dark:bg-red-950 dark:text-red-300'
        }`}>
            <p>{message}</p>
            {retry && <button type="button" className="font-semibold underline" onClick={retry} disabled={retrying}>재시도</button>}
        </div>
    );
}
