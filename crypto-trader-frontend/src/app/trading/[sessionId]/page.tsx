'use client';

import { ExitReason } from '@/components/ExitReason';

/**
 * LIVE(고정 코인) 세션 상세 — FE03 1차.
 * 원천: GET /api/v1/trading/sessions/{id} · /positions · /orders(허용 필드 OrderView 페이지) · /chart, /logs/strategy(LIVE),
 *       /account/summary·/trading/trial-cost-cap(설정 탭).
 * 화면 이동·탭 변경·새로고침은 GET 만 보낸다. 정지/비상정지는 기존 API 그대로, 확인창을 거친다(정지에 포지션 청산 포함 — 기존 계약).
 */
import { use, useState } from 'react';
import Link from 'next/link';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { tradingApi, logApi, accountApi } from '@/lib/api';
import type { StrategyLogEntry, SessionChartResponse, PageResponse, AccountSummary, SessionOrderView, TrialCostCapView, SupervisionLeaseView } from '@/lib/types';
import { num, str, coinLabel, fmtPctValue } from '@/lib/sessionDetail/format';
import { strict, isArr, isObj, isPage, hasIdStatus, useDetailQuery, useNow, dataOf, isFresh } from '@/lib/sessionDetail/query';
import {
  sessionStatusView, fundModeView, positionGroup, positionStatusView, closedTradeKind, orderStateView, sumNums,
} from '@/lib/sessionDetail/model';
import { checkLivePage, ORDER_PAGE_SIZE, type OrderSort } from '@/lib/sessionDetail/orders';
import {
  Badge, Val, Time, Unknown, Panel, Metric, MetricRow, KV, Notice, QueryState, WithData, Tabs, TabPanel,
  DataTable, HeaderFacts, RefreshState, ControlButton, RawJson, type Col,
} from '@/components/session-detail/ui';
import { SessionPriceChart } from '@/components/session-detail/SessionPriceChart';
import { SessionConfigSummary } from '@/components/session-detail/SessionConfigSummary';
import { SessionEquityCurveCard } from '@/components/session-detail/SessionEquityCurveCard';
import { DecisionEvidenceCard } from '@/components/DecisionEvidenceCard';
import { SessionCapitalLedgerCard } from '@/components/session-detail/SessionCapitalLedgerCard';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import { DecisionTable, latestDecisionLine } from '@/components/session-detail/DecisionLog';
import { OrderTable, OrderPager } from '@/components/session-detail/SessionOrders';
import { TrialCostCapPanel } from '@/components/session-detail/TrialCostCapPanel';
import { SupervisionLeaseStatus } from '@/components/session-detail/SupervisionLeaseStatus';
import { isLeaseView } from '@/lib/sessionDetail/lease';

type Row = Record<string, unknown>;
type TabKey = 'summary' | 'positions' | 'decisions' | 'ledger' | 'settings';

const KEY = (id: number, ...rest: unknown[]) => ['session-detail', 'LIVE', id, ...rest] as const;

