'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
    LineChart, Moon, Sun, LogOut, ChevronDown, Grid2X2,
} from 'lucide-react';
import { useTheme } from './ThemeProvider';
import { cn } from '@/lib/utils';
import { navGroups, isItemActive } from './navConfig';

export { cn };

type TopTabKey = 'home' | 'live' | 'paper' | 'more';

const LIVE_SUB_LINKS = [
    { href: '/trading', label: '고정코인 LIVE' },
    { href: '/trading/dynamic', label: '동적 멀티코인' },
    { href: '/account', label: '계좌 현황' },
    { href: '/trading/history', label: '실전 이력' },
    { href: '/trading/risk', label: '리스크 설정' },
];

const PAPER_SUB_LINKS = [
    { href: '/paper-trading', label: '모의투자 세션' },
    { href: '/paper-trading/forward', label: '전향 비교 보드' },
    { href: '/paper-trading/history', label: '모의 이력' },
    { href: '/backtest', label: '백테스트' },
    { href: '/backtest/compare', label: '전략 비교' },
];

function resolveTopTab(pathname: string): TopTabKey {
    if (pathname === '/') return 'home';
    if (pathname.startsWith('/trading') || pathname.startsWith('/account')) return 'live';
    if (pathname.startsWith('/paper-trading')) return 'paper';
    return 'more';
}

/**
 * 데스크톱(lg 이상) 전용 토스/업비트 스타일 초미니멀 상단 네비게이션 바.
 * 기존 export 이름(Sidebar)을 유지해 하위 호환성을 보존하며,
 * 핵심 4탭(홈 · 실전매매 · 모의투자 · 분석·설정 허브)으로 1뎁스 복잡도를 크게 낮춘다.
 */
