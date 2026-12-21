'use client';

import { usePathname } from 'next/navigation';
import { cn } from '@/lib/utils';

interface MainContentProps {
  children: React.ReactNode;
}

/**
 * 토스/업비트 스타일 모던 미니멀 중앙 정렬 메인 컨테이너.
 * 상단 고정 네비게이션(데스크톱 h-16 + 보조 서브바 h-10, 모바일 h-14 + 하단 탭바 h-14) 여백을 일괄 보장한다.
 */
export function MainContent({ children }: MainContentProps) {
  const pathname = usePathname();
  const hasSubBar = pathname.startsWith('/trading') || pathname.startsWith('/account') || pathname.startsWith('/paper-trading');

  return (
    <main
      className={cn(
        'flex-1 w-full min-w-0 min-h-screen overflow-x-clip outline-none transition-colors',
        'pt-[calc(3.5rem+1rem)] pb-[calc(3.5rem+1.5rem+env(safe-area-inset-bottom))]',
        hasSubBar ? 'lg:pt-[calc(6.5rem+1.5rem)]' : 'lg:pt-[calc(4rem+1.5rem)]',
        'lg:pb-12 px-4 sm:px-6 lg:px-8'
      )}
    >
      <div className="mx-auto w-full max-w-6xl">
        {children}
      </div>
    </main>
  );
}