export default function LiveSessionDetailPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const sid = Number(sessionId);
  const validId = Number.isInteger(sid) && sid > 0;
  const [tab, setTab] = useState<TabKey>('summary');
  const [orderPage, setOrderPage] = useState(0);
  const [orderSort, setOrderSort] = useState<OrderSort>('createdAt,desc');
  const now = useNow();
  const qc = useQueryClient();

  const session = useDetailQuery<Row>({
    key: KEY(sid), now, intervalMs: 5000, enabled: validId,
    fetch: () => strict(tradingApi.getSession(sid), hasIdStatus),
  });
  const positions = useDetailQuery<Row[]>({
    key: KEY(sid, 'positions'), now, intervalMs: 5000, enabled: validId,
    fetch: () => strict(tradingApi.getSessionPositions(sid), isArr),
  });
  // 요약의 '최근 주문'은 항상 첫 페이지·최신순, 포지션·주문 탭은 선택한 페이지·정렬 — 조회 키가 달라 서로의 자료를 재사용하지 않는다.
  const recentOrders = useDetailQuery<PageResponse<SessionOrderView>>({
    key: KEY(sid, 'orders', 0, ORDER_PAGE_SIZE, 'createdAt,desc'), now, intervalMs: 10000, enabled: validId && tab === 'summary',
    fetch: () => strict<unknown>(tradingApi.getSessionOrders(sid, 0, ORDER_PAGE_SIZE, 'createdAt,desc'), isPage).then(d => checkLivePage(d, sid, 0)),
  });
  const orders = useDetailQuery<PageResponse<SessionOrderView>>({
    key: KEY(sid, 'orders', orderPage, ORDER_PAGE_SIZE, orderSort), now, intervalMs: 10000, enabled: validId && tab === 'positions',
    fetch: () => strict<unknown>(tradingApi.getSessionOrders(sid, orderPage, ORDER_PAGE_SIZE, orderSort), isPage).then(d => checkLivePage(d, sid, orderPage)),
  });
  const logs = useDetailQuery<PageResponse<StrategyLogEntry>>({
    key: KEY(sid, 'logs'), now, intervalMs: 10000, enabled: validId && (tab === 'summary' || tab === 'decisions'),
    fetch: () => strict(logApi.strategyLogs(0, 20, 'LIVE', sid), isPage),
  });
  const chart = useDetailQuery<SessionChartResponse>({
    key: KEY(sid, 'chart'), now, intervalMs: 60000, enabled: validId && tab === 'summary',
    fetch: () => strict(tradingApi.getSessionChart(sid), isObj),
  });
  const account = useDetailQuery<AccountSummary>({
    key: ['session-detail', 'account-summary'], now, intervalMs: 30000, enabled: validId && tab === 'settings',
    fetch: () => strict(accountApi.summary(), isObj),
  });
  const cap = useDetailQuery<TrialCostCapView>({
    key: ['session-detail', 'trial-cost-cap'], now, intervalMs: 30000, enabled: validId && tab === 'settings',
    fetch: () => strict(tradingApi.getTrialCostCap(), d => isObj(d) && typeof d.enabled === 'boolean'),
  });
  // 감시 임대 — 전역 GET(회원만 대상). 상단 상태 줄에 쓰므로 탭과 무관하게 10초마다 읽는다. 쓰기 0.
  const lease = useDetailQuery<SupervisionLeaseView>({
    key: ['session-detail', 'supervision-lease'], now, intervalMs: 10000, enabled: validId,
    fetch: () => strict(tradingApi.getSupervisionLease(), isLeaseView),
  });

  const after = () => { qc.invalidateQueries({ queryKey: ['session-detail'] }); qc.invalidateQueries({ queryKey: ['trading'] }); };
  const stopM = useMutation({ mutationFn: () => tradingApi.stopSession(sid), onSuccess: after });
  const emergencyM = useMutation({ mutationFn: () => tradingApi.emergencyStopSession(sid), onSuccess: after });

  if (!validId) return <Shell><Notice tone="danger">잘못된 세션 번호입니다: {sessionId}</Notice></Shell>;
  if (session.state !== 'ok') {
    return <Shell><QueryState d={session} what={`LIVE #${sid} 세션`} now={now} /></Shell>;
  }

  const s = session.data;
  const st = sessionStatusView(s.status);
  const mode = fundModeView(s.sessionType);
  const running = s.status === 'RUNNING';
  const stopped = s.status === 'STOPPED' || s.status === 'EMERGENCY_STOPPED';

  const posList = dataOf(positions);
  const current = posList?.filter(p => positionGroup(p.status) === 'current') ?? [];
  const closed = posList?.filter(p => positionGroup(p.status) === 'closed') ?? [];
  const unknownPos = posList?.filter(p => positionGroup(p.status) === 'unknown') ?? [];
  // 미결 주문 경고는 최신 첫 페이지 기준(요약) — 전체 건수가 아니다.
  const recentList = dataOf(recentOrders)?.content ?? [];
  const openOrders = recentList.filter(o => orderStateView(o.state).open);
  const logList = dataOf(logs)?.content ?? [];

  // 실현은 상태가 알려진 포지션(현재 보유의 부분 매도 + 청산)만 합한다 — 상태 불명은 어느 합계에도 넣지 않는다.
  const realized = posList ? sumNums([...current, ...closed].map(p => p.realizedPnl)) : null;
  const unrealized = sumNums(current.map(p => p.unrealizedPnl));
  // 현재 보유 0 확정(F2) — 세션·포지션 모두 신선한 정상 응답이고 상태 불명 0건일 때만. 오래된 빈 목록은 '마지막 확인 시 0건'.
  const zeroConfirmed = isFresh(positions) && isFresh(session) && current.length === 0 && unknownPos.length === 0;
  const zeroReason = positions.state !== 'ok' || current.length > 0 ? null
    : !isFresh(positions) ? '마지막 확인 시 0건 / 현재 미확인(포지션 갱신 실패)'
    : !isFresh(session) ? '마지막 확인 시 0건 / 현재 미확인(세션 갱신 실패)'
    : unknownPos.length > 0 ? `상태 불명 ${unknownPos.length}건 — 현재 보유 판단 불가` : null;
  const initial = num(s.initialCapital);
  const total = num(s.totalAssetKrw);
  const bookReturn = initial.ok && total.ok && initial.v > 0 ? ((total.v - initial.v) / initial.v) * 100 : null;

  // ── 주의 사항 — 원천이 있는 것만 ──
  const cautions: { tone: 'warn' | 'danger'; text: string }[] = [];
  if (!st.known) cautions.push({ tone: 'warn', text: `세션 상태 값이 알려진 목록에 없습니다(${String(s.status)}). 정상 상태로 간주하지 않습니다.` });
  if (str(s.circuitBreakerReason)) cautions.push({ tone: 'danger', text: `서킷브레이커 기록: ${s.circuitBreakerReason}` });
  if (stopped && positions.state === 'ok' && current.length > 0) cautions.push({ tone: 'warn', text: `정지 상태지만 OPEN/CLOSING 포지션 ${current.length}건이 남아 있습니다 — 정상 종료로 확인되지 않음.` });
  if (stopped && positions.state === 'error') cautions.push({ tone: 'warn', text: '정지 상태 — 포지션 조회 실패로 잔량·정산 여부를 확인할 수 없습니다.' });
  if (unknownPos.length > 0) cautions.push({ tone: 'warn', text: `상태를 알 수 없는 포지션 ${unknownPos.length}건 — 보유/청산 어느 쪽에도 합산하지 않았습니다.` });
  if (openOrders.length > 0) cautions.push({ tone: 'warn', text: `미결 주문 ${openOrders.length}건(최근 ${ORDER_PAGE_SIZE}건 기준 · 접수·제출·부분 체결·미확정·불명) — 체결/정산 대기 중.` });
  if (realized && realized.badCount > 0) cautions.push({ tone: 'warn', text: `실현 손익 값이 없는 포지션 ${realized.badCount}건 — 합계에서 제외(0 으로 보지 않음).` });

  const latest = logs.state === 'ok' ? latestDecisionLine(logList, running) : null;

  return (
    <Shell>
      {/* ── 상단 ── */}
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-semibold text-slate-900 dark:text-slate-50">LIVE #{String(s.id)}</h1>
            <Badge tone={mode.tone}>{mode.label}</Badge>
            <Badge tone={st.tone}>{st.label}</Badge>
          </div>
          <HeaderFacts items={[
            { k: '전략', v: str(s.strategyType) ?? <Unknown /> },
            { k: '코인', v: <>{coinLabel(s.coinPair) ?? <Unknown />} <span className="text-slate-500">(고정)</span></> },
            { k: '주기', v: str(s.timeframe) ?? <Unknown /> },
            { k: '시작', v: <Time raw={s.startedAt} empty="시작 전" meaning="세션 시작 시각" /> },
            { k: '갱신', v: <RefreshState d={session} now={now} /> },
          ]} />
        </div>
        {running && (
          <div role="group" aria-label="운영 제어" className="flex items-center gap-2 rounded-lg border border-dashed border-slate-300 p-2 dark:border-slate-700">
            <span className="px-1 text-xs text-slate-500">운영 제어</span>
            <ControlButton label="정지" pendingLabel="정지 요청 중…" pending={stopM.isPending} onConfirm={() => stopM.mutate()}
              confirmText={`LIVE #${sid} (${coinLabel(s.coinPair) ?? '?'}) 세션을 정지합니다.\n\n정지에는 미체결 매수 취소와 보유 포지션 시장가 청산이 포함됩니다(기존 계약).\n계속할까요?`} />
            <ControlButton danger label="비상정지" pendingLabel="처리 중…" pending={emergencyM.isPending} onConfirm={() => emergencyM.mutate()}
              confirmText={`LIVE #${sid} 비상 정지 — 모든 포지션을 시장가로 청산합니다.\n계속할까요?`} />
          </div>
        )}
      </header>
      <EntryPauseNotice />
      {(stopM.isError || emergencyM.isError) && <Notice tone="danger">정지 요청이 실패했습니다. 세션 상태를 다시 확인하세요.</Notice>}

      <SessionConfigSummary session={s} kind="LIVE" />
      <SessionEquityCurveCard detailKind="LIVE" sessionId={sid} fundMode={mode.mode} />
      <DecisionEvidenceCard detailKind="LIVE" sessionId={sid} tradingMode={mode.mode} />

      {/* ── 핵심 요약 ── */}
      <SupervisionLeaseStatus d={lease} now={now} who={{ kind: 'LIVE', id: sid, mode: mode.mode, status: s.status }} />

      <MetricRow>
        <Metric label="세션 장부 자산" value={<Val raw={s.totalAssetKrw} />}
          sub={<>초기 <Val raw={s.initialCapital} /> · 장부 기준 {bookReturn === null ? <Unknown /> : <span className="whitespace-nowrap tabular-nums">{fmtPctValue(bookReturn)}</span>}</>}
          note="앱 내부 장부값. 거래소 잔고 스냅숏 아님. (원천: totalAssetKrw)" />
        <Metric label="세션 가용 KRW" value={<Val raw={s.availableKrw} />} note="이 세션 장부의 주문 가능 잔액. 계좌 전체 아님. (원천: availableKrw)" />
        <Metric label="저장 실현손익(합)"
          value={realized === null ? <Unknown label={positions.state === 'error' ? '조회 실패' : '불러오는 중'} />
            : realized.okCount === 0 && realized.badCount > 0 ? <Unknown /> : <Val raw={realized.sum} pnl />}
          sub={realized && <>{realized.okCount + realized.badCount === 0 ? (isFresh(positions) ? '포지션 0건' : '마지막 확인 시 포지션 0건') : `포지션 ${realized.okCount}건 합`}{!isFresh(positions) && realized.okCount + realized.badCount > 0 && ' · 마지막 확인 기준'}{realized.badCount > 0 && ` · 미확인 ${realized.badCount}건 제외`}{unknownPos.length > 0 && ` · 상태 불명 ${unknownPos.length}건 제외`}</>}
          note="포지션 저장 실현값의 단순 합. 수수료 반영 범위는 평균가 산정 경로마다 달라 순손익으로 단정하지 않으며, 화면에서 수수료를 다시 빼거나 더하지 않음. (원천: positions[].realizedPnl)" />
        <Metric label="현재 보유(OPEN/CLOSING)"
          value={positions.state !== 'ok' ? <Unknown label={positions.state === 'error' ? '조회 실패' : '불러오는 중'} />
            : current.length > 0 ? `${current.length}건` : zeroConfirmed ? '보유 없음' : <Unknown label="현재 미확인" />}
          sub={positions.state === 'ok' && (current.length > 0
            ? <>저장 미실현 {unrealized.okCount === 0 ? <Unknown /> : <Val raw={unrealized.sum} pnl />}{unrealized.badCount > 0 && ` · 미확인 ${unrealized.badCount}건 제외`}{!isFresh(positions) && ' · 마지막 확인 기준'}</>
            : zeroReason)}
          note="CLOSED 포지션 수량은 합산하지 않음. 미실현은 저장값(평가 시각 원천 없음). 보유 0은 신선한 정상 응답이고 상태 불명이 없을 때만 확정." />
      </MetricRow>
      <QueryState d={positions} what="포지션" now={now} />

      <Tabs label="세션 상세 구분" active={tab} onChange={setTab} tabs={[
        { key: 'summary', label: '요약' },
        { key: 'positions', label: '포지션·주문', count: positions.state === 'ok' ? current.length : undefined },
        { key: 'decisions', label: '판단 기록' },
        ...(mode.mode === 'REAL' ? [{ key: 'ledger' as const, label: '자금 원장' }] : []),
        { key: 'settings', label: '설정·위험' },
      ]} />

      <TabPanel k="summary" active={tab}>
        {cautions.length > 0 && (
          <div className="space-y-2">{cautions.map((c, i) => <Notice key={i} tone={c.tone}>{c.text}</Notice>)}</div>
        )}
        <Panel title="최근 판단" aside="신호 ≠ 주문 승인 ≠ 체결">
          <QueryState d={logs} what="판단 기록" now={now} />
          {latest && <p className={latest.tone === 'warn' ? 'text-sm text-amber-800 dark:text-amber-300' : 'text-sm text-slate-700 dark:text-slate-200'}>{latest.text}</p>}
        </Panel>
        <Panel title="가격 차트" aside="GET /chart · 60초 갱신">
          <WithData d={chart} what="차트" now={now}>{c => <SessionPriceChart chart={c} />}</WithData>
        </Panel>
        <Panel title="최근 주문" aside={recentOrders.state === 'ok' ? `최근 5건 / 전체 주문 행 ${num(recentOrders.data.totalElements).ok ? String(recentOrders.data.totalElements) : '미확인'}건 · 행 ≠ 체결` : undefined}>
          <WithData d={recentOrders} what="주문" now={now}>{o => <OrderTable rows={o.content.slice(0, 5)} compact />}</WithData>
        </Panel>
      </TabPanel>

      <TabPanel k="positions" active={tab}>
        <Panel title="현재 보유" aside="OPEN · CLOSING">
          <WithData d={positions} what="포지션" now={now}>{() => <PositionTable rows={current} kind="current" empty={zeroConfirmed ? undefined : `OPEN/CLOSING 행 없음 — ${zeroReason ?? '현재 미확인'}.`} />}</WithData>
        </Panel>
        {unknownPos.length > 0 && (
          <Panel title="상태 불명 포지션" aside="합산 제외"><PositionTable rows={unknownPos} kind="current" /></Panel>
        )}
        <Panel title="주문" aside={orders.state === 'ok' ? `이 쪽 ${orders.data.content.length}건 / 전체 주문 행 ${num(orders.data.totalElements).ok ? String(orders.data.totalElements) : '미확인'}건 · 행 ≠ 체결` : 'LIVE 범위 · 허용 필드'}>
          <OrderPager label="LIVE 주문" page={orderPage} sort={orderSort} totalPages={dataOf(orders)?.totalPages}
            onPage={setOrderPage} onSort={v => { setOrderSort(v); setOrderPage(0); }} />
          <WithData d={orders} what="주문" now={now}>{o => <OrderTable rows={o.content} empty={orderPage > 0 ? '정상 응답 — 이 쪽 주문 0건.' : undefined} />}</WithData>
        </Panel>
        <Panel title="청산 이력" aside="CLOSED · 수량은 기록 수량(0 이어도 무거래로 단정하지 않음)">
          <WithData d={positions} what="포지션" now={now}>{() => <ClosedTable rows={closed} />}</WithData>
        </Panel>
      </TabPanel>

      <TabPanel k="decisions" active={tab}>
        <Panel title="판단 기록" aside="최근 20건 · LIVE 구분 · 10초 갱신">
          <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
            신호는 전략 판단, &lsquo;주문 진행&rsquo;은 주문을 냈는지(was_executed), 차단은 한도·위험 거절 사유(blocked_reason)입니다. 체결은 주문 탭에서 확인합니다.
          </p>
          <WithData d={logs} what="판단 기록" now={now}>{l => <DecisionTable logs={l.content} showCoin={false} />}</WithData>
        </Panel>
      </TabPanel>

      <TabPanel k="settings" active={tab}>
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="자본·위험 설정">
            <KV rows={[
              { k: '초기 자본', v: <Val raw={s.initialCapital} /> },
              { k: '1회 최대 투자', v: s.maxInvestment == null ? '설정 없음' : <Val raw={s.maxInvestment} /> },
              { k: '서킷브레이커', v: str(s.circuitBreakerReason) ?? '기록 없음', hint: s.circuitBreakerTriggeredAt ? <>발동 <Time raw={s.circuitBreakerTriggeredAt} /></> : undefined },
              { k: '서킷브레이커 누적', v: s.circuitBreakerTripCount == null ? '—' : `${String(s.circuitBreakerTripCount)}회` },
            ]} />
          </Panel>
          <Panel title="세션 기록">
            <KV rows={[
              { k: '생성', v: <Time raw={s.createdAt} meaning="세션 생성" /> },
              { k: '시작', v: <Time raw={s.startedAt} empty="시작 전" /> },
              { k: '정지', v: <Time raw={s.stoppedAt} empty="정지 기록 없음" />, hint: stopped ? '정지 시각은 세션 상태 기록일 뿐 — 잔량·정산 완료는 포지션·주문 탭으로 확인' : undefined },
              { k: '세션 행 갱신', v: <Time raw={s.updatedAt} meaning="DB 행 updated_at" /> },
            ]} />
            <div className="mt-3"><RawJson value={s.strategyParams ?? null} summary="전략 파라미터 원문 보기" /></div>
          </Panel>
        </div>
        <Panel title="거래소 계좌 전체(참고)" aside="세션 값 아님 · 다른 세션 금액 포함">
          <WithData d={account} what="계좌 요약" now={now}>{a => (
            a.apiKeyConfigured ? (
              <KV rows={[
                { k: '계좌 가용 KRW', v: <Val raw={a.availableKrw} /> },
                { k: '주문 묶인 KRW', v: <Val raw={a.lockedKrw} /> },
                { k: '조회 시각', v: <Time raw={a.fetchedAt} meaning="서버가 거래소 잔고를 조회한 시각" /> },
              ]} />
            ) : <p className="text-sm text-slate-500">API 키 미설정 — 계좌 값 없음.</p>
          )}</WithData>
        </Panel>
        <TrialCostCapPanel d={cap} now={now} who={{ kind: 'LIVE', id: sid, mode: mode.mode }} />
      </TabPanel>

      {mode.mode === 'REAL' && (
        <TabPanel k="ledger" active={tab}>
          {tab === 'ledger' && <SessionCapitalLedgerCard detailKind="LIVE" sessionId={sid} fundMode={mode.mode} />}
        </TabPanel>
      )}
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <Link href="/trading" className="inline-block rounded text-sm text-slate-500 outline-none hover:text-slate-900 focus-visible:ring-2 focus-visible:ring-sky-500 dark:hover:text-slate-100">← 실전 매매 목록</Link>
      {children}
    </div>
  );
}

