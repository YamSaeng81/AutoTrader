'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { AccessibleDialog } from '@/components/AccessibleDialog';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { settingsApi, DbStats } from '@/lib/api';
import {
    Trash2, Database, RefreshCw, AlertTriangle,
    CheckCircle, XCircle, Eye, EyeOff,
} from 'lucide-react';

type Target = 'BACKTEST' | 'PAPER_TRADING' | 'LIVE_TRADING';

/** 삭제 보호(2026-12-01) — 서버가 비밀번호 확인 전에 거절하는 범주. 화면은 이유와 함께 비활성으로 둔다. */
const DISABLED_REASON: Partial<Record<Target, string>> = {
    PAPER_TRADING: '비활성 — 보존 대상 모의 기록(522~587 등)을 일괄 삭제하지 않습니다. 개별 정리는 모의 이력 삭제(보호 적용)를 씁니다.',
    LIVE_TRADING: '비활성 — 실전 세션·주문·포지션은 원장 보존 대상입니다(운용 중 세션·누적 한도 입력 포함).',
};

const CATEGORIES: { target: Target; label: string; color: string; borderColor: string; tables: string[] }[] = [
    {
        target: 'BACKTEST',
        label: '백테스트',
        color: 'text-blue-800 dark:text-blue-200',
        borderColor: 'border-blue-500/30 hover:border-blue-500/60',
        tables: ['backtest_run', 'backtest_metrics', 'backtest_trade'],
    },
    {
        target: 'PAPER_TRADING',
        label: '모의투자',
        color: 'text-emerald-800 dark:text-emerald-200',
        borderColor: 'border-emerald-500/30 hover:border-emerald-500/60',
        tables: ['virtual_balance', 'position', 'order', 'strategy_log', 'trade_log'],
    },
    {
        target: 'LIVE_TRADING',
        label: '실전매매',
        color: 'text-rose-800 dark:text-rose-200',
        borderColor: 'border-rose-500/30 hover:border-rose-500/60',
        tables: ['live_trading_session', 'position', 'order', 'strategy_log', 'trade_log'],
    },
];

function totalCount(stats: Record<string, number> | undefined): number {
    if (!stats) return 0;
    return Object.values(stats).reduce((a, b) => a + (b > 0 ? b : 0), 0);
}

