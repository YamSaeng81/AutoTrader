import { useRef, useState } from 'react';
import { apiErrorMessage } from '@/lib/apiFeedback';

export function useAdminAction() {
    const locked = useRef(false);
    const [pending, setPending] = useState(false);
    const [feedback, setFeedback] = useState<{ ok: boolean; message: string } | null>(null);

    async function run(action: () => Promise<string>, fallback: string) {
        if (locked.current) return;
        locked.current = true;
        setPending(true);
        setFeedback(null);
        try {
            setFeedback({ ok: true, message: await action() });
        } catch (error) {
            setFeedback({ ok: false, message: apiErrorMessage(error, fallback) });
        } finally {
            locked.current = false;
            setPending(false);
        }
    }

    function clear() {
        setFeedback(null);
    }

    return { pending, feedback, run, clear };
}
