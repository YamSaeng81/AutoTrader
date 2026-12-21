'use client';
import { useEffect, useState } from 'react';
import { usePathname } from 'next/navigation';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Sidebar } from '@/components/layout/Sidebar';
import { MobileNav } from '@/components/layout/MobileNav';
import { ThemeProvider } from '@/components/layout/ThemeProvider';
import { MainContent } from '@/components/layout/MainContent';
import './globals.css';

/**
 * 첫 페인트 전에 <html> 의 dark 클래스를 확정하는 블로킹 스크립트.
 * 라이트/다크 전환 시 첫 프레임 깜빡임을 방지한다.
 */
const THEME_INIT_SCRIPT = `
(function () {
  try {
    var t = localStorage.getItem('theme');
    if (t !== 'light' && t !== 'dark') t = 'dark';
    document.documentElement.classList.toggle('dark', t === 'dark');
  } catch (e) {
    document.documentElement.classList.add('dark');
  }
})();
`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isLoginPage = pathname === '/login';
  const [queryClient] = useState(() => new QueryClient({
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        retry: 1,
      },
    },
  }));
  const [mockReady, setMockReady] = useState(
    process.env.NODE_ENV !== 'development' || process.env.NEXT_PUBLIC_USE_MOCK !== 'true'
  );

  useEffect(() => {
    if (process.env.NODE_ENV === 'development' && process.env.NEXT_PUBLIC_USE_MOCK === 'true') {
      import('@/mocks/browser').then(({ worker }) => {
        worker.start({ onUnhandledRequest: 'bypass' }).then(() => {
          setMockReady(true);
        });
      });
    }
  }, []);

  return (
    <html lang="ko" suppressHydrationWarning>
      <body className="bg-[#f2f4f6] dark:bg-[#101116] text-[#191f28] dark:text-[#f3f5f8] font-sans antialiased transition-colors">
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
        <ThemeProvider>
        <QueryClientProvider client={queryClient}>
          {mockReady ? (
            isLoginPage ? children : (
              <div className="min-h-screen flex flex-col">
                <Sidebar />
                <MobileNav />
                <MainContent>{children}</MainContent>
              </div>
            )
          ) : (
            <div className="flex h-screen w-full items-center justify-center bg-[#f2f4f6] dark:bg-[#101116]">
              <div className="flex flex-col items-center gap-4">
                <div className="w-8 h-8 rounded-full border-4 border-[#3182f6] border-t-transparent animate-spin" />
                <div className="text-slate-500 text-sm font-medium">초기화 중...</div>
              </div>
            </div>
          )}
        </QueryClientProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