export function Sidebar() {
    const pathname = usePathname();
    const { theme, toggle } = useTheme();
    const router = useRouter();
    const [hubOpen, setHubOpen] = useState(false);
    const hubRef = useRef<HTMLDivElement | null>(null);

    const activeTab = resolveTopTab(pathname);

    // 경로 이동 시 드롭다운 자동 닫기
    const [lastPath, setLastPath] = useState(pathname);
    if (lastPath !== pathname) {
        setLastPath(pathname);
        if (hubOpen) setHubOpen(false);
    }

    useEffect(() => {
        if (!hubOpen) return;
        const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setHubOpen(false); };
        const onClick = (e: MouseEvent) => {
            if (hubRef.current && !hubRef.current.contains(e.target as Node)) {
                setHubOpen(false);
            }
        };
        window.addEventListener('keydown', onKey);
        window.addEventListener('mousedown', onClick);
        return () => {
            window.removeEventListener('keydown', onKey);
            window.removeEventListener('mousedown', onClick);
        };
    }, [hubOpen]);

    const handleLogout = async () => {
        await fetch('/api/auth/logout', { method: 'POST' });
        router.push('/login');
        router.refresh();
    };

    const subLinks = activeTab === 'live' ? LIVE_SUB_LINKS : activeTab === 'paper' ? PAPER_SUB_LINKS : null;

    return (
        <header
            ref={hubRef}
            className="hidden lg:block fixed top-0 inset-x-0 z-40 bg-white/92 dark:bg-[#181a21]/92 backdrop-blur-md border-b border-[#e5e8eb] dark:border-[#282c38] transition-colors"
        >
            <div className="mx-auto max-w-6xl h-16 px-8 flex items-center justify-between gap-6">
                {/* 브랜드 */}
                <Link href="/" className="flex items-center gap-2.5 shrink-0 group">
                    <div className="w-8 h-8 rounded-xl bg-[#3182f6] flex items-center justify-center shadow-sm shadow-[#3182f6]/25">
                        <LineChart className="w-4 h-4 text-white" />
                    </div>
                    <span className="text-[15px] font-bold tracking-tight text-[#191f28] dark:text-[#f3f5f8]">
                        Crypto Trader
                    </span>
                </Link>

                {/* 중앙 핵심 4탭 Pill */}
                <nav
                    aria-label="주 메뉴"
                    className="flex items-center gap-1 p-1 rounded-xl bg-[#f2f4f6] dark:bg-[#20232d]"
                >
                    <Link
                        href="/"
                        aria-current={activeTab === 'home' ? 'page' : undefined}
                        className={cn(
                            'px-4 py-1.5 rounded-lg text-[13.5px] font-semibold transition-all',
                            activeTab === 'home'
                                ? 'bg-white dark:bg-[#181a21] text-[#191f28] dark:text-[#f3f5f8] shadow-xs'
                                : 'text-[#4e5968] dark:text-[#b0b8c5] hover:text-[#191f28] dark:hover:text-white'
                        )}
                    >
                        홈
                    </Link>
                    <Link
                        href="/trading"
                        aria-current={activeTab === 'live' ? 'page' : undefined}
                        className={cn(
                            'px-4 py-1.5 rounded-lg text-[13.5px] font-semibold transition-all',
                            activeTab === 'live'
                                ? 'bg-white dark:bg-[#181a21] text-[#191f28] dark:text-[#f3f5f8] shadow-xs'
                                : 'text-[#4e5968] dark:text-[#b0b8c5] hover:text-[#191f28] dark:hover:text-white'
                        )}
                    >
                        실전매매
                    </Link>
                    <Link
                        href="/paper-trading"
                        aria-current={activeTab === 'paper' ? 'page' : undefined}
                        className={cn(
                            'px-4 py-1.5 rounded-lg text-[13.5px] font-semibold transition-all',
                            activeTab === 'paper'
                                ? 'bg-white dark:bg-[#181a21] text-[#191f28] dark:text-[#f3f5f8] shadow-xs'
                                : 'text-[#4e5968] dark:text-[#b0b8c5] hover:text-[#191f28] dark:hover:text-white'
                        )}
                    >
                        모의투자
                    </Link>
                    <button
                        type="button"
                        onClick={() => setHubOpen(prev => !prev)}
                        aria-expanded={hubOpen}
                        className={cn(
                            'inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-[13.5px] font-semibold transition-all cursor-pointer',
                            activeTab === 'more' || hubOpen
                                ? 'bg-white dark:bg-[#181a21] text-[#191f28] dark:text-[#f3f5f8] shadow-xs'
                                : 'text-[#4e5968] dark:text-[#b0b8c5] hover:text-[#191f28] dark:hover:text-white'
                        )}
                    >
                        <Grid2X2 className="w-3.5 h-3.5" />
                        <span>분석 · 설정</span>
                        <ChevronDown className={cn('w-3.5 h-3.5 transition-transform', hubOpen && 'rotate-180')} />
                    </button>
                </nav>

                {/* 우측 유틸 */}
                <div className="flex items-center gap-2 shrink-0">
                    <button
                        type="button"
                        onClick={toggle}
                        aria-label={theme === 'dark' ? '라이트 모드로 전환' : '다크 모드로 전환'}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#20232d] text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f9fafb] dark:hover:bg-[#282c38] transition-colors cursor-pointer"
                    >
                        {theme === 'dark' ? <Sun className="w-3.5 h-3.5 text-amber-400" /> : <Moon className="w-3.5 h-3.5 text-[#4e5968]" />}
                        <span>{theme === 'dark' ? '라이트' : '다크'}</span>
                    </button>
                    <button
                        type="button"
                        onClick={handleLogout}
                        aria-label="로그아웃"
                        title="로그아웃"
                        className="p-2 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] text-[#8b95a1] hover:text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/30 transition-colors cursor-pointer"
                    >
                        <LogOut className="w-4 h-4" />
                    </button>
                </div>
            </div>

            {/* 2뎁스 보조 서브바 (실전매매 · 모의투자 진입 시에만 심플하게 표시) */}
            {subLinks && !hubOpen && (
                <div className="border-t border-[#f2f4f6] dark:border-[#222632] bg-[#f9fafb]/90 dark:bg-[#14161c]/90">
                    <div className="mx-auto max-w-6xl px-8 h-10 flex items-center gap-1 overflow-x-auto">
                        {subLinks.map(link => {
                            const active = link.href === '/trading'
                                ? pathname === '/trading' || (/^\/trading\/\d+/.test(pathname))
                                : link.href === '/paper-trading'
                                    ? pathname === '/paper-trading' || (/^\/paper-trading\/\d+/.test(pathname))
                                    : pathname === link.href || pathname.startsWith(link.href + '/');
                            return (
                                <Link
                                    key={link.href}
                                    href={link.href}
                                    className={cn(
                                        'px-3 py-1 rounded-lg text-xs font-semibold whitespace-nowrap transition-colors',
                                        active
                                            ? 'text-[#3182f6] dark:text-[#4b94ff] bg-[#e8f3ff] dark:bg-[#4b94ff]/15'
                                            : 'text-[#4e5968] dark:text-[#8b95a1] hover:text-[#191f28] dark:hover:text-[#f3f5f8]'
                                    )}
                                >
                                    {link.label}
                                </Link>
                            );
                        })}
                    </div>
                </div>
            )}

            {/* 2뎁스 전체 메뉴 허브 패널 ('분석 · 설정' 클릭 시 표시) */}
            {hubOpen && (
                <div
                    role="dialog"
                    aria-label="분석 및 설정 전체 메뉴"
                    className="border-t border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] shadow-xl animate-[fadeIn_.15s_ease-out]"
                >
                    <div className="mx-auto max-w-6xl px-8 py-6 grid grid-cols-5 gap-6">
                        {navGroups.map(group => {
                            const GroupIcon = group.icon;
                            return (
                                <div key={group.label} className="space-y-2">
                                    <div className="flex items-center gap-1.5 text-xs font-bold text-[#8b95a1] dark:text-[#6e7787] px-2">
                                        <GroupIcon className="w-3.5 h-3.5" />
                                        <span>{group.label}</span>
                                    </div>
                                    <div className="space-y-0.5">
                                        {group.items.map(item => {
                                            const Icon = item.icon;
                                            const active = isItemActive(item, pathname);
                                            return (
                                                <Link
                                                    key={item.href}
                                                    href={item.href}
                                                    onClick={() => setHubOpen(false)}
                                                    className={cn(
                                                        'flex items-center gap-2 px-2.5 py-2 rounded-xl text-[13px] font-medium transition-colors',
                                                        active
                                                            ? 'bg-[#e8f3ff] dark:bg-[#4b94ff]/15 text-[#3182f6] dark:text-[#4b94ff] font-semibold'
                                                            : 'text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] hover:text-[#191f28] dark:hover:text-white'
                                                    )}
                                                >
                                                    <Icon className="w-3.5 h-3.5 shrink-0 opacity-75" />
                                                    <span className="truncate">{item.label}</span>
                                                </Link>
                                            );
                                        })}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                </div>
            )}
        </header>
    );
}
