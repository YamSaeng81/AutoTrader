'use client';

import { useState, useEffect, useCallback } from 'react';
import { PageHeader, KpiMetricCard, SlideModal } from '@/components/ui/MinimalLayout';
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
import { Unknown } from '@/components/session-detail/ui';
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

  const closeCreate = useCallback(() => { setShowForm(false); setCreateError(null); }, []);

  return (
    <div className="space-y-6">
      <PageHeader
        title="동적 멀티코인"
        subtitle="거래량 상위 코인을 실시간 필터링해 선택한 전략으로 자동 매매"
        actions={
          <button
            onClick={openCreate}
            className="px-4 py-2.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white text-sm font-bold transition-colors cursor-pointer"
          >
            + 새 세션
          </button>
        }
      />

      <EntryPauseBanner />

      {/* 요약 — 목록 응답의 세션 수만 센다(금액 합계는 만들지 않음). 보유 여부는 세션 단계 필드이지 보유 확정이 아니다. */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <KpiMetricCard label="운영 중"
          value={listRows ? `${listRows.filter(r => r.status === 'RUNNING').length}개` : <Unknown label={sessions.state === 'error' ? '조회 실패' : '불러오는 중'} />}
          tone="active"
          sub={listRows ? `응답 세션 ${listRows.length}개 (원천: GET /dynamic-sessions)${sessions.state === 'ok' && sessions.stale ? ' · 마지막 확인 기준' : ''}` : undefined} />
        <KpiMetricCard label="보유 감시 단계"
          value={listRows ? `${listRows.filter(r => r.status === 'RUNNING' && r.scanState === 'POSITION_MONITORING').length}개` : <Unknown />}
          sub="scanState=POSITION_MONITORING — 실제 보유 확정은 상세 보유 이력" />
        <KpiMetricCard label="자금 모드 미확인"
          value={listRows ? `${listRows.filter(r => r.tradingMode !== 'REAL' && r.tradingMode !== 'PAPER').length}개` : <Unknown />}
          tone={listRows && listRows.some(r => r.tradingMode !== 'REAL' && r.tradingMode !== 'PAPER') ? 'warning' : 'neutral'}
          sub="tradingMode 없음/알 수 없음 — REAL 로 간주하지 않음" />
      </div>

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
      <SlideModal open={showForm} onClose={closeCreate} title="동적 멀티코인 세션 생성"
        subtitle="필드·유효성 검증은 기존과 동일합니다">
          <div>

            <div className="space-y-4">
              {/* 매매 모드 */}
              <div>
                <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">매매 모드</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, tradingMode: 'REAL' })}
                    className={`px-3 py-2.5 rounded-xl border text-sm font-semibold transition-colors cursor-pointer ${
                      form.tradingMode === 'REAL'
                        ? 'bg-rose-500/12 border-rose-500 text-rose-700 dark:text-rose-300'
                        : 'bg-[#f9fafb] border-[#e5e8eb] text-[#4e5968] hover:bg-[#f2f4f6] dark:bg-[#14161c] dark:border-[#282c38] dark:text-[#b0b8c5] dark:hover:bg-[#20232d]'
                    }`}
                  >
                    실전 (REAL)
                  </button>
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, tradingMode: 'PAPER' })}
                    className={`px-3 py-2.5 rounded-xl border text-sm font-semibold transition-colors cursor-pointer ${
                      form.tradingMode === 'PAPER'
                        ? 'bg-[#e8f3ff] border-[#3182f6] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:border-[#4b94ff] dark:text-[#7db3ff]'
                        : 'bg-[#f9fafb] border-[#e5e8eb] text-[#4e5968] hover:bg-[#f2f4f6] dark:bg-[#14161c] dark:border-[#282c38] dark:text-[#b0b8c5] dark:hover:bg-[#20232d]'
                    }`}
                  >
                    모의 (PAPER)
                  </button>
                </div>
                <p className="text-xs text-[#8b95a1] mt-1.5">
                  {form.tradingMode === 'REAL'
                    ? '실제 자본으로 거래소에 주문을 제출합니다.'
                    : '동일한 전략·게이트·SL/TP 로직으로 체결만 시뮬레이션합니다. 실제 자본은 사용되지 않습니다.'}
                </p>
              </div>

              {/* 전략 */}
              <div>
                <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">전략</label>
                <select
                  value={form.strategyType}
                  onChange={e => {
                    const nextStrategy = e.target.value;
                    setForm(prev => nextStrategy === 'DAILY_SMA20'
                      ? { ...prev, strategyType: nextStrategy, timeframe: 'H1', watchlistRefreshMin: WATCHLIST_REFRESH_DEFAULTS['H1'] ?? prev.watchlistRefreshMin }
                      : { ...prev, strategyType: nextStrategy });
                  }}
                  className="w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]"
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
                  <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">{selectedStrategy.blockReasons.join(' · ')}</p>
                )}
                <BlockedStrategyList strategies={blocked.filter(s => s.name !== form.strategyType)} />
              </div>

              {/* 타임프레임 */}
              <div>
                <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">타임프레임</label>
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
                  className="w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white disabled:opacity-60 disabled:cursor-not-allowed dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]"
                >
                  {TIMEFRAME_OPTIONS.map(t => (
                    <option key={t.value} value={t.value}>{t.label}</option>
                  ))}
                </select>
                {form.strategyType === 'DAILY_SMA20' && (
                  <p className="text-xs text-amber-700 dark:text-amber-400 mt-1">
                    DAILY_SMA20 전략은 H1(1시간) 전용으로 자동 고정됩니다.
                  </p>
                )}
              </div>

              {/* 투자금 */}
              <div>
                <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">투자 원금 (KRW)</label>
                <input
                  type="number"
                  value={form.initialCapital}
                  onChange={e => setForm({ ...form, initialCapital: Number(e.target.value) })}
                  min={10000}
                  step={10000}
                  className="w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]"
                />
              </div>

              {/* 손절률 / 투자비율 */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">손절률 (%)</label>
                  <input
                    type="number"
                    value={form.stopLossPct}
                    onChange={e => setForm({ ...form, stopLossPct: Number(e.target.value) })}
                    min={1} max={50} step={0.5}
                    className="w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">투자 비율 (%)</label>
                  <input
                    type="number"
                    value={form.investRatio}
                    onChange={e => setForm({ ...form, investRatio: Number(e.target.value) })}
                    min={1} max={100} step={1}
                    className="w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]"
                  />
                </div>
              </div>

              {/* 워치리스트 필터 설정 */}
              <div className="rounded-2xl border border-[#e5e8eb] bg-[#f9fafb] p-4 space-y-3 dark:border-[#282c38] dark:bg-[#14161c]">
                <p className="text-xs font-bold text-[#4e5968] dark:text-[#d1d6db] tracking-wide">워치리스트 필터</p>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-[#8b95a1] mb-1">후보 수 (거래량 상위)</label>
                    <input
                      type="number"
                      value={form.maxCandidateSize}
                      onChange={e => setForm({ ...form, maxCandidateSize: Number(e.target.value) })}
                      min={10} max={100} step={5}
                      className="w-full rounded-xl border border-[#e5e8eb] bg-white px-3 py-2 text-sm text-[#191f28] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[#8b95a1] mb-1">최종 감시 종목 수</label>
                    <input
                      type="number"
                      value={form.targetWatchSize}
                      onChange={e => setForm({ ...form, targetWatchSize: Number(e.target.value) })}
                      min={3} max={30} step={1}
                      className="w-full rounded-xl border border-[#e5e8eb] bg-white px-3 py-2 text-sm text-[#191f28] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[#8b95a1] mb-1">최소 ATR% (변동성)</label>
                    <input
                      type="number"
                      value={form.minAtrPct}
                      onChange={e => setForm({ ...form, minAtrPct: Number(e.target.value) })}
                      min={0.1} max={10} step={0.1}
                      className="w-full rounded-xl border border-[#e5e8eb] bg-white px-3 py-2 text-sm text-[#191f28] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[#8b95a1] mb-1">최대 스프레드%</label>
                    <input
                      type="number"
                      value={form.maxSpreadPct}
                      onChange={e => setForm({ ...form, maxSpreadPct: Number(e.target.value) })}
                      min={0.01} max={1} step={0.01}
                      className="w-full rounded-xl border border-[#e5e8eb] bg-white px-3 py-2 text-sm text-[#191f28] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8]"
                    />
                  </div>
                  <div className="col-span-2">
                    <label className="block text-xs text-[#8b95a1] mb-1">
                      감시목록 갱신 주기 (분)
                      <span className="ml-2 text-[#8b95a1]">
                        — {form.timeframe} 추천: {WATCHLIST_REFRESH_DEFAULTS[form.timeframe] ?? '—'}분
                      </span>
                    </label>
                    <input
                      type="number"
                      value={form.watchlistRefreshMin}
                      onChange={e => setForm({ ...form, watchlistRefreshMin: Number(e.target.value) })}
                      min={5} max={1440} step={5}
                      className="w-full rounded-xl border border-[#e5e8eb] bg-white px-3 py-2 text-sm text-[#191f28] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8]"
                    />
                    <p className="text-xs text-[#8b95a1] mt-1">
                      짧을수록 시장 변화에 빠르게 반응하지만 API 호출 증가
                    </p>
                  </div>
                </div>
              </div>

              <div className="space-y-4 rounded-2xl border border-[#e5e8eb] bg-[#f9fafb] p-4 dark:border-[#282c38] dark:bg-[#14161c]">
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
                <label className="flex items-start gap-2.5 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={form.allowExperimentalLive}
                    onChange={e => setForm({ ...form, allowExperimentalLive: e.target.checked })}
                    className="accent-amber-500 mt-0.5 flex-shrink-0"
                  />
                  <span className="text-xs text-amber-800 dark:text-amber-300 leading-relaxed">
                    <strong>EXPERIMENTAL(실험) 전략 실자본 투입 동의:</strong> 모의투자(PAPER)로 먼저 장기 검증하는 것을 권장합니다.
                  </span>
                </label>
              )}
            </div>

            {createError && (
              <div className="mt-4 px-4 py-3 bg-rose-500/10 border border-rose-500/30 rounded-xl text-sm text-rose-700 dark:text-rose-300">
                {createError}
              </div>
            )}

            <div className="flex gap-2.5 mt-6">
              <button
                type="button"
                onClick={closeCreate}
                className="flex-1 px-4 py-2.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-[#f2f4f6] dark:bg-[#20232d] text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#e5e8eb] dark:hover:bg-[#282c38] text-sm font-semibold transition-colors cursor-pointer"
              >
                취소
              </button>
              <button
                type="button"
                onClick={handleCreate}
                disabled={cannotCreate}
                className="flex-1 px-4 py-2.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white text-sm font-bold transition-colors disabled:opacity-50 cursor-pointer"
              >
                {createSession.isPending ? '생성 중...' : '세션 생성'}
              </button>
            </div>
          </div>
      </SlideModal>
    </div>
  );
}
