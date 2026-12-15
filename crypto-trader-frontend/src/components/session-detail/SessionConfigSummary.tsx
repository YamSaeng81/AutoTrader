import type { ReactNode } from 'react';
import { Badge } from '@/components/session-detail/ui';
import { getSessionConfigSummary, type SessionConfigInput, type SessionConfigKind } from '@/lib/paperSessionBadges';

function SummaryItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-600 dark:text-slate-400">{label}</dt>
      <dd className="mt-1 flex flex-wrap items-center gap-1.5 text-sm font-medium text-slate-800 [overflow-wrap:anywhere] dark:text-slate-100">
        {children}
      </dd>
    </div>
  );
}

export function SessionConfigSummary({ session, kind }: { session: SessionConfigInput; kind: SessionConfigKind }) {
  const config = getSessionConfigSummary(session, kind);

  return (
    <section aria-label="세션 실행·위험 설정" className="rounded-xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-700 dark:bg-slate-900">
      <dl className="flex flex-wrap gap-x-6 gap-y-3">
        {config.executionMode && <SummaryItem label="실행 모드">{config.executionMode}</SummaryItem>}
        <SummaryItem label="진입 품질 필터">
          {config.entryFilterLabels.length > 0
            ? config.entryFilterLabels.map(label => <Badge key={label} tone="info">{label}</Badge>)
            : config.inactiveFilterLabel}
        </SummaryItem>
        <SummaryItem label="역변동성 사이징">
          {config.volTarget ? (
            <>
              <Badge tone="info">{config.volTarget.label}</Badge>
              <span className="text-xs text-slate-600 dark:text-slate-400">최소 {config.volTarget.minScale}×</span>
            </>
          ) : config.inactiveFilterLabel}
        </SummaryItem>
        <SummaryItem label="최대 보유시간">{config.maxHoldLabel}</SummaryItem>
        <SummaryItem label="손절 하한">{config.stopLossLabel}</SummaryItem>
        <SummaryItem label="투자 비율">{config.investRatioLabel}</SummaryItem>
      </dl>
      {config.watchFilters.length > 0 && (
        <section aria-label="감시목록 필터" className="mt-3 space-y-2 border-t border-slate-200 pt-3 dark:border-slate-700">
          <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-100">감시목록 필터</h2>
          <dl className="flex flex-wrap gap-x-6 gap-y-3">
            {config.watchFilters.map(({ label, value }) => (
              <SummaryItem key={label} label={label}>{value}</SummaryItem>
            ))}
          </dl>
        </section>
      )}
    </section>
  );
}
