'use client';

import { useId, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { getDecisionEvidence } from '@/lib/api';
import {
  DECISION_EVIDENCE_DAYS, DECISION_EVIDENCE_PROTECTED_MESSAGE, SETTING_SOURCE_LABEL,
  driftView, formatBlockedReasonLabel, formatSettingValue, hasBlockedReasonLabel, isDecisionEvidenceProtected, resolveDecisionEvidenceSessionType,
  splitDistribution, type DecisionEvidenceDays,
} from '@/lib/decisionEvidence';
import { ExpandableRow } from '@/components/ui/MinimalLayout';
import type { DecisionEvidence, DecisionEvidenceSessionType, DecisionEvidenceSettingSource } from '@/lib/types';

interface Props {
  detailKind: 'LIVE' | 'DYNAMIC' | 'PAPER';
  sessionId: number;
  /** DYNAMIC 상세의 tradingMode(REAL→DYNAMIC, PAPER→DYN_PAPER). */
  tradingMode?: string | null;
}

const muted = 'text-[#8b95a1] dark:text-[#8b95a1]';
const btnBase = 'rounded-xl border px-3 py-1.5 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60 cursor-pointer';
const btn = `${btnBase} border-[#e5e8eb] bg-white text-[#3182f6] hover:bg-[#f2f4f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#4b94ff] dark:hover:bg-[#20232d]`;
const btnSelected = `${btnBase} border-[#3182f6] bg-[#3182f6] text-white hover:bg-[#1b64da] dark:border-[#4b94ff] dark:bg-[#4b94ff] dark:text-[#0f172a] dark:hover:bg-[#6ca8ff]`;
const num = new Intl.NumberFormat('ko-KR');

const SOURCE_STYLE: Record<DecisionEvidenceSettingSource, string> = {
  SESSION_OVERRIDE: 'bg-[#dbeafe] text-[#1e3a8a] dark:bg-[#1e3a8a] dark:text-[#dbeafe]',
  GLOBAL_DB: 'bg-[#dcfce7] text-[#14532d] dark:bg-[#14532d] dark:text-[#dcfce7]',
  CODE_DEFAULT: 'bg-[#fef3c7] text-[#78350f] dark:bg-[#78350f] dark:text-[#fef3c7]',
  UNSET: 'bg-[#e2e8f0] text-[#1e293b] dark:bg-[#334155] dark:text-[#f1f5f9]',
};

function Card({ children, action }: { children: ReactNode; action?: ReactNode }) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} className="min-w-0 rounded-2xl border border-[#e5e8eb]/80 bg-white p-5 text-[#191f28] shadow-[0_2px_12px_rgba(15,23,42,0.03)] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8] sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={heading} className="text-base font-semibold">판단 근거 · 설정 출처 · 실행 비용</h2>
        {action}
      </div>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Note({ children }: { children: ReactNode }) {
  return <p role="status" className={`text-sm ${muted}`}>{children}</p>;
}

export function SourceBadge({ source }: { source: DecisionEvidenceSettingSource }) {
  return (
    <span data-source={source} className={`inline-block rounded px-1.5 py-0.5 text-xs font-semibold ${SOURCE_STYLE[source]}`}>
      {SETTING_SOURCE_LABEL[source]}
    </span>
  );
}

export function DecisionEvidenceCard({ detailKind, sessionId, tradingMode }: Props) {
  const [open, setOpen] = useState(false);
  const sessionType = resolveDecisionEvidenceSessionType(detailKind, tradingMode);

  if (sessionType && isDecisionEvidenceProtected(sessionType, sessionId)) {
    return (
      <Card>
        <span role="status" className="inline-block rounded-md bg-[#fef3c7] px-2 py-1 text-sm font-semibold text-[#78350f] dark:bg-[#78350f] dark:text-[#fef3c7]">
          {DECISION_EVIDENCE_PROTECTED_MESSAGE}
        </span>
      </Card>
    );
  }
  if (!sessionType || !Number.isSafeInteger(sessionId) || sessionId <= 0) {
    return <Card><Note>자금 모드를 확인한 뒤 판단 근거를 조회할 수 있습니다.</Note></Card>;
  }

  return (
    <Card action={
      <button type="button" className={btn} aria-expanded={open} onClick={() => setOpen(v => !v)}>
        {open ? '접기' : '펼쳐서 조회'}
      </button>
    }>
      {open ? <EvidenceBody sessionType={sessionType} sessionId={sessionId} />
        : <Note>펼치면 최근 판단 흐름·적용 설정 출처·실행 비용 요약을 조회합니다.</Note>}
    </Card>
  );
}

