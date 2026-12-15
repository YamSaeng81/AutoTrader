'use client';

import { useState, useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  useCreateDynamicSession,
  useStartDynamicSession,
  useStopDynamicSession,
  useEmergencyStopDynamicSession,
  useDeleteDynamicSession,
} from '@/hooks';
import { strategyApi, dynamicSessionApi } from '@/lib/api';
import { getStrategyAvailability, isSessionStrategy } from '@/lib/strategyAvailability';
import { BlockedStrategyList } from '@/components/trading/BlockedStrategyList';
import type { StrategyInfo } from '@/lib/types';
import {
  parseEntryFilter, parseMaxHoldHours, parseVolTarget, sessionCreationOptions,
  type EntryFilterInput, type VolTargetInput,
} from '@/lib/tradingFormOptions';
import { EntryFilterFields } from '@/components/backtest/EntryFilterFields';
import { MaxHoldHoursField } from '@/components/session-create/MaxHoldHoursField';
import { VolTargetFields } from '@/components/session-create/VolTargetFields';
import { strict, isArr, useDetailQuery, useNow, dataOf } from '@/lib/sessionDetail/query';
import { Metric, MetricRow, Unknown } from '@/components/session-detail/ui';
import { SessionListView, type Row } from '@/components/session-list/SessionListView';
import { EntryPauseBanner } from '@/components/trading/EntryPauseBanner';

const TIMEFRAME_OPTIONS = [
  { value: 'M5',  label: '5분' },
  { value: 'M15', label: '15분' },
  { value: 'H1',  label: '1시간' },
  { value: 'H4',  label: '4시간' },
  { value: 'D1',  label: '1일' },
];

interface CreateForm {
  strategyType: string;
  timeframe: string;
  initialCapital: number;
  stopLossPct: number;
  investRatio: number;
  maxCandidateSize: number;
  targetWatchSize: number;
  minAtrPct: number;
  maxSpreadPct: number;
  watchlistRefreshMin: number;
  tradingMode: 'REAL' | 'PAPER';
  allowExperimentalLive: boolean;
}

const WATCHLIST_REFRESH_DEFAULTS: Record<string, number> = {
  M5:  10,
  M15: 30,
  H1:  60,
  H4:  240,
  D1:  1440,
};

const defaultForm: CreateForm = {
  strategyType: '',
  timeframe: 'M15',
  initialCapital: 10000,
  stopLossPct: 5,
  investRatio: 80,
  maxCandidateSize: 30,
  targetWatchSize: 10,
  minAtrPct: 0.5,
  maxSpreadPct: 0.1,
  watchlistRefreshMin: 30,
  tradingMode: 'REAL',
  allowExperimentalLive: false,
};

