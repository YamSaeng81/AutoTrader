'use client';
import { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';

export default function LoginPage() {
  const submitLock = useRef(false);
  const router = useRouter();
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitLock.current) return;
    submitLock.current = true;
    setError('');
    setLoading(true);

    let navigating = false;
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      });

      if (res.ok) {
        router.push('/');
        router.refresh();
        navigating = true;
      } else {
        const data = await res.json().catch(() => null);
        setError(typeof data?.error === 'string' && data.error.trim() ? data.error : '로그인 실패');
      }
    } catch {
      setError('서버 연결 오류');
    } finally {
      if (!navigating) {
        submitLock.current = false;
        setLoading(false);
      }
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 dark:bg-slate-950">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <div className="mb-3 text-3xl">📈</div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-slate-100">CryptoAutoTrader</h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">비밀번호를 입력하세요</p>
        </div>

        <form onSubmit={handleSubmit} className="rounded-xl bg-white border border-slate-500 dark:bg-slate-900 p-6 shadow-xl">
          <div className="mb-4">
            <label htmlFor="login-password" className="mb-1.5 block text-sm font-medium text-slate-700 dark:text-slate-200">
              비밀번호
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-500 bg-slate-50 dark:bg-slate-800 px-3 py-2.5 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-600 dark:placeholder:text-slate-300 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              placeholder="••••••••"
              autoFocus
              required
            />
          </div>

          {error && (
            <p role="alert" className="mb-3 rounded-lg border border-rose-700 bg-rose-50 px-3 py-2 text-sm text-rose-900 dark:border-rose-400 dark:bg-rose-950 dark:text-rose-200">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-indigo-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-800 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? '확인 중...' : '로그인'}
          </button>
        </form>
      </div>
    </div>
  );
}