function EvidenceBody({ sessionType, sessionId }: { sessionType: DecisionEvidenceSessionType; sessionId: number }) {
  const [days, setDays] = useState<DecisionEvidenceDays>(30);
  // 요청 키에 종류·번호·기간을 모두 넣고 signal 로 이전 요청을 취소해 늦게 도착한 응답이 덮어쓰지 않게 한다.
  const query = useQuery({
    queryKey: ['decision-evidence', sessionType, sessionId, days],
    queryFn: ({ signal }) => getDecisionEvidence(sessionType, sessionId, days, signal),
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  return (
    <>
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="조회 기간">
        {DECISION_EVIDENCE_DAYS.map(d => (
          <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(d)}
            className={days === d ? btnSelected : btn}>
            {d}일
          </button>
        ))}
        <button type="button" className={btn} disabled={query.isFetching} onClick={() => void query.refetch()}>
          {query.isFetching ? '조회 중…' : '새로고침'}
        </button>
      </div>
      <div className="mt-4">
        {query.isError ? <ErrorState error={query.error} /> :
          !query.data ? <Note>판단 근거를 불러오는 중입니다.</Note> :
          <Evidence ev={query.data} />}
      </div>
    </>
  );
}

function ErrorState({ error }: { error: unknown }) {
  const status = isAxiosError(error) ? error.response?.status : undefined;
  if (status === 403) return <Note>{DECISION_EVIDENCE_PROTECTED_MESSAGE}</Note>;
  if (status === 404) return <Note>세션을 찾을 수 없거나 서버 업데이트 후 표시됩니다.</Note>;
  return <p role="alert" className="text-sm font-semibold text-[#b91c1c] dark:text-[#fca5a5]">판단 근거를 불러오지 못했습니다(0건이 아님). 새로고침으로 다시 시도하세요.</p>;
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className={`text-xs ${muted}`}>{label}</dt>
      <dd className="break-words text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Evidence({ ev }: { ev: DecisionEvidence }) {
  const d = ev.decisions;
  const regimes = splitDistribution(d.regimeDistribution, 'UNSPECIFIED');
  const hashes = splitDistribution(d.rulesetHashes, 'UNKNOWN');
  const drift = driftView(ev.executionDrift);
  return (
    <div className="space-y-5">
      <div>
        <h3 className="text-sm font-semibold">판단 흐름 (최근 {ev.session.windowDays}일)</h3>
        {d.totalEvaluations === 0 ? <Note>기간 내 기록된 판단이 없습니다.</Note> : (
          <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="총 평가" value={`${num.format(d.totalEvaluations)}건`} />
            <Stat label="BUY / SELL" value={`${num.format(d.signalCounts.BUY)} / ${num.format(d.signalCounts.SELL)}`} />
            <Stat label="HOLD / 기타" value={`${num.format(d.signalCounts.HOLD)} / ${num.format(d.signalCounts.OTHER)}`} />
            <Stat label="실행 / 차단" value={`${num.format(d.executedCount)} / ${num.format(d.blockedCount)}`} />
          </dl>
        )}
        {d.blockedReasons.length > 0 && (
          <div className="mt-3">
            <h4 className={`text-xs ${muted}`}>차단 사유 상위</h4>
            <ul className="mt-2 space-y-2 text-sm">
              {d.blockedReasons.map(r => (
                <li key={r.key} className="tabular-nums">
                  <ExpandableRow
                    summary={<span className="block truncate font-semibold">{formatBlockedReasonLabel(r.key)}</span>}
                    right={<span className={`text-xs tabular-nums ${muted}`}>{num.format(r.count)}건</span>}>
                    <dl className="space-y-1.5">
                      <div><dt className={muted}>원문 차단 코드</dt><dd className="break-all">{hasBlockedReasonLabel(r.key) && <span>{formatBlockedReasonLabel(r.key)} </span>}<code title={formatBlockedReasonLabel(r.key)}>{r.key}</code> · {num.format(r.count)}건</dd></div>
                      <div><dt className={muted}>기간 내 시장 국면</dt><dd>{regimes.known.length > 0 ? regimes.known.map(i => i.key).join(', ') : '국면 미기록(UNSPECIFIED)'}</dd></div>
                      <div><dt className={muted}>규칙 지문(rulesetHash)</dt><dd className="break-all font-mono">{hashes.known.length > 0 ? hashes.known.map(i => i.key).join(', ') : '지문 미기록(UNKNOWN)'}</dd></div>
                    </dl>
                  </ExpandableRow>
                </li>
              ))}
            </ul>
          </div>
        )}
        {d.totalEvaluations > 0 && (
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Dist title="시장 국면" items={regimes.known} unknownLabel="국면 미기록(UNSPECIFIED)" unknownCount={regimes.unknownCount} />
            <Dist title="규칙 지문" items={hashes.known} unknownLabel="지문 미기록(UNKNOWN)" unknownCount={hashes.unknownCount} mono />
          </div>
        )}
      </div>

      <div>
        <h3 className="text-sm font-semibold">실행 비용 · 드리프트</h3>
        {drift.kind === 'no-samples' ? <Note>{drift.label} — 체결 드리프트 표본이 없어 슬리피지를 판단하지 않습니다.</Note> : (
          <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="표본" value={`${num.format(drift.sampleCount)}건`} />
            <Stat label="평균 슬리피지" value={drift.avgSlippage} />
            <Stat label="최대 절대 슬리피지" value={drift.maxAbsSlippage} />
            <Stat label="평균 지연" value={drift.latency} />
          </dl>
        )}
      </div>

      <div>
        <h3 className="text-sm font-semibold">적용 설정 및 출처</h3>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead><tr className={`text-xs ${muted}`}><th className="py-1 pr-3 font-medium">키</th><th className="py-1 pr-3 font-medium">값</th><th className="py-1 font-medium">출처</th></tr></thead>
            <tbody>
              {ev.effectiveSettings.map(s => (
                <tr key={s.key} className="border-t border-[#f2f4f6] dark:border-[#222632]">
                  <td className="py-1 pr-3"><code className="break-all">{s.key}</code></td>
                  <td className="py-1 pr-3 tabular-nums">{formatSettingValue(s.value, s.source)}</td>
                  <td className="py-1"><SourceBadge source={s.source} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function Dist({ title, items, unknownLabel, unknownCount, mono }: {
  title: string; items: { key: string; count: number }[]; unknownLabel: string; unknownCount: number; mono?: boolean;
}) {
  return (
    <div>
      <h4 className={`text-xs ${muted}`}>{title}</h4>
      <ul className="mt-1 space-y-0.5 text-sm tabular-nums">
        {items.map(i => <li key={i.key}>{mono ? <code className="break-all">{i.key}</code> : i.key} · {num.format(i.count)}건</li>)}
        {unknownCount > 0 && <li className={muted}>{unknownLabel} · {num.format(unknownCount)}건</li>}
      </ul>
    </div>
  );
}
