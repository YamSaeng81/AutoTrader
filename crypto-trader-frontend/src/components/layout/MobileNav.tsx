'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
    LineChart, LayoutDashboard, Menu, X, Moon, Sun, LogOut,
    ChevronDown, ChevronUp,
} from 'lucide-react';
import { useTheme } from './ThemeProvider';
import { cn } from '@/lib/utils';
import { navGroups, isItemActive, activeGroup, type NavGroup } from './navConfig';

function useCurrentTitle(pathname: string) {
    if (pathname === '/') return { group: null as string | null, item: '홈' };
    for (const g of navGroups) {
        const found = g.items.find(i => isItemActive(i, pathname));
        if (found) return { group: g.label, item: found.label };
    }
    return { group: null as string | null, item: 'Crypto Trader' };
}

/**
 * lg 미만 모바일 전용 토스/업비트 스타일 네비게이션.
 * 라이트/다크 테마를 동일하게 따르며 5개 그룹 시트와 전체 메뉴 드로어를 제공한다.
 */
export function MobileNav() {
    const pathname = usePathname();
    const router = useRouter();
    const { theme, toggle } = useTheme();

    const [drawerOpen, setDrawerOpen] = useState(false);
    const [sheetGroup, setSheetGroup] = useState<NavGroup | null>(null);
    const [openGroups, setOpenGroups] = useState<Set<string>>(
        () => new Set([activeGroup(pathname)?.label ?? navGroups[0].label])
    );

    const title = useCurrentTitle(pathname);
    const current = activeGroup(pathname);
    const anyOverlayOpen = drawerOpen || sheetGroup !== null;

    const closeAll = () => {
        setDrawerOpen(false);
        setSheetGroup(null);
    };

    const [lastPath, setLastPath] = useState(pathname);
    if (lastPath !== pathname) {
        setLastPath(pathname);
        if (drawerOpen) setDrawerOpen(false);
        if (sheetGroup) setSheetGroup(null);
    }

    useEffect(() => {
        if (!anyOverlayOpen) return;
        const prev = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closeAll(); };
        window.addEventListener('keydown', onKey);
        return () => {
            document.body.style.overflow = prev;
            window.removeEventListener('keydown', onKey);
        };
    }, [anyOverlayOpen]);

    const handleLogout = async () => {
        await fetch('/api/auth/logout', { method: 'POST' });
        router.push('/login');
        router.refresh();
    };

    const toggleGroup = (label: string) => {
        setOpenGroups(prev => {
            const next = new Set(prev);
            if (next.has(label)) next.delete(label);
            else next.add(label);
            return next;
        });
    };

    return (
        <>
            {/* 상단 앱바 */}
            <header className="lg:hidden fixed top-0 inset-x-0 z-40 h-14 bg-white/95 dark:bg-[#181a21]/95 backdrop-blur-md border-b border-[#e5e8eb] dark:border-[#282c38] flex items-center gap-2 px-2 pt-[env(safe-area-inset-top)]">
                <button
                    onClick={() => { setSheetGroup(null); setDrawerOpen(true); }}
                    aria-label="메뉴 열기"
                    className="p-2.5 rounded-xl text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] transition-colors"
                >
                    <Menu className="w-5 h-5" />
                </button>

                <Link href="/" className="flex items-center gap-2 min-w-0 flex-1">
                    <div className="w-7 h-7 rounded-lg bg-[#3182f6] flex items-center justify-center shrink-0">
                        <LineChart className="w-4 h-4 text-white" />
                    </div>
                    <div className="min-w-0">
                        {title.group && (
                            <p className="text-[10px] leading-tight text-[#8b95a1] truncate">{title.group}</p>
                        )}
                        <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8] leading-tight truncate">{title.item}</p>
                    </div>
                </Link>

                <button
                    onClick={toggle}
                    aria-label={theme === 'dark' ? '라이트 모드로 전환' : '다크 모드로 전환'}
                    className="p-2.5 rounded-xl text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] transition-colors shrink-0"
                >
                    {theme === 'dark' ? <Sun className="w-5 h-5 text-amber-400" /> : <Moon className="w-5 h-5" />}
                </button>
            </header>

            {anyOverlayOpen && (
                <div
                    onClick={closeAll}
                    className="lg:hidden fixed inset-0 z-40 bg-black/50 backdrop-blur-[2px]"
                    aria-hidden="true"
                />
            )}

            {/* 전체 메뉴 드로어 */}
            <div
                role="dialog"
                aria-modal="true"
                aria-label="전체 메뉴"
                aria-hidden={!drawerOpen}
                className={cn(
                    'lg:hidden fixed inset-y-0 left-0 z-50 w-[82%] max-w-[19rem] bg-white dark:bg-[#181a21] border-r border-[#e5e8eb] dark:border-[#282c38] flex flex-col shadow-2xl transition-transform duration-300 ease-out',
                    drawerOpen ? 'translate-x-0' : '-translate-x-full pointer-events-none'
                )}
            >
                <div className="flex items-center gap-3 px-4 h-14 border-b border-[#e5e8eb] dark:border-[#282c38] shrink-0 pt-[env(safe-area-inset-top)]">
                    <div className="w-7 h-7 rounded-lg bg-[#3182f6] flex items-center justify-center">
                        <LineChart className="w-4 h-4 text-white" />
                    </div>
                    <h2 className="flex-1 text-base font-bold text-[#191f28] dark:text-[#f3f5f8]">Crypto Trader</h2>
                    <button
                        onClick={closeAll}
                        aria-label="메뉴 닫기"
                        className="p-2 rounded-xl text-[#8b95a1] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d]"
                    >
                        <X className="w-5 h-5" />
                    </button>
                </div>

                <nav aria-label="전체 메뉴" className="flex-1 overflow-y-auto px-3 py-3 space-y-1 overscroll-contain">
                    <Link
                        href="/"
                        aria-current={pathname === '/' ? 'page' : undefined}
                        className={cn(
                            'flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold',
                            pathname === '/'
                                ? 'bg-[#e8f3ff] dark:bg-[#4b94ff]/15 text-[#3182f6] dark:text-[#4b94ff]'
                                : 'text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d]'
                        )}
                    >
                        <LayoutDashboard className="w-4 h-4" />
                        홈
                    </Link>

                    {navGroups.map(group => {
                        const GroupIcon = group.icon;
                        const isOpen = openGroups.has(group.label);
                        const hasActive = group.items.some(i => isItemActive(i, pathname));
                        return (
                            <div key={group.label}>
                                <button
                                    onClick={() => toggleGroup(group.label)}
                                    aria-expanded={isOpen}
                                    className={cn(
                                        'w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-semibold transition-colors',
                                        hasActive ? 'text-[#3182f6] dark:text-[#4b94ff]' : 'text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d]'
                                    )}
                                >
                                    <GroupIcon className="w-4 h-4 shrink-0" />
                                    <span className="flex-1 text-left">{group.label}</span>
                                    {isOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                                </button>

                                {isOpen && (
                                    <div className="ml-4 pl-3 border-l border-[#e5e8eb] dark:border-[#282c38] space-y-0.5 mb-1">
                                        {group.items.map(item => {
                                            const Icon = item.icon;
                                            const active = isItemActive(item, pathname);
                                            return (
                                                <Link
                                                    key={item.href}
                                                    href={item.href}
                                                    aria-current={active ? 'page' : undefined}
                                                    className={cn(
                                                        'flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium',
                                                        active
                                                            ? 'bg-[#e8f3ff] dark:bg-[#4b94ff]/15 text-[#3182f6] dark:text-[#4b94ff] font-semibold'
                                                            : 'text-[#4e5968] dark:text-[#b0b8c5] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d]'
                                                    )}
                                                >
                                                    <Icon className="w-4 h-4 shrink-0" />
                                                    <span>{item.label}</span>
                                                </Link>
                                            );
                                        })}
                                    </div>
                                )}
                            </div>
                        );
                    })}
                </nav>

                <div className="border-t border-[#e5e8eb] dark:border-[#282c38] px-4 py-3 flex items-center justify-between shrink-0 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
                    <span className="text-xs text-[#8b95a1] font-medium">v0.4.0</span>
                    <button
                        onClick={handleLogout}
                        className="flex items-center gap-2 px-3 py-2 rounded-xl text-sm text-[#4e5968] dark:text-[#b0b8c5] hover:bg-rose-50 dark:hover:bg-rose-950/30 hover:text-rose-500 transition-colors"
                    >
                        <LogOut className="w-4 h-4" /> 로그아웃
                    </button>
                </div>
            </div>

            {/* 그룹 하위메뉴 바텀시트 */}
            {sheetGroup && (
                <div
                    role="dialog"
                    aria-modal="true"
                    aria-label={`${sheetGroup.label} 메뉴`}
                    className="lg:hidden fixed inset-x-0 bottom-0 z-50 bg-white dark:bg-[#181a21] border-t border-[#e5e8eb] dark:border-[#282c38] rounded-t-3xl shadow-2xl max-h-[75vh] flex flex-col animate-[slideUp_.2s_ease-out]"
                >
                    <div className="pt-2.5 pb-1 flex justify-center shrink-0">
                        <span className="w-10 h-1 rounded-full bg-[#e5e8eb] dark:bg-[#282c38]" />
                    </div>
                    <div className="px-5 pb-2 flex items-center gap-2 shrink-0">
                        <sheetGroup.icon className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                        <h2 className="flex-1 text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">{sheetGroup.label}</h2>
                        <button onClick={closeAll} aria-label="닫기" className="p-1.5 rounded-xl text-[#8b95a1] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d]">
                            <X className="w-4 h-4" />
                        </button>
                    </div>
                    <div className="overflow-y-auto overscroll-contain px-3 pb-[max(1rem,env(safe-area-inset-bottom))] space-y-0.5">
                        {sheetGroup.items.map(item => {
                            const Icon = item.icon;
                            const active = isItemActive(item, pathname);
                            return (
                                <Link
                                    key={item.href}
                                    href={item.href}
                                    aria-current={active ? 'page' : undefined}
                                    className={cn(
                                        'flex items-center gap-3 rounded-xl px-4 py-3 text-sm font-medium',
                                        active
                                            ? 'bg-[#e8f3ff] dark:bg-[#4b94ff]/15 text-[#3182f6] dark:text-[#4b94ff] font-semibold'
                                            : 'text-[#4e5968] dark:text-[#b0b8c5] active:bg-[#f2f4f6] dark:active:bg-[#20232d]'
                                    )}
                                >
                                    <Icon className="w-5 h-5 shrink-0" />
                                    <span>{item.label}</span>
                                </Link>
                            );
                        })}
                    </div>
                </div>
            )}

            {/* 하단 탭바 */}
            <nav
                aria-label="빠른 메뉴"
                className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-white/95 dark:bg-[#181a21]/95 backdrop-blur-md border-t border-[#e5e8eb] dark:border-[#282c38] flex pb-[env(safe-area-inset-bottom)]"
            >
                <Link
                    href="/"
                    aria-current={pathname === '/' ? 'page' : undefined}
                    className={cn(
                        'flex-1 flex flex-col items-center justify-center gap-1 py-2 min-h-14 text-[10.5px] font-semibold transition-colors',
                        pathname === '/' ? 'text-[#3182f6] dark:text-[#4b94ff]' : 'text-[#8b95a1] active:text-[#191f28] dark:active:text-white'
                    )}
                >
                    <LayoutDashboard className="w-5 h-5" />
                    홈
                </Link>

                {navGroups.map(group => {
                    const GroupIcon = group.icon;
                    const active = current?.label === group.label;
                    return (
                        <button
                            key={group.label}
                            onClick={() => { setDrawerOpen(false); setSheetGroup(sheetGroup?.label === group.label ? null : group); }}
                            aria-expanded={sheetGroup?.label === group.label}
                            className={cn(
                                'flex-1 flex flex-col items-center justify-center gap-1 py-2 min-h-14 text-[10.5px] font-semibold transition-colors',
                                active ? 'text-[#3182f6] dark:text-[#4b94ff]' : 'text-[#8b95a1] active:text-[#191f28] dark:active:text-white'
                            )}
                        >
                            <GroupIcon className="w-5 h-5" />
                            {group.shortLabel ?? group.label}
                        </button>
                    );
                })}
            </nav>
        </>
    );
}