export default function DbResetPage() {
    const [stats, setStats] = useState<DbStats | null>(null);
    const [loading, setLoading] = useState(true);

    // 모달 상태
    const [modalTarget, setModalTarget] = useState<Target | null>(null);
    const [password, setPassword] = useState('');
    const [showPw, setShowPw] = useState(false);
    const [resetting, setResetting] = useState(false);
    const resetInFlight = useRef(false);
    const [pwError, setPwError] = useState('');

    // 결과
    const [result, setResult] = useState<{ target: string; deleted: Record<string, number>; total: number } | null>(null);
    const [error, setError] = useState('');

    const fetchStats = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            const res = requireApiSuccess(await settingsApi.dbStats(), 'DB 통계를 불러오지 못했습니다.');
            if (!res.data) throw new Error('DB 통계 응답을 확인할 수 없습니다.');
            setStats(res.data);
        } catch (error) {
            setStats(null);
            setError(apiErrorMessage(error, 'DB 통계를 불러오지 못했습니다.'));
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => { fetchStats(); }, [fetchStats]);

    const openModal = (target: Target) => {
        if (DISABLED_REASON[target]) return;
        setModalTarget(target);
        setPassword('');
        setPwError('');
        setShowPw(false);
        setResult(null);
    };

    const closeModal = () => {
        setModalTarget(null);
        setPassword('');
        setPwError('');
    };

    const handleReset = async () => {
        if (resetting || resetInFlight.current || (modalTarget && DISABLED_REASON[modalTarget])) return;
        if (!modalTarget || !password) { setPwError('비밀번호를 입력하세요.'); return; }
        resetInFlight.current = true;
        setResetting(true);
        setPwError('');
        try {
            const res = await settingsApi.dbReset(modalTarget, password);
            if (res.success && res.data) {
                setResult(res.data);
                closeModal();
                fetchStats();
            } else {
                setPwError(res.error?.message || '초기화에 실패했습니다.');
            }
        } catch (e: unknown) {
            const status = (e as { response?: { status?: number } })?.response?.status;
            if (status === 401) {
                setPwError('비밀번호가 올바르지 않습니다.');
            } else {
                const fallback = status === 409 ? '현재 서버 상태에서 초기화할 수 없습니다.'
                    : status === 403 ? '서버가 초기화 요청을 거절했습니다.'
                        : '초기화 요청 중 서버 오류가 발생했습니다.';
                setPwError(apiErrorMessage(e, fallback));
            }
        } finally {
            resetInFlight.current = false;
            setResetting(false);
        }
    };

    const category = CATEGORIES.find(c => c.target === modalTarget);
    const statsKey: Record<Target, keyof DbStats> = {
        BACKTEST: 'backtest',
        PAPER_TRADING: 'paperTrading',
        LIVE_TRADING: 'liveTrading',
    };

    return (
        <div className="max-w-4xl">
            {/* 헤더 */}
            <div className="flex items-center justify-between mb-6 flex-wrap gap-3">
                <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-lg bg-red-50 dark:bg-red-950 flex items-center justify-center">
                        <Trash2 className="w-5 h-5 text-red-800 dark:text-red-200" />
                    </div>
                    <div>
                        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">DB 초기화</h1>
                        <p className="text-xs text-slate-700 dark:text-slate-300 mt-0.5">카테고리별 데이터를 삭제합니다. 되돌릴 수 없습니다.</p>
                    </div>
                </div>
                <button
                    onClick={fetchStats}
                    disabled={loading}
                    className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:text-slate-900 dark:hover:text-slate-100 text-sm transition-colors disabled:cursor-not-allowed"
                >
                    <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
                    새로고침
                </button>
            </div>

            {/* 경고 배너 */}
            <div className="flex items-start gap-3 p-4 rounded-xl bg-amber-50 dark:bg-amber-950 border border-amber-500/20 mb-6">
                <AlertTriangle className="w-5 h-5 text-amber-800 dark:text-amber-200 shrink-0 mt-0.5" />
                <div className="text-sm text-amber-800 dark:text-amber-200">
                    <p className="font-semibold mb-0.5">주의 — 삭제된 데이터는 복구할 수 없습니다</p>
                    <p className="text-amber-800 dark:text-amber-200">초기화 전 반드시 백업을 확인하세요. 전략 설정(strategy_config)과 캔들 데이터(candle_data, market_data_cache)는 초기화되지 않습니다.</p>
                </div>
            </div>

            {/* 결과 알림 */}
            {result && (
                <div className="flex items-start gap-3 p-4 rounded-xl bg-green-50 dark:bg-green-950 border border-green-500/20 mb-6">
                    <CheckCircle className="w-5 h-5 text-green-800 dark:text-green-200 shrink-0 mt-0.5" />
                    <div className="text-sm text-green-800 dark:text-green-200">
                        <p className="font-semibold mb-1">{result.target} 초기화 완료 — 총 {result.total.toLocaleString()}건 삭제</p>
                        <div className="flex flex-wrap gap-2 mt-1">
                            {Object.entries(result.deleted).map(([table, cnt]) => (
                                <span key={table} className="px-2 py-0.5 rounded bg-green-100 dark:bg-green-900 text-green-800 dark:text-green-200 text-xs">
                                    {table}: {cnt}건
                                </span>
                            ))}
                        </div>
                    </div>
                    <button onClick={() => setResult(null)} aria-label="초기화 결과 닫기" className="ml-auto text-green-800 dark:text-green-200 hover:text-green-900 dark:hover:text-green-100">
                        <XCircle className="w-4 h-4" />
                    </button>
                </div>
            )}

            {error && (
                <div className="flex flex-wrap items-center gap-3 p-4 rounded-xl bg-red-50 dark:bg-red-950 border border-red-500/20 mb-6 text-sm text-red-800 dark:text-red-200">
                    <p role="alert" className="flex items-center gap-2">
                    <XCircle className="w-4 h-4 shrink-0" />
                    {error}
                    </p>
                    <button type="button" onClick={fetchStats} className="font-semibold underline">재시도</button>
                </div>
            )}

            {/* 카테고리 카드 */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {CATEGORIES.map(cat => {
                    const catStats = stats?.[statsKey[cat.target]];
                    const total = totalCount(catStats);
                    return (
                        <div
                            key={cat.target}
                            className={`bg-white dark:bg-slate-900 border rounded-xl p-5 transition-colors ${cat.borderColor}`}
                        >
                            <div className="flex items-center gap-2 mb-4">
                                <Database className={`w-4 h-4 ${cat.color}`} />
                                <span className={`font-semibold text-sm ${cat.color}`}>{cat.label}</span>
                            </div>

                            {/* 테이블별 건수 */}
                            <div className="space-y-1.5 mb-5">
                                {loading ? (
                                    <div className="h-24 flex items-center justify-center">
                                        <RefreshCw className="w-4 h-4 text-slate-700 dark:text-slate-300 animate-spin" />
                                    </div>
                                ) : catStats ? (
                                    Object.entries(catStats).map(([table, cnt]) => (
                                        <div key={table} className="flex items-center justify-between text-xs">
                                            <span className="text-slate-700 dark:text-slate-300 font-mono">{table}</span>
                                            <span className={cnt > 0 ? 'text-slate-800 dark:text-slate-200 font-semibold' : 'text-slate-700 dark:text-slate-300'}>
                                                {cnt >= 0 ? cnt.toLocaleString() : '—'}건
                                            </span>
                                        </div>
                                    ))
                                ) : (
                                    <p className="text-xs text-slate-700 dark:text-slate-300">조회 실패</p>
                                )}
                            </div>

                            {DISABLED_REASON[cat.target] && (
                                <p id={`reset-why-${cat.target}`} className="mb-3 rounded border border-amber-500/30 bg-amber-50 dark:bg-amber-950 px-2 py-1.5 text-xs text-amber-800 dark:text-amber-200">
                                    {DISABLED_REASON[cat.target]}
                                </p>
                            )}
                            <div className="border-t border-slate-200 dark:border-slate-800 pt-4 flex items-center justify-between">
                                <span className="text-xs text-slate-700 dark:text-slate-300">
                                    {!loading && catStats && <>총 <span className="text-slate-800 dark:text-slate-200 font-semibold">{total.toLocaleString()}</span>건</>}
                                </span>
                                <button
                                    onClick={() => { if (!loading && catStats && total > 0) openModal(cat.target); }}
                                    disabled={Boolean(DISABLED_REASON[cat.target])}
                                    aria-disabled={loading || !catStats || total === 0}
                                    aria-describedby={DISABLED_REASON[cat.target] ? `reset-why-${cat.target}` : undefined}
                                    aria-label={`${cat.label} 초기화`}
                                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-50 dark:bg-red-950 text-red-800 dark:text-red-200 hover:bg-red-100 dark:hover:bg-red-900 text-xs font-medium transition-colors disabled:cursor-not-allowed aria-disabled:cursor-not-allowed"
                                >
                                    <Trash2 className="w-3 h-3" />
                                    초기화
                                </button>
                            </div>
                        </div>
                    );
                })}
            </div>

            {/* 비밀번호 확인 모달 */}
            {modalTarget && category && (
                <AccessibleDialog title="초기화 확인" onClose={closeModal} busy={resetting}>
                    <p className="text-sm text-slate-700 dark:text-slate-200 mb-4">
                        <span className={`font-semibold ${category.color}`}>{category.label}</span>의 모든 데이터가 삭제됩니다.
                        계속하려면 비밀번호를 입력하세요.
                    </p>

                    {/* 삭제될 테이블 목록 */}
                    <div className="bg-slate-100 dark:bg-slate-800 rounded-lg p-3 mb-4">
                        <p className="text-xs text-slate-700 dark:text-slate-300 mb-1.5">삭제될 테이블</p>
                        <div className="flex flex-wrap gap-1.5">
                            {category.tables.map(t => (
                                <span key={t} className="px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-200 text-xs font-mono">{t}</span>
                            ))}
                        </div>
                    </div>

                    {/* 비밀번호 입력 */}
                    <div className="relative mb-2">
                        <input
                            type={showPw ? 'text' : 'password'}
                            value={password}
                            onChange={e => { setPassword(e.target.value); setPwError(''); }}
                            onKeyDown={event => {
                                if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
                                    event.preventDefault();
                                    if (!resetting && !event.repeat) void handleReset();
                                }
                            }}
                            placeholder="비밀번호 입력"
                            aria-label="초기화 비밀번호"
                            aria-invalid={Boolean(pwError)}
                            aria-describedby={pwError ? "reset-password-error" : undefined}
                            autoFocus
                            className="w-full bg-slate-100 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg px-3 py-2.5 pr-10 text-sm text-slate-900 dark:text-slate-100 placeholder-slate-600 dark:placeholder-slate-300 focus:outline-none focus:border-red-500/50 transition-colors"
                        />
                        <button
                            type="button"
                            onClick={() => setShowPw(v => !v)}
                            aria-label={showPw ? "비밀번호 숨기기" : "비밀번호 표시"}
                            className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100"
                        >
                            {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                        </button>
                    </div>
                    {pwError && (
                        <p id="reset-password-error" role="alert" className="text-xs text-red-800 dark:text-red-200 mb-3 flex items-center gap-1">
                            <XCircle className="w-3 h-3" /> {pwError}
                        </p>
                    )}

                    <div className="flex gap-2 mt-4">
                        <button
                            onClick={closeModal}
                            disabled={resetting}
                            className="flex-1 py-2 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:text-slate-900 dark:hover:text-slate-100 text-sm transition-colors disabled:cursor-not-allowed"
                        >
                            취소
                        </button>
                        <button
                            onClick={handleReset}
                            disabled={resetting || !password}
                            className="flex-1 py-2 rounded-lg bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 hover:bg-red-200 dark:hover:bg-red-900 text-sm font-semibold transition-colors disabled:cursor-not-allowed flex items-center justify-center gap-2"
                        >
                            {resetting
                                ? <><RefreshCw className="w-3.5 h-3.5 animate-spin" /> 처리 중...</>
                                : <><Trash2 className="w-3.5 h-3.5" /> 초기화</>
                            }
                        </button>
                    </div>
                </AccessibleDialog>
            )}
        </div>
    );
}
