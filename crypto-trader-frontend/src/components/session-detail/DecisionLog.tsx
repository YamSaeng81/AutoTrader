'use client';

/**
 * 판단 기록 — `GET /logs/strategy?sessionType&sessionId` 의 최근 건. 신호(전략 판단) · 주문 진행 여부 · 차단 사유를 분리한다.
 * 체결 여부는 이 로그에 없다(주문 탭). 사후 수익(return4h/24h)은 판단 당시 근거가 아니므로 표시하지 않는다.
 */
import type { StrategyLogEntry } from '@/lib/types';
import { coinLabel, fmtKstShort, str } from '@/lib/sessionDetail/format';
import { decisionView, signalTone } from '@/lib/sessionDetail/model';
import { Badge, DataTable, Time, Val, type Col } from './ui';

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
    { key: 'r', head: '판단 이유', className: 'max-w-md', cell: l => <span className="text-slate-600 dark:text-slate-300">{l.reason ?? '사유 기록 없음'}</span> },
    { key: 'm', head: '시장 상태', mobileHide: true, cell: l => l.marketRegime ?? '—' },
    { key: 'n', head: '전략', mobileHide: true, cell: l => l.strategyName ?? '—' },
  ];
  return <DataTable rows={logs} cols={cols} rowKey={l => String(l.id)} caption="판단 기록" empty="정상 응답 — 판단 기록 0건." />;
}
