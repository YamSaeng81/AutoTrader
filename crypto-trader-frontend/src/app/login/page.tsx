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
    <div className="flex min-h-screen items-center justify-center bg-[#f2f4f6] px-4 dark:bg-[#101115]">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#3182f6]/10 text-3xl">📈</div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#191f28] dark:text-[#f3f5f8]">CryptoAutoTrader</h1>
          <p className="mt-1.5 text-sm text-[#8b95a1]">비밀번호를 입력하세요</p>
        </div>

        <form onSubmit={handleSubmit} className="rounded-3xl bg-white border border-[#e5e8eb]/80 dark:border-[#282c38] dark:bg-[#181a21] p-7 sm:p-8 shadow-[0_8px_32px_rgba(15,23,42,0.06)]">
          <div className="mb-4">
            <label htmlFor="login-password" className="mb-1.5 block text-sm font-semibold text-[#4e5968] dark:text-[#b0b8c1]">
              비밀번호
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              className="w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] dark:border-[#282c38] dark:bg-[#101115] px-4 py-3 text-sm text-[#191f28] dark:text-[#f3f5f8] placeholder:text-[#8b95a1] outline-none focus:border-[#3182f6] focus:ring-2 focus:ring-[#3182f6]/30"
              placeholder="••••••••"
              autoFocus
              required
            />
          </div>

          {error && (
            <p role="alert" className="mb-3 rounded-xl border border-rose-700 bg-rose-50 px-3 py-2 text-sm text-rose-900 dark:border-rose-400 dark:bg-rose-950 dark:text-rose-200">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl bg-[#3182f6] px-4 py-3 text-[15px] font-bold text-white hover:bg-[#1b64da] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? '확인 중...' : '로그인'}
          </button>
        </form>
      </div>
    </div>
  );
}