export default function DynamicTradingPage() {
  // 목록은 엄격 조회(실패=조회 실패, 빈 목록과 구분). 쓰기는 기존 hook 그대로.
  const now = useNow();
  const qc = useQueryClient();
  const sessions = useDetailQuery<Row[]>({ key: ['session-list', 'DYNAMIC'], now, intervalMs: 5000, fetch: () => strict(dynamicSessionApi.list(), isArr) });
  const listRows = dataOf(sessions);
  const after = { onSuccess: () => { qc.invalidateQueries({ queryKey: ['session-list'] }); } };
  const createSession = useCreateDynamicSession();
  const startSession  = useStartDynamicSession();
  const stopSession   = useStopDynamicSession();
  const emergencyStop = useEmergencyStopDynamicSession();
  const deleteSession = useDeleteDynamicSession();

  const [showForm, setShowForm]       = useState(false);
  const [form, setForm]               = useState<CreateForm>({ ...defaultForm });
  const [createError, setCreateError] = useState<string | null>(null);
  const [strategies, setStrategies] = useState<StrategyInfo[]>([]);
  const [maxHoldHours, setMaxHoldHours] = useState('');
  const [entryFilter, setEntryFilter] = useState<EntryFilterInput | null>(null);
  const [volTarget, setVolTarget] = useState<VolTargetInput | null>(null);

  const choices = strategies.map(strategy => ({
    ...strategy, ...getStrategyAvailability(strategy, form.timeframe, form.tradingMode),
  }));
  const selectable = choices.filter(s => s.selectable);
  const blocked = choices.filter(s => !s.selectable);
  const selectedStrategy = choices.find(s => s.name === form.strategyType);
  const requiresExperimentalConsent = form.tradingMode === 'REAL'
    && selectedStrategy?.codeReadiness === 'EXPERIMENTAL';

  const isDailySma = form.strategyType === 'DAILY_SMA20';
  const holdHoursResult = parseMaxHoldHours(maxHoldHours);
  const entryFilterResult = parseEntryFilter(entryFilter, form.timeframe, isDailySma);
  const volTargetResult = parseVolTarget(volTarget, form.timeframe, isDailySma);
  const cannotCreate = createSession.isPending || !selectedStrategy?.selectable
    || (requiresExperimentalConsent && !form.allowExperimentalLive) || Boolean(
    holdHoursResult.error || entryFilterResult.error || volTargetResult.error
  );

  useEffect(() => {
    strategyApi.list().then(res => {
      if (res.success && res.data) {
        const catalog = res.data.filter(isSessionStrategy);
        setStrategies(catalog);
        setForm(prev => prev.strategyType ? prev : {
          ...prev,
          strategyType: catalog.find(s => getStrategyAvailability(s, prev.timeframe, prev.tradingMode).selectable)?.name ?? '',
        });
      }
    }).catch(() => {});
  }, []);

  const handleCreate = () => {
    if (cannotCreate) return;
    setCreateError(null);
    createSession.mutate(
      {
        strategyType:        form.strategyType,
        timeframe:           form.timeframe,
        initialCapital:      form.initialCapital,
        stopLossPct:         form.stopLossPct,
        investRatio:         form.investRatio / 100,
        maxCandidateSize:    form.maxCandidateSize,
        targetWatchSize:     form.targetWatchSize,
        minAtrPct:           form.minAtrPct,
        maxSpreadPct:        form.maxSpreadPct,
        watchlistRefreshMin:   form.watchlistRefreshMin,
        tradingMode:           form.tradingMode,
        allowExperimentalLive: form.tradingMode === 'REAL' ? form.allowExperimentalLive : false,
        ...sessionCreationOptions(entryFilterResult.value, holdHoursResult.value, undefined, volTargetResult.value),
      },
      {
        onSuccess: () => { setShowForm(false); setForm({ ...defaultForm }); },
        onError: (err: unknown) => {
          const msg = (err as { response?: { data?: { message?: string } }; message?: string })
            ?.response?.data?.message ?? (err as { message?: string })?.message ?? '세션 생성 실패';
          setCreateError(msg);
        },
      },
    );
  };

  const openCreate = () => {
    const firstChoice = strategies.find(s => getStrategyAvailability(s, defaultForm.timeframe, defaultForm.tradingMode).selectable);
    setForm({ ...defaultForm, strategyType: firstChoice?.name ?? '' });
    setMaxHoldHours('');
    setEntryFilter(null);
    setVolTarget(null);
    setCreateError(null);
    setShowForm(true);
  };

  return (
    <div className="space-y-6">
      {/* 헤더 */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white">동적 멀티코인</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            거래량 상위 코인을 실시간 필터링해 선택한 전략으로 자동 매매
          </p>
        </div>
        <button
          onClick={openCreate}
          className="px-5 py-2.5 bg-blue-600 hover:bg-blue-700 text-white font-medium rounded-lg transition-colors"
        >
          + 새 세션
        </button>
      </div>

      <EntryPauseBanner />

      {/* 요약 — 목록 응답의 세션 수만 센다(금액 합계는 만들지 않음). 보유 여부는 세션 단계 필드이지 보유 확정이 아니다. */}
      <MetricRow>
        <Metric label="응답 세션" value={listRows ? `${listRows.length}개` : <Unknown label={sessions.state === 'error' ? '조회 실패' : '불러오는 중'} />}
          sub={sessions.state === 'ok' && sessions.stale ? '마지막 확인 기준' : undefined}
          note="DYNAMIC 목록 응답의 세션 수(삭제된 세션 제외). (원천: GET /dynamic-sessions)" />
        <Metric label="운영 중" value={listRows ? `${listRows.filter(r => r.status === 'RUNNING').length}개` : <Unknown />}
          note="status=RUNNING 세션 수." />
        <Metric label="보유 감시 단계" value={listRows ? `${listRows.filter(r => r.status === 'RUNNING' && r.scanState === 'POSITION_MONITORING').length}개` : <Unknown />}
          note="운영 중이고 scanState=POSITION_MONITORING 인 세션 수 — 세션 단계 필드이며 실제 보유 확정은 상세의 보유 이력으로 확인." />
        <Metric label="자금 모드 미확인" value={listRows ? `${listRows.filter(r => r.tradingMode !== 'REAL' && r.tradingMode !== 'PAPER').length}개` : <Unknown />}
          note="tradingMode 가 없거나 알 수 없는 세션 수 — REAL 로 간주하지 않음." />
      </MetricRow>

      <SessionListView kind="DYNAMIC" list={sessions} now={now} defaultFilter="running"
        onCreateFirst={openCreate}
        controls={{
          onStart: id => startSession.mutate(id, after),
          onStop: id => stopSession.mutate(id, after),
          onEmergency: id => emergencyStop.mutate(id, after),
          onDelete: id => deleteSession.mutate(id, after),
          pendingId: [startSession, stopSession, emergencyStop, deleteSession].find(m => m.isPending)?.variables ?? null,
        }} />

      {/* 세션 생성 모달 */}
      {showForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 py-8">
          <div className="bg-slate-800 border border-slate-600/50 rounded-xl p-8 max-w-lg max-h-full w-full mx-4 overflow-y-auto shadow-2xl">
            <h2 className="text-xl font-bold text-white mb-6">동적 멀티코인 세션 생성</h2>

            <div className="space-y-4">
              {/* 매매 모드 */}
              <div>
                <label className="block text-sm text-slate-400 mb-1">매매 모드</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, tradingMode: 'REAL' })}
                    className={`px-3 py-2 rounded-lg border text-sm font-medium transition-colors ${
                      form.tradingMode === 'REAL'
                        ? 'bg-red-600/20 border-red-500 text-red-300'
                        : 'bg-slate-700 border-slate-600 text-slate-400 hover:text-white'
                    }`}
                  >
                    실전 (REAL)
                  </button>
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, tradingMode: 'PAPER' })}
                    className={`px-3 py-2 rounded-lg border text-sm font-medium transition-colors ${
                      form.tradingMode === 'PAPER'
                        ? 'bg-blue-600/20 border-blue-500 text-blue-300'
                        : 'bg-slate-700 border-slate-600 text-slate-400 hover:text-white'
                    }`}
                  >
                    모의 (PAPER)
                  </button>
                </div>
                <p className="text-xs text-slate-500 mt-1">
                  {form.tradingMode === 'REAL'
                    ? '실제 자본으로 거래소에 주문을 제출합니다.'
                    : '동일한 전략·게이트·SL/TP 로직으로 체결만 시뮬레이션합니다. 실제 자본은 사용되지 않습니다.'}
                </p>
              </div>

              {/* 전략 */}
              <div>
                <label className="block text-sm text-slate-400 mb-1">전략</label>
                <select
                  value={form.strategyType}
                  onChange={e => {
                    const nextStrategy = e.target.value;
                    setForm(prev => nextStrategy === 'DAILY_SMA20'
                      ? { ...prev, strategyType: nextStrategy, timeframe: 'H1', watchlistRefreshMin: WATCHLIST_REFRESH_DEFAULTS['H1'] ?? prev.watchlistRefreshMin }
                      : { ...prev, strategyType: nextStrategy });
                  }}
                  className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500"
                >
                  <option value="" disabled>
                    {selectable.length === 0 ? '선택 가능한 전략 없음' : '전략을 선택하세요'}
                  </option>
                  {selectable.map(s => (
                    <option key={s.name} value={s.name}>{s.name}</option>
                  ))}
                  {selectedStrategy && !selectedStrategy.selectable && (
                    <option value={selectedStrategy.name} disabled>{selectedStrategy.name} (선택 불가)</option>
                  )}
                </select>
                {selectedStrategy && !selectedStrategy.selectable && (
                  <p className="mt-1 text-xs text-amber-200">{selectedStrategy.blockReasons.join(' · ')}</p>
                )}
                <BlockedStrategyList strategies={blocked.filter(s => s.name !== form.strategyType)} />
              </div>

              {/* 타임프레임 */}
              <div>
                <label className="block text-sm text-slate-400 mb-1">타임프레임</label>
                <select
                  value={form.timeframe}
                  disabled={form.strategyType === 'DAILY_SMA20'}
                  onChange={e => {
                    const tf = e.target.value;
                    setForm(prev => ({
                      ...prev,
                      timeframe: tf,
                      watchlistRefreshMin: WATCHLIST_REFRESH_DEFAULTS[tf] ?? prev.watchlistRefreshMin,
                    }));
                  }}
                  className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500 disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {TIMEFRAME_OPTIONS.map(t => (
                    <option key={t.value} value={t.value}>{t.label}</option>
                  ))}
                </select>
                {form.strategyType === 'DAILY_SMA20' && (
                  <p className="text-xs text-amber-400 mt-1">
                    DAILY_SMA20 전략은 H1(1시간) 전용으로 자동 고정됩니다.
                  </p>
                )}
              </div>

              {/* 투자금 */}
              <div>
                <label className="block text-sm text-slate-400 mb-1">투자 원금 (KRW)</label>
                <input
                  type="number"
                  value={form.initialCapital}
                  onChange={e => setForm({ ...form, initialCapital: Number(e.target.value) })}
                  min={10000}
                  step={10000}
                  className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500"
                />
              </div>

              {/* 손절률 / 투자비율 */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm text-slate-400 mb-1">손절률 (%)</label>
                  <input
                    type="number"
                    value={form.stopLossPct}
                    onChange={e => setForm({ ...form, stopLossPct: Number(e.target.value) })}
                    min={1} max={50} step={0.5}
                    className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500"
                  />
                </div>
                <div>
                  <label className="block text-sm text-slate-400 mb-1">투자 비율 (%)</label>
                  <input
                    type="number"
                    value={form.investRatio}
                    onChange={e => setForm({ ...form, investRatio: Number(e.target.value) })}
                    min={1} max={100} step={1}
                    className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500"
                  />
                </div>
              </div>

              {/* 워치리스트 필터 설정 */}
              <div className="border border-slate-600/50 rounded-lg p-4 space-y-3">
                <p className="text-xs font-semibold text-slate-300 uppercase tracking-wider">워치리스트 필터</p>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">후보 수 (거래량 상위)</label>
                    <input
                      type="number"
                      value={form.maxCandidateSize}
                      onChange={e => setForm({ ...form, maxCandidateSize: Number(e.target.value) })}
                      min={10} max={100} step={5}
                      className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">최종 감시 종목 수</label>
                    <input
                      type="number"
                      value={form.targetWatchSize}
                      onChange={e => setForm({ ...form, targetWatchSize: Number(e.target.value) })}
                      min={3} max={30} step={1}
                      className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">최소 ATR% (변동성)</label>
                    <input
                      type="number"
                      value={form.minAtrPct}
                      onChange={e => setForm({ ...form, minAtrPct: Number(e.target.value) })}
                      min={0.1} max={10} step={0.1}
                      className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">최대 스프레드%</label>
                    <input
                      type="number"
                      value={form.maxSpreadPct}
                      onChange={e => setForm({ ...form, maxSpreadPct: Number(e.target.value) })}
                      min={0.01} max={1} step={0.01}
                      className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
                    />
                  </div>
                  <div className="col-span-2">
                    <label className="block text-xs text-slate-400 mb-1">
                      감시목록 갱신 주기 (분)
                      <span className="ml-2 text-slate-500">
                        — {form.timeframe} 추천: {WATCHLIST_REFRESH_DEFAULTS[form.timeframe] ?? '—'}분
                      </span>
                    </label>
                    <input
                      type="number"
                      value={form.watchlistRefreshMin}
                      onChange={e => setForm({ ...form, watchlistRefreshMin: Number(e.target.value) })}
                      min={5} max={1440} step={5}
                      className="w-full bg-slate-700 border border-slate-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
                    />
                    <p className="text-xs text-slate-600 mt-1">
                      짧을수록 시장 변화에 빠르게 반응하지만 API 호출 증가
                    </p>
                  </div>
                </div>
              </div>

              <div className="space-y-4 rounded-xl bg-slate-50 p-4 dark:bg-slate-900/50">
                <MaxHoldHoursField value={maxHoldHours} onChange={setMaxHoldHours} error={holdHoursResult.error} />
                <EntryFilterFields
                  values={entryFilter}
                  onChange={setEntryFilter}
                  timeframe={form.timeframe}
                  includesDailySma={isDailySma}
                  error={entryFilterResult.error}
                />
                <VolTargetFields values={volTarget} onChange={setVolTarget} error={volTargetResult.error} />
              </div>

              {requiresExperimentalConsent && (
                <label className="flex items-start gap-2.5 p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={form.allowExperimentalLive}
                    onChange={e => setForm({ ...form, allowExperimentalLive: e.target.checked })}
                    className="accent-amber-500 mt-0.5 flex-shrink-0"
                  />
                  <span className="text-xs text-amber-300 leading-relaxed">
                    <strong>EXPERIMENTAL(실험) 전략 실자본 투입 동의:</strong> 모의투자(PAPER)로 먼저 장기 검증하는 것을 권장합니다.
                  </span>
                </label>
              )}
            </div>

            {createError && (
              <div className="mt-4 px-4 py-3 bg-red-500/10 border border-red-500/40 rounded-lg text-sm text-red-400">
                {createError}
              </div>
            )}

            <div className="flex gap-3 mt-6">
              <button
                onClick={() => { setShowForm(false); setCreateError(null); }}
                className="flex-1 px-4 py-2 bg-slate-700 hover:bg-slate-600 text-slate-300 rounded-lg transition-colors"
              >
                취소
              </button>
              <button
                onClick={handleCreate}
                disabled={cannotCreate}
                className="flex-1 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white font-bold rounded-lg transition-colors disabled:opacity-50"
              >
                {createSession.isPending ? '생성 중...' : '세션 생성'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
