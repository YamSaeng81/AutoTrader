'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { ChevronDown, ChevronLeft, X } from 'lucide-react';
import { cn } from '@/lib/utils';

/**
 * 토스/업비트 스타일 모던 미니멀 공통 카드 컨테이너.
 */
export function SurfaceCard({
    children,
    className,
    padding = 'md',
}: {
    children: React.ReactNode;
    className?: string;
    padding?: 'none' | 'sm' | 'md' | 'lg';
}) {
    const padCls =
        padding === 'none' ? '' :
        padding === 'sm' ? 'p-4' :
        padding === 'lg' ? 'p-6 sm:p-7' :
        'p-5 sm:p-6';
    return (
        <section
            className={cn(
                'rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)]',
                padCls,
                className
            )}
        >
            {children}
        </section>
    );
}

/**
 * 상단 페이지 헤더 (1뎁스/2뎁스 공용).
 */
export function PageHeader({
    title,
    subtitle,
    backHref,
    backLabel = '목록으로',
    badge,
    actions,
}: {
    title: string;
    subtitle?: string;
    backHref?: string;
    backLabel?: string;
    badge?: React.ReactNode;
    actions?: React.ReactNode;
}) {
    return (
        <div className="space-y-1.5">
            {backHref && (
                <Link
                    href={backHref}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#4e5968] dark:text-[#8b95a1] hover:text-[#3182f6] dark:hover:text-[#4b94ff] transition-colors"
                >
                    <ChevronLeft className="w-3.5 h-3.5" />
                    <span>{backLabel}</span>
                </Link>
            )}
            <div className="flex items-start justify-between gap-4 flex-wrap">
                <div className="min-w-0">
                    <div className="flex items-center gap-2.5 flex-wrap">
                        <h1 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#191f28] dark:text-[#f3f5f8]">
                            {title}
                        </h1>
                        {badge}
                    </div>
                    {subtitle && (
                        <p className="mt-1 text-xs sm:text-[13px] text-[#8b95a1] dark:text-[#8b95a1]">
                            {subtitle}
                        </p>
                    )}
                </div>
                {actions && (
                    <div className="flex items-center gap-2 flex-wrap shrink-0">
                        {actions}
                    </div>
                )}
            </div>
        </div>
    );
}

/**
 * 핵심 숫자 1개를 크게 강조하는 미니멀 KPI 카드.
 */
