'use client';

import { useState, useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  useCreateTradingSession, useCreateMultipleTradingSessions,
  useStartTradingSession, useStopTradingSession, useEmergencyStopSession,
  useDeleteTradingSession, useEmergencyStopAll,
} from '@/hooks';
import { strategyApi, tradingApi } from '@/lib/api';
import { getStrategyAvailability, isSessionStrategy } from '@/lib/strategyAvailability';
import { BlockedStrategyList } from '@/components/trading/BlockedStrategyList';
import type { LiveTradingStartRequest, StrategyInfo } from '@/lib/types';
import { parseEntryFilter, parseMaxHoldHours, parseVolTarget, sessionCreationOptions, type EntryFilterInput, type VolTargetInput } from '@/lib/tradingFormOptions';
import { EntryFilterFields } from '@/components/backtest/EntryFilterFields';
import { MaxHoldHoursField } from '@/components/session-create/MaxHoldHoursField';
import { VolTargetFields } from '@/components/session-create/VolTargetFields';
import { num, str } from '@/lib/sessionDetail/format';
import { strict, isArr, isObj, useDetailQuery, useNow, dataOf } from '@/lib/sessionDetail/query';
import { Metric, MetricRow, Unknown, Val } from '@/components/session-detail/ui';
import { SessionListView, type Row } from '@/components/session-list/SessionListView';
import { EntryPauseBanner } from '@/components/trading/EntryPauseBanner';
import { PageHeader, SlideModal } from '@/components/ui/MinimalLayout';

const COIN_OPTIONS = [
  'KRW-BTC', 'KRW-ETH', 'KRW-XRP', 'KRW-SOL', 'KRW-DOGE',
  'KRW-ADA', 'KRW-AVAX', 'KRW-DOT', 'KRW-MATIC', 'KRW-LINK',
];

const TIMEFRAME_OPTIONS = [
  { value: 'M1', label: '1분' },
  { value: 'M5', label: '5분' },
  { value: 'M15', label: '15분' },
  { value: 'H1', label: '1시간' },
  { value: 'H4', label: '4시간' },
  { value: 'D1', label: '1일' },
];

const defaultForm: LiveTradingStartRequest = {
  strategyType: 'COMPOSITE_MOMENTUM_ICHIMOKU_V2',
  coinPair: 'KRW-BTC',
  timeframe: 'M15',
  initialCapital: 10000,
  stopLossPct: 5,
  investRatio: 80,
  allowExperimentalLive: false,
};

const INPUT_CLS = 'w-full rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white disabled:opacity-60 disabled:cursor-not-allowed dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]';