// ── 표 ────────────────────────────────────────────────────────────────────────

function PositionTable({ rows, kind, empty = '정상 응답 — 현재 보유 0건.' }: { rows: Row[]; kind: 'current'; empty?: string }) {
  const cols: Col<Row>[] = [
    { key: 'c', head: '코인', cell: p => <b>{coinLabel(p.coinPair) ?? '—'}</b> },
    { key: 's', head: '상태', cell: p => { const v = positionStatusView(p.status, p); return <Badge tone={v.tone}>{v.label}</Badge>; } },
    { key: 'q', head: '수량', align: 'right', cell: p => <Val raw={p.size} kind="qty" /> },
    { key: 'a', head: '평균 단가', align: 'right', cell: p => <Val raw={p.avgPrice} /> },
    { key: 'i', head: '투입 KRW', align: 'right', cell: p => <Val raw={p.investedKrw} /> },
    { key: 'u', head: '미실현(저장)', align: 'right', cell: p => <Val raw={p.unrealizedPnl} pnl /> },
    { key: 'r', head: '부분 실현', align: 'right', mobileHide: true, cell: p => <Val raw={p.realizedPnl} pnl /> },
    { key: 'o', head: '진입', cell: p => <Time raw={p.openedAt} meaning="포지션 opened_at" /> },
    { key: 'x', head: '청산 시작', mobileHide: true, cell: p => (p.closingAt ? <Time raw={p.closingAt} meaning="CLOSING 진입 시각" /> : '—') },
  ];
  return <DataTable rows={rows} cols={cols} rowKey={p => String(p.id)} caption={kind === 'current' ? '현재 보유 포지션' : '포지션'} empty={empty} />;
}