export function KpiMetricCard({
    label,
    value,
    sub,
    tone = 'neutral',
    icon,
}: {
    label: string;
    value: React.ReactNode;
    sub?: React.ReactNode;
    tone?: 'neutral' | 'positive' | 'negative' | 'warning' | 'active';
    icon?: React.ReactNode;
}) {
    const toneCls =
        tone === 'positive' ? 'text-[#f04452] dark:text-[#ff5c69]' :
        tone === 'negative' ? 'text-[#3182f6] dark:text-[#4b94ff]' :
        tone === 'warning' ? 'text-amber-600 dark:text-amber-400' :
        tone === 'active' ? 'text-[#3182f6] dark:text-[#4b94ff]' :
        'text-[#191f28] dark:text-[#f3f5f8]';
    return (
        <SurfaceCard padding="md" className="flex flex-col justify-between gap-2.5">
            <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-[#8b95a1]">{label}</span>
                {icon && <span className="text-[#8b95a1]">{icon}</span>}
            </div>
            <div className={cn('text-2xl font-bold tracking-tight tabular-nums', toneCls)}>
                {value}
            </div>
            {sub && (
                <div className="text-xs text-[#4e5968] dark:text-[#b0b8c5]">
                    {sub}
                </div>
            )}
        </SurfaceCard>
    );
}

/**
 * Depth 2 상세 화면용 언더라인 세그먼트 탭.
 */
export function SegmentTabs<T extends string>({
    tabs,
    active,
    onChange,
}: {
    tabs: ReadonlyArray<{ id: T; label: string; count?: number }>;
    active: T;
    onChange: (id: T) => void;
}) {
    return (
        <div role="tablist" className="flex items-center gap-1 border-b border-[#e5e8eb] dark:border-[#282c38] overflow-x-auto">
            {tabs.map(tab => {
                const isActive = tab.id === active;
                return (
                    <button
                        key={tab.id}
                        type="button"
                        role="tab"
                        aria-selected={isActive}
                        onClick={() => onChange(tab.id)}
                        className={cn(
                            'px-4 py-2.5 text-[13.5px] font-bold whitespace-nowrap border-b-2 -mb-px transition-colors cursor-pointer inline-flex items-center gap-1.5',
                            isActive
                                ? 'border-[#3182f6] dark:border-[#4b94ff] text-[#191f28] dark:text-[#f3f5f8]'
                                : 'border-transparent text-[#8b95a1] hover:text-[#4e5968] dark:hover:text-[#b0b8c5]'
                        )}
                    >
                        <span>{tab.label}</span>
                        {tab.count !== undefined && (
                            <span className={cn(
                                'text-[11px] px-1.5 py-0.5 rounded-full tabular-nums',
                                isActive
                                    ? 'bg-[#e8f3ff] dark:bg-[#4b94ff]/15 text-[#3182f6] dark:text-[#4b94ff]'
                                    : 'bg-[#f2f4f6] dark:bg-[#20232d] text-[#8b95a1]'
                            )}>
                                {tab.count}
                            </span>
                        )}
                    </button>
                );
            })}
        </div>
    );
}

/**
 * Depth 3 행 펼치기/접기 컴포넌트 (원천 상세·수수료·차단 사유 등).
 */
export function ExpandableRow({
    summary,
    right,
    children,
    defaultOpen = false,
}: {
    summary: React.ReactNode;
    right?: React.ReactNode;
    children: React.ReactNode;
    defaultOpen?: boolean;
}) {
    const [open, setOpen] = useState(defaultOpen);
    return (
        <div className="rounded-2xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] overflow-hidden">
            <button
                type="button"
                onClick={() => setOpen(v => !v)}
                aria-expanded={open}
                className="w-full px-4 py-3.5 flex items-center justify-between gap-3 text-left hover:bg-[#f9fafb] dark:hover:bg-[#20232d] transition-colors cursor-pointer"
            >
                <div className="min-w-0 flex-1">{summary}</div>
                <div className="flex items-center gap-2 shrink-0">
                    {right}
                    <ChevronDown className={cn('w-4 h-4 text-[#8b95a1] transition-transform', open && 'rotate-180')} />
                </div>
            </button>
            {open && (
                <div className="px-4 py-3.5 border-t border-[#f2f4f6] dark:border-[#222632] bg-[#f9fafb] dark:bg-[#14161c] text-xs">
                    {children}
                </div>
            )}
        </div>
    );
}

/**
 * 새 세션 생성 등 폼을 첫 화면에서 분리하기 위한 모던 미니멀 모달.
 */
export function SlideModal({
    open,
    onClose,
    title,
    subtitle,
    children,
    maxWidthClass = 'max-w-lg',
}: {
    open: boolean;
    onClose: () => void;
    title: string;
    subtitle?: string;
    children: React.ReactNode;
    maxWidthClass?: string;
}) {
    useEffect(() => {
        if (!open) return;
        const prev = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
        window.addEventListener('keydown', onKey);
        return () => {
            document.body.style.overflow = prev;
            window.removeEventListener('keydown', onKey);
        };
    }, [open, onClose]);

    if (!open) return null;

    return (
        <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[2px]"
            onClick={e => { if (e.target === e.currentTarget) onClose(); }}
        >
            <div
                role="dialog"
                aria-modal="true"
                aria-label={title}
                className={cn(
                    'w-full rounded-3xl bg-white dark:bg-[#181a21] border border-[#e5e8eb] dark:border-[#282c38] shadow-2xl max-h-[88vh] flex flex-col overflow-hidden animate-[fadeIn_.15s_ease-out]',
                    maxWidthClass
                )}
            >
                <div className="px-6 py-4 border-b border-[#f2f4f6] dark:border-[#222632] flex items-center justify-between gap-3 shrink-0">
                    <div>
                        <h2 className="text-base font-bold text-[#191f28] dark:text-[#f3f5f8]">{title}</h2>
                        {subtitle && <p className="text-xs text-[#8b95a1] mt-0.5">{subtitle}</p>}
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        aria-label="닫기"
                        className="p-2 rounded-xl text-[#8b95a1] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] cursor-pointer"
                    >
                        <X className="w-4 h-4" />
                    </button>
                </div>
                <div className="p-6 overflow-y-auto">
                    {children}
                </div>
            </div>
        </div>
    );
}
