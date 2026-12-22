'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import { getRiskConfigLoadState, getRegisteredRiskMismatches, REGISTERED_RISK_LIMITS } from '@/lib/riskConfig';
import { useRiskConfig, useUpdateRiskConfig } from '@/hooks';

type FormState = {
  // 포트폴리오 수준
  maxDailyLossPct: number;
  maxWeeklyLossPct: number;
  maxMonthlyLossPct: number;
  maxPositions: number;
  cooldownMinutes: number;
  portfolioLimitKrw: number;
  // 서킷 브레이커
  circuitBreakerEnabled: boolean;
  mddThresholdPct: number;
  consecutiveLossLimit: number;
  // 포지션 수준 (ExitRuleConfig)
  stopLossPct: number;
  takeProfitMultiplier: number;
  trailingEnabled: boolean;
  trailingTpMarginPct: number;
  trailingSlMarginPct: number;
  investRatioPct: number;
};

const DEFAULTS: FormState = {
  maxDailyLossPct: 3.0,
  maxWeeklyLossPct: 7.0,
  maxMonthlyLossPct: 15.0,
  maxPositions: 3,
  cooldownMinutes: 60,
  portfolioLimitKrw: 0,
  circuitBreakerEnabled: true,
  mddThresholdPct: 20.0,
  consecutiveLossLimit: 5,
  stopLossPct: 5.0,
  takeProfitMultiplier: 2.0,
  trailingEnabled: true,
  trailingTpMarginPct: 0.5,
  trailingSlMarginPct: 0.3,
  investRatioPct: 80.0,
};

const errorClass = 'rounded-lg border border-red-700 bg-red-50 px-4 py-3 text-sm text-red-950 dark:border-red-400 dark:bg-red-950 dark:text-red-100';

function formatRiskLimit(value: number | null | undefined) {
  return value == null ? '값 없음' : `${value}%`;
}