function ClosedTable({ rows }: { rows: Row[] }) {
  // 화면 계산 — 저장 실현값이 있는 CLOSED 중 이익 건수. 수량 0 만으로 빼지 않고, 무거래 확정(closedTradeKind=no-trade)만 뺀다.
  const counted = rows.filter(p => closedTradeKind(p) !== 'no-trade' && num(p.realizedPnl).ok);
  const wins = counted.filter(p => { const n = num(p.realizedPnl); return n.ok && n.v > 0; }).length;
  const valid = counted.length;
  const cols: Col<Row>[] = [
    { key: 'c', head: '코인', cell: p => <b>{coinLabel(p.coinPair) ?? '—'}</b> },
    { key: 's', head: '결과', cell: p => { const v = positionStatusView(p.status, p); return <Badge tone={v.tone}>{v.label}</Badge>; } },
    { key: 'q', head: '기록 수량', align: 'right', cell: p => <Val raw={p.size} kind="qty" /> },
    { key: 'a', head: '평균 단가', align: 'right', mobileHide: true, cell: p => <Val raw={p.avgPrice} /> },
    { key: 'r', head: '저장 실현', align: 'right', cell: p => <Val raw={p.realizedPnl} pnl /> },
    {
      key: 'p', head: '투입 대비', align: 'right', cell: p => {
        const r = num(p.realizedPnl), i = num(p.investedKrw);
        return r.ok && i.ok && i.v > 0 ? <span className="tabular-nums">{fmtPctValue((r.v / i.v) * 100)}</span> : <Unknown />;
      },
    },
    { key: 'e', head: '청산 사유', mobileHide: true, cell: p => <ExitReason reason={str(p.exitReason)} /> },
    { key: 'o', head: '진입', mobileHide: true, cell: p => <Time raw={p.openedAt} /> },
    { key: 'x', head: '청산', cell: p => <Time raw={p.closedAt} meaning="포지션 closed_at" /> },
  ];
  return (
    <>
      {rows.length > 0 && <p className="mb-1 text-xs text-slate-500">저장 실현값이 있는 청산 {valid}건 중 이익 {wins}건 (실현값 누락·무거래 확정 제외 · 화면 계산)</p>}
      <DataTable rows={rows} cols={cols} rowKey={p => String(p.id)} caption="청산 이력" empty="정상 응답 — 청산 이력 0건." />
    </>
  );
}
