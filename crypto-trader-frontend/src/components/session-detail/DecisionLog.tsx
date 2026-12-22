'use client';

/**
 * 판단 기록 — `GET /logs/strategy?sessionType&sessionId` 의 최근 건. 신호(전략 판단) · 주문 진행 여부 · 차단 사유를 분리한다.
 * 체결 여부는 이 로그에 없다(주문 탭). 사후 수익(return4h/24h)은 판단 당시 근거가 아니므로 표시하지 않는다.
 */
import type { StrategyLogEntry } from '@/lib/types';
import { coinLabel, fmtKstShort, str } from '@/lib/sessionDetail/format';
import { decisionView, signalTone } from '@/lib/sessionDetail/model';
import { getDecisionTags } from '@/lib/sessionDetail/decisionTag';
import { formatBlockedReasonLabel } from '@/lib/decisionEvidence';
import { Badge, DataTable, Time, Val, type Col } from './ui';

const tagColors = {
  danger: 'bg-[#ffe4e6] text-[#881337] dark:bg-[#4c0519] dark:text-[#ffe4e6]',
  warn: 'bg-[#fef3c7] text-[#78350f] dark:bg-[#451a03] dark:text-[#fef3c7]',
  info: 'bg-[#e0f2fe] text-[#0c4a6e] dark:bg-[#082f49] dark:text-[#e0f2fe]',
};

export interface DecisionLogSummary {
  total: number;
  buy: number;
  sell: number;
  hold: number;
  executed: number;
  blocked: number;
  latestBlockedLabel: string | null;
}

/** 최근 판단 로그 배열을 신호·실행·차단 건수와 최근 차단 사유 한국어 라벨로 요약한다. */
export function summarizeDecisionLogs(logs: readonly StrategyLogEntry[]): DecisionLogSummary {
  let buy = 0;
  let sell = 0;
  let hold = 0;
  let executed = 0;
  let blocked = 0;
  let latestBlockedLabel: string | null = null;

  for (const l of logs) {
    if (l.signal === 'BUY') buy += 1;
    else if (l.signal === 'SELL') sell += 1;
    else if (l.signal === 'HOLD') hold += 1;
    if (l.wasExecuted) executed += 1;
    const rawBlocked = typeof l.blockedReason === 'string' ? l.blockedReason.trim() : '';
    if (rawBlocked.length > 0) {
      blocked += 1;
      if (latestBlockedLabel === null) {
        latestBlockedLabel = formatBlockedReasonLabel(rawBlocked);
      }
    }
  }

  return { total: logs.length, buy, sell, hold, executed, blocked, latestBlockedLabel };
}

function DecisionSummaryBar({ logs }: { logs: StrategyLogEntry[] }) {
  if (logs.length === 0) return null;
  const s = summarizeDecisionLogs(logs);
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-xs dark:border-[#282c38] dark:bg-[#14161c]">
      <div className="flex flex-wrap items-center gap-2 tabular-nums">
        <span className="font-bold text-[#191f28] dark:text-white">최근 {s.total}건 요약</span>
        <Badge tone="info">BUY {s.buy}</Badge>
        <Badge tone="neutral">SELL {s.sell}</Badge>
        <Badge tone="neutral">HOLD {s.hold}</Badge>
        <Badge tone="ok">주문 진행 {s.executed}</Badge>
        <Badge tone={s.blocked > 0 ? 'warn' : 'neutral'}>차단 {s.blocked}</Badge>
      </div>
      {s.latestBlockedLabel && (
        <span className="text-[11px] font-semibold text-amber-800 dark:text-amber-300">
          최근 차단: {s.latestBlockedLabel}
        </span>
      )}
    </div>
  );
}

function DecisionReason({ log }: { log: StrategyLogEntry }) {
  const tags = getDecisionTags(log);

  return (
    <>
      {tags.length > 0 && (
        <div className="mb-1 flex flex-wrap gap-1">
          {tags.map(({ code, label, tone }) => (
            <span key={code} className={`rounded px-1.5 py-px text-xs font-semibold ${tagColors[tone]}`}>
              {label}
            </span>
          ))}
        </div>
      )}
      <span className="text-[#4e5968] dark:text-[#b0b8c5]">{log.reason ?? '사유 기록 없음'}</span>
    </>
  );
}

export function latestDecisionLine(logs: StrategyLogEntry[], running: boolean): { text: string; tone: 'neutral' | 'warn' | 'ok' } {
  if (logs.length === 0) {
    return running
      ? { text: '판단 기록 0건 — 입력(캔들) 준비 전이거나 첫 평가 주기 전일 수 있음. 신호 없음과 구분 불가.', tone: 'warn' }
      : { text: '판단 기록 0건', tone: 'neutral' };
  }
  const l = logs[0];
  const at = fmtKstShort(l.createdAt) ?? '시각 미확인';
  const sig = str(l.signal) ?? '신호 불명';
  return { text: `${at} KST · ${sig} · ${decisionView(l).label}${l.reason ? ` · ${l.reason}` : ''}`, tone: l.signal === 'HOLD' ? 'neutral' : 'ok' };
}

export function DecisionTable({ logs, showCoin }: { logs: StrategyLogEntry[]; showCoin: boolean }) {
  const cols: Col<StrategyLogEntry>[] = [
    { key: 't', head: '기록 시각', cell: l => <Time raw={l.createdAt} meaning="판단 로그 기록 시각" /> },
    ...(showCoin ? [{ key: 'c', head: '코인', cell: (l: StrategyLogEntry) => coinLabel(l.coinPair) ?? '—' }] : []),
    { key: 's', head: '신호', cell: l => <Badge tone={signalTone(l.signal)}>{str(l.signal) ?? '불명'}</Badge> },
    { key: 'x', head: '주문 진행', cell: l => { const d = decisionView(l); return <span className={d.tone === 'warn' ? 'text-amber-800 dark:text-amber-300' : ''}>{d.label}</span>; } },
    { key: 'p', head: '신호가', align: 'right', mobileHide: true, cell: l => (l.signalPrice == null ? '—' : <Val raw={l.signalPrice} />) },
    { key: 'r', head: '판단 이유', className: 'max-w-md', cell: l => <DecisionReason log={l} /> },
    { key: 'm', head: '시장 상태', mobileHide: true, cell: l => l.marketRegime ?? '—' },
    { key: 'n', head: '전략', mobileHide: true, cell: l => l.strategyName ?? '—' },
  ];
  return (
    <>
      <DecisionSummaryBar logs={logs} />
      <DataTable rows={logs} cols={cols} rowKey={l => String(l.id)} caption="판단 기록" empty="정상 응답 — 판단 기록 0건." />
    </>
  );
}