export default function RiskConfigPage() {
  const { data: config, isLoading, isError, isFetching, refetch } = useRiskConfig();
  const loadState = getRiskConfigLoadState({ config, isLoading, isError });
  const updateConfig = useUpdateRiskConfig();
  const [form, setForm] = useState<FormState>(DEFAULTS);

  // config 는 서버에서 온 값이다. 이전에는 useEffect 안에서 setForm 을 호출했는데,
  // 그러면 값이 도착한 뒤 한 번 더 렌더가 돌면서 폼이 뒤늦게 채워진다
  // (react-hooks/set-state-in-effect). React 가 문서화한 "렌더 중 상태 조정" 패턴으로 바꾼다.
  const [syncedConfig, setSyncedConfig] = useState<typeof config>(undefined);
  if (config && syncedConfig !== config) {
    setSyncedConfig(config);
    setForm({
      maxDailyLossPct: config.maxDailyLossPct ?? DEFAULTS.maxDailyLossPct,
      maxWeeklyLossPct: config.maxWeeklyLossPct ?? DEFAULTS.maxWeeklyLossPct,
      maxMonthlyLossPct: config.maxMonthlyLossPct ?? DEFAULTS.maxMonthlyLossPct,
      maxPositions: config.maxPositions ?? DEFAULTS.maxPositions,
      cooldownMinutes: config.cooldownMinutes ?? DEFAULTS.cooldownMinutes,
      portfolioLimitKrw: config.portfolioLimitKrw ?? DEFAULTS.portfolioLimitKrw,
      circuitBreakerEnabled: config.circuitBreakerEnabled ?? DEFAULTS.circuitBreakerEnabled,
      mddThresholdPct: config.mddThresholdPct ?? DEFAULTS.mddThresholdPct,
      consecutiveLossLimit: config.consecutiveLossLimit ?? DEFAULTS.consecutiveLossLimit,
      stopLossPct: config.stopLossPct ?? DEFAULTS.stopLossPct,
      takeProfitMultiplier: config.takeProfitMultiplier ?? DEFAULTS.takeProfitMultiplier,
      trailingEnabled: config.trailingEnabled ?? DEFAULTS.trailingEnabled,
      trailingTpMarginPct: config.trailingTpMarginPct ?? DEFAULTS.trailingTpMarginPct,
      trailingSlMarginPct: config.trailingSlMarginPct ?? DEFAULTS.trailingSlMarginPct,
      investRatioPct: config.investRatioPct ?? DEFAULTS.investRatioPct,
    });
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (loadState !== 'ready' || isFetching || updateConfig.isPending) return;
    updateConfig.mutate(form);
  };

  const num = (key: keyof FormState) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [key]: Number(e.target.value) });

  const toggle = (key: keyof FormState) => () =>
    setForm({ ...form, [key]: !form[key as keyof typeof form] });

  const savedMismatches = config ? getRegisteredRiskMismatches(config) : [];
  const draftDailyMismatch = form.maxDailyLossPct !== config?.maxDailyLossPct
    && form.maxDailyLossPct !== REGISTERED_RISK_LIMITS.maxDailyLossPct;

  return (
    <div className="max-w-2xl space-y-6">
      <PageHeader title="리스크 설정" subtitle="자동매매의 리스크 관리 파라미터를 설정합니다 — 백테스트·모의매매·실전매매 공통 적용" />

      <EntryPauseNotice />

      {loadState === 'loading' && <p role="status" className="text-sm text-slate-700 dark:text-slate-300">리스크 설정을 불러오는 중입니다…</p>}
      {loadState === 'error' && (
        <div className={errorClass}>
          <p role="alert">리스크 설정을 확인할 수 없습니다. 설정을 다시 불러온 뒤 저장할 수 있습니다.</p>
          <button type="button" onClick={() => void refetch()} disabled={isFetching}
            className="mt-2 font-semibold underline underline-offset-2 disabled:cursor-wait">
            {isFetching ? '다시 불러오는 중…' : '다시 시도'}
          </button>
        </div>
      )}

      {loadState === 'ready' && config && (
        <>
          <section aria-label="실자금 진입 사전 등록 기준" className="rounded-lg border border-amber-700 bg-amber-50 px-4 py-3 text-sm text-amber-950 dark:border-amber-400 dark:bg-amber-950 dark:text-amber-100">
            <h2 className="font-semibold">실자금 진입 사전 등록 기준</h2>
            <p className="mt-1">공유 풀 손실 가드가 활성화된 사전 등록 단계(1·2단계)에서는 아래 두 값 중 하나라도 기준과 다르면 실자금 신규 진입이 차단됩니다 (<code>RISK_CONFIG_MISMATCH</code>).</p>
            <ul className="mt-2 list-disc space-y-1 pl-5">
              <li>최근 24시간 손실 한도 (<code>maxDailyLossPct</code>) {REGISTERED_RISK_LIMITS.maxDailyLossPct.toFixed(1)}% · 서버 값 {formatRiskLimit(config.maxDailyLossPct)}</li>
              <li>단계 누적 손실 한도 (<code>maxPortfolioDrawdownPct</code>) {REGISTERED_RISK_LIMITS.maxPortfolioDrawdownPct.toFixed(1)}% · 서버 값 {formatRiskLimit(config.maxPortfolioDrawdownPct)} (읽기 전용)</li>
            </ul>
            {config.id == null ? (
              <p className="mt-2 font-semibold">서버가 저장된 설정 없이 코드 기본값을 반환했습니다. 설정 행이 없으면 실자금 신규 진입이 차단됩니다.</p>
            ) : savedMismatches.length > 0 && (
              <p className="mt-2 font-semibold">서버 설정에 사전 등록 기준과 다른 값이 있습니다.</p>
            )}
            {draftDailyMismatch && (
              <p role="status" className="mt-2 font-semibold">입력한 일일 최대 손실률 {formatRiskLimit(form.maxDailyLossPct)}은 사전 등록 기준과 다릅니다.</p>
            )}
          </section>

          <form onSubmit={handleSubmit} className="space-y-6">

            {/* ── 포트폴리오 수준 ── */}
            <section className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-6 space-y-5">
              <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-200 uppercase tracking-wide">포트폴리오 리스크</h2>

              {([
                { key: 'maxDailyLossPct',   label: '일일 최대 손실률',    unit: '%',   step: '0.5', min: 0.5, max: 50 },
                { key: 'maxWeeklyLossPct',  label: '주간 최대 손실률',    unit: '%',   step: '0.5', min: 1,   max: 100 },
                { key: 'maxMonthlyLossPct', label: '월간 최대 손실률',    unit: '%',   step: '1',   min: 1,   max: 100 },
                { key: 'maxPositions',      label: '최대 동시 포지션',    unit: '개',  step: '1',   min: 1,   max: 20 },
                { key: 'cooldownMinutes',   label: '쿨다운 시간',         unit: '분',  step: '10',  min: 0,   max: 1440 },
                { key: 'portfolioLimitKrw', label: '포트폴리오 한도',     unit: 'KRW', step: '100000', min: 0 },
              ] as { key: keyof FormState; label: string; unit: string; step: string; min: number; max?: number }[]).map(
                ({ key, label, unit, step, min, max }) => (
                  <div key={key}>
                    <label htmlFor={key} className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                      {label} <span className="text-slate-700 dark:text-slate-300">({unit})</span>
                    </label>
                    <input
                      type="number" id={key}
                      value={form[key] as number}
                      onChange={num(key)}
                      step={step} min={min} max={max}
                      className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                    />
                  </div>
                )
              )}
            </section>

            {/* ── 서킷 브레이커 ── */}
            <section className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-6 space-y-5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-200 uppercase tracking-wide">서킷 브레이커</h2>
                <button
                  type="button"
                  role="switch" aria-label="서킷 브레이커" aria-checked={form.circuitBreakerEnabled}
                  onClick={toggle('circuitBreakerEnabled')}
                  className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                    form.circuitBreakerEnabled ? 'bg-indigo-600' : 'bg-slate-600'
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                      form.circuitBreakerEnabled ? 'translate-x-6' : 'translate-x-1'
                    }`}
                  />
                </button>
              </div>

              <fieldset disabled={!form.circuitBreakerEnabled} className="disabled:cursor-not-allowed">
                <div className="space-y-5">
                  <div>
                    <label htmlFor="mddThresholdPct" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                      세션 MDD 임계값 <span className="text-slate-700 dark:text-slate-300">(%)</span>
                    </label>
                    <input
                      type="number" id="mddThresholdPct" value={form.mddThresholdPct} onChange={num('mddThresholdPct')}
                      step="1" min="5" max="80"
                      className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                    />
                    <p className="text-xs text-slate-700 dark:text-slate-300 mt-1">초과 시 세션 강제 정지</p>
                  </div>
                  <div>
                    <label htmlFor="consecutiveLossLimit" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                      연속 손실 허용 횟수 <span className="text-slate-700 dark:text-slate-300">(회)</span>
                    </label>
                    <input
                      type="number" id="consecutiveLossLimit" value={form.consecutiveLossLimit} onChange={num('consecutiveLossLimit')}
                      step="1" min="1" max="20"
                      className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                    />
                    <p className="text-xs text-slate-700 dark:text-slate-300 mt-1">초과 시 세션 강제 정지</p>
                  </div>
                </div>
              </fieldset>
            </section>

            {/* ── 포지션 수준 (ExitRuleConfig) ── */}
            <section className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-6 space-y-5">
              <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-200 uppercase tracking-wide">포지션 리스크 (백테스트·모의·실전 공통)</h2>

              <div>
                <label htmlFor="stopLossPct" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                  손절 비율 <span className="text-slate-700 dark:text-slate-300">(%)</span>
                </label>
                <input
                  type="number" id="stopLossPct" value={form.stopLossPct} onChange={num('stopLossPct')}
                  step="0.5" min="0.5" max="30"
                  className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                />
              </div>

              <div>
                <label htmlFor="takeProfitMultiplier" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                  익절 배수 <span className="text-slate-700 dark:text-slate-300">(TP% = SL% × 배수)</span>
                </label>
                <input
                  type="number" id="takeProfitMultiplier" value={form.takeProfitMultiplier} onChange={num('takeProfitMultiplier')}
                  step="0.5" min="0.5" max="10"
                  className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                />
                <p className="text-xs text-slate-700 dark:text-slate-300 mt-1">
                  현재: SL {form.stopLossPct}% → TP {(form.stopLossPct * form.takeProfitMultiplier).toFixed(1)}%
                </p>
              </div>

              <div>
                <label htmlFor="investRatioPct" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                  투자 비율 <span className="text-slate-700 dark:text-slate-300">(가용자금 대비 %)</span>
                </label>
                <input
                  type="number" id="investRatioPct" value={form.investRatioPct} onChange={num('investRatioPct')}
                  step="5" min="10" max="100"
                  className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                />
              </div>

              {/* 트레일링 */}
              <div className="border-t border-slate-300 dark:border-slate-600 pt-5 space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-slate-800 dark:text-slate-200">트레일링 스탑</span>
                  <button
                    type="button"
                    role="switch" aria-label="트레일링 스탑" aria-checked={form.trailingEnabled}
                    onClick={toggle('trailingEnabled')}
                    className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                      form.trailingEnabled ? 'bg-indigo-600' : 'bg-slate-600'
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                        form.trailingEnabled ? 'translate-x-6' : 'translate-x-1'
                      }`}
                    />
                  </button>
                </div>

                <fieldset disabled={!form.trailingEnabled} className="space-y-4 disabled:cursor-not-allowed">
                  <div>
                    <label htmlFor="trailingTpMarginPct" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                      트레일링 TP 마진 <span className="text-slate-700 dark:text-slate-300">(고점 대비 %)</span>
                    </label>
                    <input
                      type="number" id="trailingTpMarginPct" value={form.trailingTpMarginPct} onChange={num('trailingTpMarginPct')}
                      step="0.1" min="0.1" max="5"
                      className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                    />
                    <p className="text-xs text-slate-700 dark:text-slate-300 mt-1">고점에서 이 비율 하락 시 익절</p>
                  </div>
                  <div>
                    <label htmlFor="trailingSlMarginPct" className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5">
                      트레일링 SL 조임 마진 <span className="text-slate-700 dark:text-slate-300">(저점 대비 %)</span>
                    </label>
                    <input
                      type="number" id="trailingSlMarginPct" value={form.trailingSlMarginPct} onChange={num('trailingSlMarginPct')}
                      step="0.1" min="0.1" max="5"
                      className="w-full px-4 py-2.5 bg-white dark:bg-slate-950 border border-slate-500 dark:border-slate-400 rounded-lg text-[#191f28] dark:text-[#f3f5f8] focus:border-indigo-700 focus:ring-1 focus:ring-indigo-700 dark:focus:border-indigo-300 dark:focus:ring-indigo-300 outline-none transition-colors"
                    />
                    <p className="text-xs text-slate-700 dark:text-slate-300 mt-1">급락 시 손실 포지션의 손절가 자동 상향</p>
                  </div>
                </fieldset>
              </div>
            </section>

            <div className="flex items-center gap-4">
              <button
                type="submit"
                disabled={isFetching || updateConfig.isPending}
                className="px-6 py-2.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold transition-colors disabled:bg-slate-600 disabled:cursor-not-allowed"
              >
                {updateConfig.isPending ? '저장 중...' : '설정 저장'}
              </button>
              {updateConfig.isSuccess && (
                <span role="status" className="text-green-800 dark:text-green-300 text-sm font-medium">저장되었습니다</span>
              )}
            </div>
            {updateConfig.isError && (
              <p role="alert" className={errorClass}>리스크 설정 저장에 실패했습니다. 입력값을 확인한 뒤 다시 시도해 주세요.</p>
            )}
          </form>
        </>
      )}

      {/* 설명 카드 */}
      <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5">
        <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-200 mb-3">적용 범위</h3>
        <ul className="text-xs text-slate-700 dark:text-slate-300 space-y-2">
          <li>포트폴리오 리스크: 일일/주간/월간 손실률 초과 시 신규 주문 자동 거부.</li>
          <li>서킷 브레이커: 세션 MDD 또는 연속 손실 초과 시 해당 세션 강제 정지.</li>
          <li>포지션 리스크: 백테스트·모의매매·실전매매 모두 동일 SL/TP·트레일링·투자비율 적용.</li>
          <li>포트폴리오 한도: 총 투자 가능 금액 (0 = 무제한).</li>
        </ul>
      </div>
    </div>
  );
}
