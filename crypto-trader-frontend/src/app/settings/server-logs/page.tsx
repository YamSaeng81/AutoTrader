'use client';

import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { settingsApi, ServerLogEntry } from '@/lib/api';
import { requireApiSuccess } from '@/lib/apiFeedback';
import { maskProtectedLogMessage } from '@/lib/serverLogProtection.mjs';
import { cn } from '@/lib/utils';
import { RefreshCw, Terminal, ArrowDownToLine, Search, X } from 'lucide-react';

const LEVEL_FILTERS = [
    { value: 'ALL',   label: '전체',  cls: 'bg-slate-200 text-slate-800 dark:bg-slate-700 dark:text-slate-100' },
    { value: 'ERROR', label: 'ERROR', cls: 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300 border border-rose-500/30' },
    { value: 'WARN',  label: 'WARN',  cls: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border border-amber-500/30' },
    { value: 'INFO',  label: 'INFO',  cls: 'bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300 border border-sky-500/30' },
    { value: 'DEBUG', label: 'DEBUG', cls: 'bg-slate-200 text-slate-800 dark:bg-slate-700 dark:text-slate-100 border border-slate-500/30' },
];

const LINE_OPTIONS = [100, 200, 500, 1000];
const EMPTY_ENTRIES: ServerLogEntry[] = [];

const LEVEL_ROW_CLS: Record<string, string> = {
    ERROR: 'bg-rose-950 border-l-2 border-rose-500/60',
    WARN:  'bg-amber-950 border-l-2 border-amber-500/40',
    INFO:  'border-l-2 border-transparent',
    DEBUG: 'border-l-2 border-transparent',
};

const LEVEL_TEXT_CLS: Record<string, string> = {
    ERROR: 'text-rose-300 font-bold',
    WARN:  'text-amber-300 font-semibold',
    INFO:  'text-sky-400',
    DEBUG: 'text-slate-300',
};

export default function ServerLogsPage() {
    const [levels, setLevels]   = useState<string[]>(['ALL']);
    const [keyword, setKeyword] = useState('');
    const [lines, setLines]     = useState(200);
    const [autoRefresh, setAutoRefresh] = useState(true);
    const [inputVal, setInputVal] = useState('');
    const terminalRef = useRef<HTMLDivElement>(null);
    const [autoScroll, setAutoScroll] = useState(true);

    const toggleLevel = (value: string) => {
        if (value === 'ALL') {
            setLevels(['ALL']);
            return;
        }
        setLevels(prev => {
            const without = prev.filter(l => l !== 'ALL' && l !== value);
            const next = prev.includes(value) ? without : [...without, value];
            return next.length === 0 ? ['ALL'] : next;
        });
    };

    const { data: res, isLoading, isError, refetch, isFetching, dataUpdatedAt } = useQuery({
        queryKey: ['server-logs', levels, keyword, lines],
        queryFn: async () => requireApiSuccess(await settingsApi.serverLogs(levels, keyword, lines), '서버 로그를 불러오지 못했습니다.'),
        refetchInterval: autoRefresh ? 5000 : false,
    });

    const entries: ServerLogEntry[] = res?.data?.entries ?? EMPTY_ENTRIES;
    const total    = res?.data?.total    ?? 0;
    const filtered = res?.data?.filtered ?? 0;
    const returned = res?.data?.returned ?? 0;

    // 자동 스크롤
    useEffect(() => {
        if (autoScroll && terminalRef.current) {
            terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
        }
    }, [entries, autoScroll, isError]);

    const applyKeyword = () => setKeyword(inputVal.trim());

    const clearKeyword = () => {
        setInputVal('');
        setKeyword('');
    };

    const updatedTime = dataUpdatedAt
        ? new Date(dataUpdatedAt).toLocaleTimeString('ko-KR')
        : '';

    return (
        <div className="space-y-4 h-full min-w-0 flex flex-col">
            {/* 헤더 */}
            <div className="flex items-start justify-between gap-4 shrink-0 flex-wrap">
                <div>
                    <div className="flex items-center gap-2">
                        <Terminal className="w-5 h-5 text-indigo-700 dark:text-indigo-300" />
                        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">서버 로그</h1>
                    </div>
                    {!isError && res && <p className="text-sm text-slate-600 dark:text-slate-300 mt-0.5">
                        인메모리 버퍼 최근 {returned.toLocaleString()}개
                        {filtered !== total && (
                            <span className="ml-2 text-amber-800 dark:text-amber-300">
                                (전체 {total.toLocaleString()}건 중 {filtered.toLocaleString()}건 필터)
                            </span>
                        )}
                        {updatedTime && (
                            <span className="ml-2 text-slate-600 dark:text-slate-300">· {updatedTime} 기준</span>
                        )}
                    </p>}
                </div>
                <div className="flex items-center gap-2">
                    {/* 자동 갱신 토글 */}
                    <button
                        onClick={() => setAutoRefresh(p => !p)}
                        className={cn(
                            'px-3 py-1.5 rounded-lg text-xs font-medium transition-colors',
                            autoRefresh
                                ? 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300 border border-indigo-500/30'
                                : 'bg-white text-slate-600 dark:bg-slate-800 dark:text-slate-300 border border-slate-300 dark:border-slate-600'
                        )}
                    >
                        {autoRefresh ? '자동갱신 ON' : '자동갱신 OFF'}
                    </button>
                    {/* 수동 새로고침 */}
                    <button
                        onClick={() => refetch()}
                        disabled={isFetching}
                        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white text-slate-700 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 text-xs font-medium border border-slate-300 dark:border-slate-600 transition-colors disabled:opacity-50"
                    >
                        <RefreshCw className={cn('w-3.5 h-3.5', isFetching && 'animate-spin')} />
                        새로고침
                    </button>
                </div>
            </div>

            {/* 필터 바 */}
            <div className="flex flex-wrap items-center gap-3 shrink-0">
                {/* 레벨 필터 (다중 선택) */}
                <div className="flex flex-wrap items-center gap-1">
                    {LEVEL_FILTERS.map(f => {
                        const active = f.value === 'ALL'
                            ? levels.includes('ALL')
                            : levels.includes(f.value);
                        return (
                            <button
                                key={f.value}
                                onClick={() => toggleLevel(f.value)}
                                className={cn(
                                    'px-2.5 py-1 rounded text-xs font-mono font-medium transition-all',
                                    active
                                        ? f.cls + ' ring-1 ring-current'
                                        : 'bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700'
                                )}
                            >
                                {f.label}
                            </button>
                        );
                    })}
                </div>

                {/* 키워드 검색 */}
                <div className="flex flex-wrap items-center gap-1 w-full sm:w-auto sm:flex-1 min-w-0 max-w-md">
                    <div className="relative flex-1 min-w-0">
                        <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-600 dark:text-slate-300" />
                        <input
                            type="text"
                            aria-label="로그 키워드"
                            value={inputVal}
                            onChange={e => setInputVal(e.target.value)}
                            onKeyDown={e => e.key === 'Enter' && applyKeyword()}
                            placeholder="키워드 검색 (Enter 적용)"
                            className="w-full pl-8 pr-7 py-1.5 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-600 dark:placeholder:text-slate-300 focus:outline-none focus:border-indigo-500"
                        />
                        {inputVal && (
                            <button
                                onClick={clearKeyword}
                                aria-label="키워드 지우기"
                                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-100"
                            >
                                <X className="w-3 h-3" />
                            </button>
                        )}
                    </div>
                    <button
                        onClick={applyKeyword}
                        className="px-2.5 py-1.5 bg-indigo-700 hover:bg-indigo-800 text-white rounded text-xs font-medium transition-colors"
                    >
                        검색
                    </button>
                    {keyword && (
                        <button onClick={clearKeyword} className="text-xs text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-100 px-1">
                            초기화
                        </button>
                    )}
                </div>

                {/* 라인 수 선택 */}
                <div className="flex flex-wrap items-center gap-1">
                    <span className="text-xs text-slate-600 dark:text-slate-300">최근</span>
                    {LINE_OPTIONS.map(n => (
                        <button
                            key={n}
                            onClick={() => setLines(n)}
                            className={cn(
                                'px-2 py-1 rounded text-xs font-medium transition-colors',
                                lines === n
                                    ? 'bg-slate-200 text-slate-900 dark:bg-slate-700 dark:text-slate-100'
                                    : 'bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700'
                            )}
                        >
                            {n}
                        </button>
                    ))}
                    <span className="text-xs text-slate-600 dark:text-slate-300">줄</span>
                </div>

                {/* 자동 스크롤 */}
                <button
                    onClick={() => {
                        setAutoScroll(p => !p);
                    }}
                    className={cn(
                        'flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium transition-colors',
                        autoScroll
                            ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-500/30'
                            : 'bg-white text-slate-600 dark:bg-slate-800 dark:text-slate-300 border border-slate-300 dark:border-slate-600'
                    )}
                >
                    <ArrowDownToLine className="w-3 h-3" />
                    하단 고정
                </button>
            </div>

            {/* 로그 출력 영역 */}
            {/* 긴 로그 한 줄이 잘리지 않도록 가로 스크롤도 허용한다 */}
            <div ref={terminalRef} tabIndex={0} role="region" aria-label="서버 로그 출력" className="flex-1 min-w-0 max-h-[70vh] overflow-auto rounded-lg border border-slate-700/60 bg-slate-950 font-mono text-xs min-h-0">
                {isError ? (
                    <div role="alert" className="flex flex-wrap items-center justify-center gap-3 p-6 text-rose-300">
                        서버 로그를 불러오지 못했습니다.
                        <button type="button" onClick={() => refetch()} disabled={isFetching} className="rounded bg-slate-800 px-3 py-1 text-slate-100 underline">재시도</button>
                    </div>
                ) : isLoading ? (
                    <div className="flex items-center justify-center h-32 text-slate-300">
                        로그를 불러오는 중...
                    </div>
                ) : entries.length === 0 ? (
                    <div className="flex flex-col items-center justify-center h-32 gap-2 text-slate-300">
                        <Terminal className="w-6 h-6" />
                        <span>
                            {keyword || !levels.includes('ALL')
                                ? '조건에 맞는 로그가 없습니다'
                                : '로그가 없습니다 (서버 재시작 후 로그가 쌓입니다)'}
                        </span>
                    </div>
                ) : (
                    <table className="w-full min-w-[44rem] border-collapse">
                        <tbody>
                            {entries.map((e, i) => (
                                <tr
                                    key={i}
                                    className={cn(
                                        'transition-colors',
                                        e.level !== 'ERROR' && e.level !== 'WARN' && 'hover:bg-slate-900',
                                        LEVEL_ROW_CLS[e.level] ?? 'border-l-2 border-transparent'
                                    )}
                                >
                                    {/* 타임스탬프 */}
                                    <td className="pl-3 pr-2 py-0.5 whitespace-nowrap text-slate-300 w-[88px]">
                                        {e.timestamp}
                                    </td>
                                    {/* 레벨 */}
                                    <td className="pr-3 py-0.5 whitespace-nowrap w-[52px]">
                                        <span className={cn('text-[11px]', LEVEL_TEXT_CLS[e.level] ?? 'text-slate-300')}>
                                            {e.level.padEnd(5)}
                                        </span>
                                    </td>
                                    {/* 로거 */}
                                    <td className="pr-3 py-0.5 whitespace-nowrap text-slate-300 w-[200px] truncate max-w-[200px]">
                                        {e.logger}
                                    </td>
                                    {/* 메시지 */}
                                    <td className="pr-3 py-0.5 text-slate-200 break-all">
                                        <HighlightedMessage message={maskProtectedLogMessage(e.message, e.logger)} keyword={keyword} />
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                )}
            </div>
        </div>
    );
}

function HighlightedMessage({ message, keyword }: { message: string; keyword: string }) {
    if (!keyword) return <>{message}</>;

    const idx = message.indexOf(keyword);
    if (idx === -1) return <>{message}</>;

    return (
        <>
            {message.slice(0, idx)}
            <mark className="bg-yellow-300 text-slate-950 rounded px-0.5">{message.slice(idx, idx + keyword.length)}</mark>
            {message.slice(idx + keyword.length)}
        </>
    );
}