export default function TradingPage() {
  // 목록·요약은 엄격 조회(실패=조회 실패, 빈 목록과 구분). 쓰기는 기존 hook 그대로.
  const now = useNow();
  const qc = useQueryClient();
  const sessions = useDetailQuery<Row[]>({ key: ['session-list', 'LIVE'], now, intervalMs: 5000, fetch: () => strict(tradingApi.listSessions(), isArr) });
  const status = useDetailQuery<Row>({ key: ['session-list', 'LIVE', 'status'], now, intervalMs: 5000, fetch: () => strict(tradingApi.getStatus(), isObj) });
  const health = useDetailQuery<Row>({ key: ['session-list', 'LIVE', 'health'], now, intervalMs: 10000, fetch: () => strict(tradingApi.getExchangeHealth(), isObj) });
  const after = { onSuccess: () => { qc.invalidateQueries({ queryKey: ['session-list'] }); } };
  const createSession = useCreateTradingSession();
  const createMulti = useCreateMultipleTradingSessions();
  const startSession = useStartTradingSession();
  const stopSession = useStopTradingSession();
  const emergencyStopSession = useEmergencyStopSession();
  const deleteSession = useDeleteTradingSession();
  const emergencyStopAll = useEmergencyStopAll();

  const [showCreateForm, setShowCreateForm] = useState(false);
  const [showEmergencyConfirm, setShowEmergencyConfirm] = useState(false);
  const [form, setForm] = useState<LiveTradingStartRequest>({ ...defaultForm });
  const [entryFilter, setEntryFilter] = useState<EntryFilterInput | null>(null);
  const [volTarget, setVolTarget] = useState<VolTargetInput | null>(null);
  const [maxHoldHours, setMaxHoldHours] = useState('');
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([]);
  const [createError, setCreateError] = useState<string | null>(null);
  const [strategies, setStrategies] = useState<StrategyInfo[]>([]);

  useEffect(() => {
    strategyApi.list().then(res => {
      if (res.success && res.data) {
        setStrategies(res.data.filter(isSessionStrategy));
      }
    }).catch(() => {});
  }, []);

  const isDailySmaIncluded = selectedStrategies.includes('DAILY_SMA20');
  const isDailySmaOnly = isDailySmaIncluded && selectedStrategies.length === 1;
  const choices = strategies.map(strategy => ({
    ...strategy, ...getStrategyAvailability(strategy, form.timeframe),
  }));
  const selectable = choices.filter(s => s.selectable);
  const blocked = choices.filter(s => !s.selectable);
  const selectedBlocked = blocked.filter(s => selectedStrategies.includes(s.name));
  const hasExperimentalSelected = choices.some(
    s => s.codeReadiness === 'EXPERIMENTAL' && selectedStrategies.includes(s.name)
  );
  const entryFilterResult = parseEntryFilter(entryFilter, form.timeframe, isDailySmaIncluded);
  const volTargetResult = parseVolTarget(volTarget, form.timeframe, isDailySmaIncluded);
  const holdHoursResult = parseMaxHoldHours(maxHoldHours);
  const cannotCreate = selectedStrategies.length === 0
    || selectedStrategies.some(name => !selectable.some(s => s.name === name))
    || (hasExperimentalSelected && !form.allowExperimentalLive)
    || Boolean(entryFilterResult.error || holdHoursResult.error || volTargetResult.error);

  // DAILY_SMA20 단독 선택으로 전환되면(복수 선택 해제 포함) 항상 H1로 보정한다.
  useEffect(() => {
    if (isDailySmaOnly && form.timeframe !== 'H1') {
      setForm(prev => ({ ...prev, timeframe: 'H1' }));
    }
  }, [isDailySmaOnly, form.timeframe]);

  // 전체 비상 정지 버튼 활성 판단 — 목록 조회가 실패·미확인이면 막지 않는다(서버가 판단).
  const runningKnown = dataOf(sessions)?.filter(s => s.status === 'RUNNING').length;

  const openCreateForm = (initialForm: LiveTradingStartRequest, initialStrategies: string[]) => {
    setForm({ ...initialForm });
    setSelectedStrategies(initialStrategies);
    setEntryFilter(null);
    setVolTarget(null);
    setMaxHoldHours('');
    setCreateError(null);
    setShowCreateForm(true);
  };

  const closeCreateForm = () => {
    setShowCreateForm(false);
    setForm({ ...defaultForm });
    setSelectedStrategies([]);
    setCreateError(null);
  };

  const handleCreate = () => {
    if (cannotCreate) return;
    setCreateError(null);
    const onError = (err: unknown) => {
      const msg = (err as { response?: { data?: { message?: string } }; message?: string })
        ?.response?.data?.message ?? (err as { message?: string })?.message ?? '세션 생성에 실패했습니다.';
      setCreateError(msg);
    };
    const onSuccess = () => { setShowCreateForm(false); setForm({ ...defaultForm }); setSelectedStrategies([]); };

    const options = sessionCreationOptions(entryFilterResult.value, holdHoursResult.value, form.strategyParams, volTargetResult.value);
    if (selectedStrategies.length >= 2) {
      createMulti.mutate({
        strategyTypes: selectedStrategies,
        coinPair: form.coinPair,
        timeframe: form.timeframe,
        initialCapital: form.initialCapital,
        stopLossPct: form.stopLossPct,
        investRatio: form.investRatio,
        allowExperimentalLive: form.allowExperimentalLive,
        ...options,
      }, { onSuccess, onError });
    } else {
      createSession.mutate({ ...form, strategyType: selectedStrategies[0], ...options }, { onSuccess, onError });
    }
  };

  const handleEmergencyStopAll = () => {
    emergencyStopAll.mutate(undefined, { onSettled: () => setShowEmergencyConfirm(false) });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="실전 매매"
        subtitle="LIVE(고정 코인) 세션 목록 · 행을 눌러 상세 확인"
        actions={
          <>
            <button
              type="button"
              onClick={() => openCreateForm(defaultForm, [])}
              className="rounded-xl bg-[#3182f6] hover:bg-[#1b64da] px-4 py-2.5 text-sm font-bold text-white transition-colors cursor-pointer"
            >
              + 새 세션
            </button>
            <button
              type="button"
              onClick={() => setShowEmergencyConfirm(true)}
              disabled={runningKnown === 0 && sessions.state === 'ok' && !sessions.stale}
              className="rounded-xl border border-rose-300 dark:border-rose-500/40 bg-rose-500/10 hover:bg-rose-500/20 px-4 py-2.5 text-sm font-bold text-rose-700 dark:text-rose-300 transition-colors disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
            >
              EMERGENCY STOP ALL
            </button>
          </>
        }
      />

      <EntryPauseBanner />

      {/* 전체 비상 정지 확인 모달 */}
      <SlideModal
        open={showEmergencyConfirm}
        onClose={() => setShowEmergencyConfirm(false)}
        title="전체 비상 정지 확인"
        subtitle="실행 중인 모든 실전 세션과 대기 주문에 즉시 영향을 줍니다"
        maxWidthClass="max-w-md"
      >
        <p className="text-sm text-[#4e5968] dark:text-[#d1d6db] mb-3">모든 세션에 대해 다음 작업이 즉시 실행됩니다:</p>
        <ul className="text-sm text-[#8b95a1] mb-6 space-y-1.5 list-disc list-inside">
          <li>실행 중인 모든 세션 비상 정지</li>
          <li>모든 대기/진행 중인 주문 취소</li>
          <li>자동매매 즉시 중단</li>
        </ul>
        <div className="flex gap-2.5">
          <button
            type="button"
            onClick={() => setShowEmergencyConfirm(false)}
            className="flex-1 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-[#f2f4f6] dark:bg-[#20232d] px-4 py-2.5 text-sm font-semibold text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#e5e8eb] dark:hover:bg-[#282c38] transition-colors cursor-pointer"
          >
            취소
          </button>
          <button
            type="button"
            onClick={handleEmergencyStopAll}
            disabled={emergencyStopAll.isPending}
            className="flex-1 rounded-xl bg-rose-600 hover:bg-rose-700 px-4 py-2.5 text-sm font-bold text-white transition-colors disabled:opacity-50 cursor-pointer"
          >
            {emergencyStopAll.isPending ? '처리 중...' : '전체 비상 정지'}
          </button>
        </div>
      </SlideModal>

      {/* 새 세션 생성 모달 */}
      <SlideModal
        open={showCreateForm}
        onClose={closeCreateForm}
        title="새 매매 세션 생성"
        subtitle="고정 코인 LIVE 세션을 설정합니다"
        maxWidthClass="max-w-lg"
      >
        <div className="space-y-4">
          {/* 전략 선택 (체크박스 멀티) */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5]">
                전략
                <span className="ml-2 rounded-full bg-[#e8f3ff] dark:bg-[#4b94ff]/15 px-2 py-0.5 text-[11px] font-bold text-[#3182f6] dark:text-[#4b94ff]">
                  {selectedStrategies.length}개 선택
                </span>
              </label>
              <div className="flex gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setSelectedStrategies(selectable.map(s => s.name))}
                  className="text-[#8b95a1] hover:text-[#3182f6] transition-colors cursor-pointer"
                >전체 선택</button>
                <span className="text-[#e5e8eb] dark:text-[#282c38]">|</span>
                <button
                  type="button"
                  onClick={() => setSelectedStrategies([])}
                  className="text-[#8b95a1] hover:text-[#4e5968] dark:hover:text-[#d1d6db] transition-colors cursor-pointer"
                >전체 해제</button>
              </div>
            </div>
            <div className="rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-[#f9fafb] dark:bg-[#14161c] p-2 space-y-1 max-h-48 overflow-y-auto">
              {[...selectable, ...selectedBlocked].map(s => {
                const recCoins = s.recommendedCoins ?? [];
                return (
                  <label key={s.name} className="flex items-center gap-2.5 px-2.5 py-2 hover:bg-white dark:hover:bg-[#181a21] rounded-lg cursor-pointer transition-colors">
                    <input
                      type="checkbox"
                      checked={selectedStrategies.includes(s.name)}
                      onChange={e => {
                        if (e.target.checked) {
                          setSelectedStrategies(prev => [...prev, s.name]);
                        } else {
                          setSelectedStrategies(prev => prev.filter(x => x !== s.name));
                        }
                      }}
                      className="accent-[#3182f6] flex-shrink-0"
                    />
                    <span className="text-sm font-medium text-[#191f28] dark:text-[#f3f5f8] flex-1 break-all">
                      {s.name}
                      {!s.selectable && <span className="block text-xs text-amber-700 dark:text-amber-300">{s.blockReasons.join(' · ')}</span>}
                    </span>
                    {s.status === 'LIMITED_TEST' && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/15 text-amber-700 dark:text-amber-300 flex-shrink-0">
                        제한 시험
                      </span>
                    )}
                    {recCoins.length > 0 && (
                      <span className="flex gap-1 flex-shrink-0">
                        {recCoins.map(coin => (
                          <span key={coin} className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#e8f3ff] dark:bg-[#4b94ff]/15 text-[#3182f6] dark:text-[#7db3ff]">
                            {coin}
                          </span>
                        ))}
                      </span>
                    )}
                  </label>
                );
              })}
              {selectable.length === 0 && (
                <p className="text-xs text-[#8b95a1] px-2 py-2">현재 주기에 선택할 수 있는 전략이 없습니다.</p>
              )}
            </div>
            <BlockedStrategyList strategies={blocked.filter(s => !selectedStrategies.includes(s.name))} />
            {selectedStrategies.length === 0 && (
              <p className="text-xs text-rose-600 dark:text-rose-400 mt-1">전략을 최소 1개 선택하세요.</p>
            )}
            {selectedStrategies.length >= 2 && (
              <p className="text-xs text-[#3182f6] dark:text-[#4b94ff] mt-1">{selectedStrategies.length}개 세션이 동시에 생성됩니다.</p>
            )}
          </div>

          {/* 코인 선택 */}
          <div>
            <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">코인</label>
            <select
              value={form.coinPair}
              onChange={e => setForm({ ...form, coinPair: e.target.value })}
              className={INPUT_CLS}
            >
              {COIN_OPTIONS.map(c => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          {/* 타임프레임 */}
          <div>
            <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">타임프레임</label>
            <select
              value={form.timeframe}
              disabled={isDailySmaOnly}
              onChange={e => setForm({ ...form, timeframe: e.target.value })}
              className={INPUT_CLS}
            >
              {TIMEFRAME_OPTIONS.map(t => (
                <option key={t.value} value={t.value}>{t.label}</option>
              ))}
            </select>
            {isDailySmaIncluded && (
              <p className="text-xs text-amber-700 dark:text-amber-400 mt-1">
                DAILY_SMA20은 H1(1시간) 전용입니다.
                {isDailySmaOnly
                  ? ' H1로 자동 고정되었습니다.'
                  : form.timeframe !== 'H1'
                    ? ' H1 외 타임프레임에서는 DAILY_SMA20 생성이 거부됩니다. H1을 선택하거나 DAILY_SMA20을 해제하세요.'
                    : ' H1로 실행됩니다.'}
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
              className={INPUT_CLS}
            />
            <p className="text-xs text-[#8b95a1] mt-1">최소 10,000 KRW</p>
          </div>

          {/* 손절률 / 투자비율 */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">손절률 (%)</label>
              <input
                type="number"
                value={form.stopLossPct ?? 5}
                onChange={e => setForm({ ...form, stopLossPct: Number(e.target.value) })}
                min={1}
                max={50}
                step={0.5}
                className={INPUT_CLS}
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] mb-1.5">투자 비율 (%)</label>
              <input
                type="number"
                value={form.investRatio ?? 80}
                onChange={e => setForm({ ...form, investRatio: Number(e.target.value) })}
                min={1}
                max={100}
                step={1}
                className={INPUT_CLS}
              />
              <p className="text-xs text-[#8b95a1] mt-1">가용금액의 {form.investRatio ?? 80}% 매수</p>
            </div>
          </div>

          {/* 고급 옵션 (기존 필드 보존) */}
          <div className="rounded-2xl border border-[#e5e8eb] bg-[#f9fafb] p-4 space-y-3 dark:border-[#282c38] dark:bg-[#14161c]">
            <MaxHoldHoursField value={maxHoldHours} onChange={setMaxHoldHours} error={holdHoursResult.error} />
            <EntryFilterFields
              values={entryFilter}
              onChange={setEntryFilter}
              timeframe={form.timeframe}
              includesDailySma={isDailySmaIncluded}
              error={entryFilterResult.error}
            />
            <VolTargetFields values={volTarget} onChange={setVolTarget} error={volTargetResult.error} />
          </div>

          {hasExperimentalSelected && (
            <label className="flex items-start gap-2.5 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 cursor-pointer">
              <input
                type="checkbox"
                checked={!!form.allowExperimentalLive}
                onChange={e => setForm({ ...form, allowExperimentalLive: e.target.checked })}
                className="accent-amber-500 mt-0.5 flex-shrink-0"
              />
              <span className="text-xs text-amber-800 dark:text-amber-300 leading-relaxed">
                <strong>EXPERIMENTAL(실험) 전략 포함:</strong> 운영 모의투자 검증이 충분하지 않은 전략의 실전 투입에 명시적으로 동의합니다.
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
            onClick={closeCreateForm}
            className="flex-1 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-[#f2f4f6] dark:bg-[#20232d] px-4 py-2.5 text-sm font-semibold text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#e5e8eb] dark:hover:bg-[#282c38] transition-colors cursor-pointer"
          >
            취소
          </button>
          <button
            type="button"
            onClick={handleCreate}
            disabled={createSession.isPending || createMulti.isPending || cannotCreate}
            className="flex-1 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] px-4 py-2.5 text-sm font-bold text-white transition-colors disabled:opacity-50 cursor-pointer"
          >
            {(createSession.isPending || createMulti.isPending)
              ? '생성 중...'
              : selectedStrategies.length >= 2
                ? `${selectedStrategies.length}개 세션 생성`
                : '세션 생성'}
          </button>
        </div>
      </SlideModal>

      {/* 요약 — 서버 집계값만. 목록 필터와 무관하며 화면에서 합계를 만들지 않는다. */}
      <MetricRow>
        <Metric label="운영 세션(서버)" value={status.state !== 'ok' ? <Unknown label={status.state === 'error' ? '조회 실패' : '불러오는 중'} />
          : <span className="tabular-nums">{numText(status.data.runningSessions)} <span className="text-sm font-normal text-[#8b95a1]">/ {numText(status.data.totalSessions)}</span></span>}
          sub={status.state === 'ok' && status.stale ? '마지막 확인 기준' : undefined}
          note="LIVE 세션 중 RUNNING 수 / 전체 수. (원천: /trading/status runningSessions·totalSessions)" />
        <Metric label="거래소 상태(전역)" value={health.state !== 'ok' ? <Unknown label={health.state === 'error' ? '조회 실패' : '불러오는 중'} />
          : str(health.data.status) ?? <Unknown />}
          sub={health.state === 'ok' && <>지연 {num(health.data.latencyMs).ok ? `${String(health.data.latencyMs)}ms` : '미확인'} · 전역 WS {health.data.webSocketConnected === true ? '연결' : health.data.webSocketConnected === false ? '끊김' : '미확인'}</>}
          note="전역 거래소·WS 상태. 세션별 구독·시세 정상의 근거가 아님. (원천: /trading/health/exchange)" />
        <Metric label="OPEN 포지션(LIVE 전체)" value={status.state !== 'ok' ? <Unknown label={status.state === 'error' ? '조회 실패' : '불러오는 중'} /> : numText(status.data.openPositions)}
          note="서버가 센 LIVE OPEN 포지션 수. CLOSING 은 포함하지 않음. (원천: openPositions)" />
        <Metric label="LIVE 전체 저장 손익(서버)" value={status.state !== 'ok' ? <Unknown label={status.state === 'error' ? '조회 실패' : '불러오는 중'} /> : <Val raw={status.data.totalPnl} pnl />}
          note="서버가 LIVE 전체 포지션의 저장 실현+미실현을 합한 값. 순손익·평가손익으로 단정하지 않음. 목록 필터와 무관. (원천: totalPnl)" />
      </MetricRow>

      <SessionListView kind="LIVE" list={sessions} now={now} defaultFilter="running"
        onCreateFirst={() => setShowCreateForm(true)}
        controls={{
          onStart: id => startSession.mutate(id, after),
          onStop: id => stopSession.mutate(id, after),
          onEmergency: id => emergencyStopSession.mutate(id, after),
          onDelete: id => deleteSession.mutate(id, after),
          pendingId: [startSession, stopSession, emergencyStopSession, deleteSession].find(m => m.isPending)?.variables ?? null,
        }} />
    </div>
  );
}

const numText = (v: unknown) => (num(v).ok ? String(v) : '미확인');
