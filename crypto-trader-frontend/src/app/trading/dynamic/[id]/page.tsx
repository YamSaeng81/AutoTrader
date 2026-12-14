'use client';

import { ExitReason, isTrailingExit, trailingExitLabel } from '@/components/ExitReason';

/**
 * DYNAMIC(다수 코인) 세션 상세 — FE03 1차.
 * 원천: GET /api/v1/dynamic-sessions/{id}(세션 + currentPosition + 손익 분해) · /{id}/positions(보유 이력) · /{id}/orders(주문 페이지),
 *       /logs/strategy(DYNAMIC|DYN_PAPER), /trading/trial-cost-cap(설정 탭).
 *
 * 🔴 이전 화면의 n()/fmt()/fmtPct() 는 null 을 0 으로 바꿨다. 여기서는 누락을 '미확인', 조회 실패를 '조회 실패' 로 남긴다.
 * 🔴 실시간 시세 구독은 감시목록 전체가 아니라 RUNNING 세션의 OPEN 보유 코인 기준이다(DynamicTradingService.refreshWsSubscription).
 *    보유 0 → 구독 0 은 정상 유휴이며, 보유 조회 실패를 유휴로 바꾸지 않는다.
 */
import { use, useState } from 'react';
import Link from 'next/link';
import { useQueryClient } from '@tanstack/react-query';
import { dynamicSessionApi, logApi, tradingApi } from '@/lib/api';
import type { StrategyLogEntry, PageResponse, DynamicOrderPage, TrialCostCapView, SupervisionLeaseView } from '@/lib/types';
import { useStartDynamicSession, useStopDynamicSession, useEmergencyStopDynamicSession } from '@/hooks';
import { num, numOrNull, str, coinLabel, fmtPctValue, fmtMinutes, toDate } from '@/lib/sessionDetail/format';
import { strict, isArr, isObj, isPage, hasIdStatus, useDetailQuery, useNow, dataOf, isFresh } from '@/lib/sessionDetail/query';
import { checkDynamicPage, dynamicOrderKind, ORDER_PAGE_SIZE, type OrderSort } from '@/lib/sessionDetail/orders';
import { sessionStatusView, fundModeView, positionGroup, positionStatusView, closedTradeKind, ratioToPct, scanStateView, parseWatchlist, closedPointerReference } from '@/lib/sessionDetail/model';
import {
  Badge, Val, Time, Unknown, Panel, Metric, MetricRow, KV, Notice, QueryState, WithData, Tabs, TabPanel,
  DataTable, HeaderFacts, RefreshState, ControlButton, type Col,
} from '@/components/session-detail/ui';
import { DecisionTable, latestDecisionLine } from '@/components/session-detail/DecisionLog';
import { OrderTable, OrderPager } from '@/components/session-detail/SessionOrders';
import { TrialCostCapPanel } from '@/components/session-detail/TrialCostCapPanel';
import { SupervisionLeaseStatus } from '@/components/session-detail/SupervisionLeaseStatus';
import { isLeaseView } from '@/lib/sessionDetail/lease';

type Row = Record<string, unknown>;
type TabKey = 'summary' | 'positions' | 'decisions' | 'settings';
const KEY = (id: number, ...rest: unknown[]) => ['session-detail', 'DYNAMIC', id, ...rest] as const;

const EXIT_REASON: Record<string, string> = {
  STOP_LOSS: '손절', TAKE_PROFIT: '익절', TIME_STOP: '시간초과',
  STRATEGY_SIGNAL: '전략신호', BLACK_SWAN: '급락가드', FORCED_STOP: '강제정지', ENTRY_REJECTED: '예약 거절', UNKNOWN: '미분류',
};
const exitLabel = (r: unknown) => {
  if (typeof r !== 'string') return null;
  return isTrailingExit(r) ? trailingExitLabel : EXIT_REASON[r] ?? r;
};

export default function DynamicSessionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const sid = Number(id);
  const validId = Number.isInteger(sid) && sid > 0;
  const [tab, setTab] = useState<TabKey>('summary');
  const [orderPage, setOrderPage] = useState(0);
  const [orderSort, setOrderSort] = useState<OrderSort>('createdAt,desc');
  const now = useNow();
  const qc = useQueryClient();

  const session = useDetailQuery<Row>({
    key: KEY(sid), now, intervalMs: 5000, enabled: validId,
    fetch: () => strict(dynamicSessionApi.get(sid), hasIdStatus),
  });
  const history = useDetailQuery<Row[]>({
    key: KEY(sid, 'positions'), now, intervalMs: 10000, enabled: validId,
    fetch: () => strict(dynamicSessionApi.positions(sid), isArr),
  });
  const s = dataOf(session);
  const mode = fundModeView(s?.tradingMode);
  // 로그 구분은 자금 모드로 정해진다 — 모드를 모르면 sessionId 만으로 조회하지 않는다(LIVE 와 id 가 겹친다).
  const logKind = mode.mode === 'PAPER' ? 'DYN_PAPER' : mode.mode === 'REAL' ? 'DYNAMIC' : null;
  const logs = useDetailQuery<PageResponse<StrategyLogEntry>>({
    key: KEY(sid, 'logs', logKind), now, intervalMs: 10000,
    enabled: validId && !!logKind && (tab === 'summary' || tab === 'decisions'),
    fetch: () => strict(logApi.strategyLogs(0, 20, logKind ?? 'NONE', sid), isPage),
  });
  // 주문 범위도 자금 모드로 정해진다 — 모드를 모르면 조회하지 않는다. 응답의 sessionKind/sessionId/tradingMode/page/sort 를 검사한다.
  const orderKind = dynamicOrderKind(mode.mode);
  const orders = useDetailQuery<DynamicOrderPage>({
    key: KEY(sid, 'orders', orderKind, orderPage, ORDER_PAGE_SIZE, orderSort), now, intervalMs: 10000,
    enabled: validId && !!orderKind && tab === 'positions',
    fetch: () => strict<unknown>(dynamicSessionApi.orders(sid, orderPage, ORDER_PAGE_SIZE, orderSort), isObj)
      .then(d => checkDynamicPage(d, { sid, kind: orderKind ?? '', mode: mode.mode ?? '', page: orderPage, sort: orderSort })),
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

  const startM = useStartDynamicSession();
  const stopM = useStopDynamicSession();
  const emergencyM = useEmergencyStopDynamicSession();
  const after = { onSuccess: () => qc.invalidateQueries({ queryKey: ['session-detail'] }) };

  if (!validId) return <Shell><Notice tone="danger">잘못된 세션 번호입니다: {id}</Notice></Shell>;
  if (session.state !== 'ok' || !s) return <Shell><QueryState d={session} what={`DYNAMIC #${sid} 세션`} now={now} /></Shell>;

  const st = sessionStatusView(s.status);
  const running = s.status === 'RUNNING';
  const stopped = s.status === 'STOPPED' || s.status === 'EMERGENCY_STOPPED';
  const scan = scanStateView(s.scanState, running);
  const watch = parseWatchlist(s.watchlistJson);
  const cur = (s.currentPosition && typeof s.currentPosition === 'object') ? s.currentPosition as Row : null;

  const hist = dataOf(history);
  const current = hist?.filter(p => positionGroup(p.status) === 'current') ?? [];
  const closed = hist?.filter(p => positionGroup(p.status) === 'closed') ?? [];
  const unknownPos = hist?.filter(p => positionGroup(p.status) === 'unknown') ?? [];
  const logList = dataOf(logs)?.content ?? [];
  const latest = logs.state === 'ok' ? latestDecisionLine(logList, running) : null;

  // ── 현재 보유 0 확정 조건(F2) — 아래가 모두 참일 때만 '보유 없음' 이다. 하나라도 어긋나면 '현재 미확인'.
  //   ① 세션·보유 이력 모두 신선한 정상 응답(마지막 성공 뒤 갱신 실패/지연 아님) ② 상태 불명 포지션 0건
  //   ③ 세션 포인터(currentPosition/currentPositionId)·단계와 모순 없음(운영 중이면 SCANNING)
  // 종료 세션의 포인터가 실제 CLOSED 행을 가리키고 열린·불명 행이 없으면 '과거 참조' — 현재 보유 포인터로 보지 않는다.
  const pastRef = closedPointerReference({ status: s.status, sessionFresh: isFresh(session), historyFresh: isFresh(history),
    pointerId: s.currentPositionId, cur, history: hist });
  const pointerHeld = (!!cur || s.currentPositionId != null) && !pastRef;
  const pointerMismatch = history.state === 'ok' && current.length === 0 && pointerHeld;
  const zeroConfirmed = isFresh(history) && isFresh(session) && current.length === 0 && unknownPos.length === 0
    && !pointerHeld && (!running || s.scanState === 'SCANNING');
  const zeroReason = history.state !== 'ok' ? null
    : current.length > 0 ? null
    : !isFresh(history) ? '마지막 확인 시 0건 / 현재 미확인(보유 이력 갱신 실패)'
    : !isFresh(session) ? '마지막 확인 시 0건 / 현재 미확인(세션 갱신 실패)'
    : unknownPos.length > 0 ? `상태 불명 ${unknownPos.length}건 — 현재 보유 판단 불가`
    : pointerHeld ? '세션 응답에 현재 포지션이 있으나 이력에 없음 — 현재 미확인'
    : !zeroConfirmed ? '세션 단계와 맞지 않음 — 현재 미확인' : null;
  const openNow = current.filter(p => p.status === 'OPEN');

  const initial = num(s.initialCapital), total = num(s.totalAssetKrw);
  const bookReturn = initial.ok && total.ok && initial.v > 0 ? ((total.v - initial.v) / initial.v) * 100 : null;

  const cautions: { tone: 'warn' | 'danger'; text: string }[] = [];
  if (!st.known) cautions.push({ tone: 'warn', text: `세션 상태 값이 알려진 목록에 없습니다(${String(s.status)}).` });
  if (running && s.scanState === 'SCANNING' && history.state === 'ok' && current.length > 0)
    cautions.push({ tone: 'warn', text: `세션 단계는 '스캔'이지만 OPEN/CLOSING 포지션 ${current.length}건이 있습니다 — 세션 필드와 실제 보유 불일치.` });
  if (running && s.scanState === 'POSITION_MONITORING' && !cur && history.state === 'ok' && current.length === 0)
    cautions.push({ tone: 'warn', text: "세션 단계는 '보유 감시'지만 현재 포지션이 응답에 없습니다." });
  if (pointerMismatch)
    cautions.push({ tone: 'warn', text: `세션 응답에는 현재 포지션${s.currentPositionId != null ? ` #${String(s.currentPositionId)}` : ''}이 있으나 보유 이력에 OPEN/CLOSING 이 없습니다 — 현재 보유 0으로 확정하지 않습니다.` });
  if (stopped && history.state === 'ok' && current.length > 0)
    cautions.push({ tone: 'warn', text: `정지 상태지만 OPEN/CLOSING 포지션 ${current.length}건이 남아 있습니다 — 정상 종료로 확인되지 않음.` });
  if (stopped && history.state === 'error') cautions.push({ tone: 'warn', text: '정지 상태 — 보유 이력 조회 실패로 잔량·정산 여부를 확인할 수 없습니다.' });
  if (unknownPos.length > 0) cautions.push({ tone: 'warn', text: `상태를 알 수 없는 포지션 ${unknownPos.length}건 — 합산하지 않았습니다.` });
  const pastNote = pastRef ? `세션 응답의 포지션 #${pastRef.id} 는 CLOSED 상태인 마지막 포지션 참조입니다 — 현재 보유가 아닙니다. 그 행의 기록 수량은 현재 보유로 합산하지 않습니다.` : null;
  if (watch.state === 'invalid') cautions.push({ tone: 'warn', text: '감시목록 원문을 해석할 수 없습니다(watchlistJson 형식 오류).' });

  const confirmBase = `DYNAMIC #${sid} (${mode.label})`;

  return (
    <Shell>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-semibold text-slate-900 dark:text-slate-50">DYNAMIC #{String(s.id)}</h1>
            <Badge tone={mode.tone}>{mode.label}</Badge>
            <Badge tone={st.tone}>{st.label}</Badge>
            {running && <Badge tone={scan.tone}>{scan.label}</Badge>}
          </div>
          <HeaderFacts items={[
            { k: '전략', v: str(s.strategyType) ?? <Unknown /> },
            { k: '코인', v: <>동적 감시 {num(s.targetWatchSize).ok ? `최대 ${String(s.targetWatchSize)}종목` : ''}</> },
            { k: '주기', v: str(s.timeframe) ?? <Unknown /> },
            { k: '시작', v: <Time raw={s.startedAt} empty="시작 전" /> },
            { k: '갱신', v: <RefreshState d={session} now={now} /> },
          ]} />
        </div>
        {(s.status === 'CREATED' || running || stopped) && (
          <div role="group" aria-label="운영 제어" className="flex items-center gap-2 rounded-lg border border-dashed border-slate-300 p-2 dark:border-slate-700">
            <span className="px-1 text-xs text-slate-500">운영 제어</span>
            {!running && (
              <ControlButton label={s.status === 'CREATED' ? '시작' : '재시작'} pendingLabel="요청 중…" pending={startM.isPending}
                onConfirm={() => startM.mutate(sid, after)}
                confirmText={`${confirmBase} 세션을 ${s.status === 'CREATED' ? '시작' : '재시작'}합니다. ${mode.mode === 'REAL' ? '실자금 주문이 나갈 수 있습니다.' : ''}\n계속할까요?`} />
            )}
            {running && (
              <>
                <ControlButton label="정지" pendingLabel="정지 요청 중…" pending={stopM.isPending} onConfirm={() => stopM.mutate(sid, after)}
                  confirmText={`${confirmBase} 세션을 정지합니다.\n\n정지에는 보유 포지션 시장가 청산이 포함됩니다(기존 계약).\n계속할까요?`} />
                <ControlButton danger label="비상정지" pendingLabel="처리 중…" pending={emergencyM.isPending} onConfirm={() => emergencyM.mutate(sid, after)}
                  confirmText={`${confirmBase} 비상 정지 — 보유 포지션을 시장가로 청산합니다.\n계속할까요?`} />
              </>
            )}
          </div>
        )}
      </header>
      {(startM.isError || stopM.isError || emergencyM.isError) && <Notice tone="danger">운영 요청이 실패했습니다. 세션 상태를 다시 확인하세요.</Notice>}

      <SupervisionLeaseStatus d={lease} now={now} who={{ kind: 'DYNAMIC', id: sid, mode: mode.mode, status: s.status }} />

      <MetricRow>
        <Metric label="세션 장부 자산" value={<Val raw={s.totalAssetKrw} />}
          sub={<>초기 <Val raw={s.initialCapital} /> · 장부 기준 {bookReturn === null ? <Unknown /> : <span className="whitespace-nowrap tabular-nums">{fmtPctValue(bookReturn)}</span>}</>}
          note="매수 시 취득원가로 갱신되는 앱 장부값. 보유 중 시세 변동 미반영. (원천: totalAssetKrw)" />
        <Metric label="세션 가용 KRW" value={<Val raw={s.availableKrw} />} note="이 세션 장부의 주문 가능 잔액. 계좌 전체 아님. (원천: availableKrw)" />
        <Metric label="저장 실현손익" value={<Val raw={s.realizedPnl} pnl />}
          sub={<>미실현(저장) <Val raw={s.unrealizedPnl} pnl /> · 합 <Val raw={s.totalPnl} pnl /></>}
          note="포지션 저장값 집계. 수수료 반영 범위는 원천에서 보장되지 않아 순손익으로 단정하지 않으며, 화면에서 수수료를 다시 빼거나 더하지 않음. (원천: realizedPnl)" />
        <Metric label="현재 보유(OPEN/CLOSING)"
          value={history.state !== 'ok' ? <Unknown label={history.state === 'error' ? '조회 실패' : '불러오는 중'} />
            : current.length > 0 ? current.map(p => coinLabel(p.coinPair) ?? '?').join(', ')
            : zeroConfirmed ? '보유 없음' : <Unknown label="현재 미확인" />}
          sub={history.state === 'ok' && (current.length > 0
            ? `${current.length}건${isFresh(history) ? '' : ' · 마지막 확인 기준'}`
            : zeroConfirmed ? (pastRef ? `현재 0건 — 세션의 #${pastRef.id} 는 CLOSED 과거 포지션 참조` : '현재 0건 — 신선한 정상 응답·상태 불명 0·세션 필드 일치') : zeroReason)}
          note="CLOSED 이력의 수량은 현재 보유로 합산하지 않음. 보유 0은 신선한 정상 응답이고 상태 불명·세션 포인터 모순이 없을 때만 확정." />
      </MetricRow>
      <QueryState d={history} what="보유 이력" now={now} />

      <Tabs label="세션 상세 구분" active={tab} onChange={setTab} tabs={[
        { key: 'summary', label: '요약' },
        { key: 'positions', label: '포지션·이력', count: history.state === 'ok' ? hist?.length : undefined },
        { key: 'decisions', label: '판단 기록' },
        { key: 'settings', label: '설정·위험' },
      ]} />

      <TabPanel k="summary" active={tab}>
        {cautions.length > 0 && <div className="space-y-2">{cautions.map((c, i) => <Notice key={i} tone={c.tone}>{c.text}</Notice>)}</div>}
        {pastNote && <Notice tone="info">{pastNote}</Notice>}

        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="현재 단계" aside={running ? scan.label : st.label}>
            {running && s.scanState === 'POSITION_MONITORING' && cur ? (
              <CurrentPosition pos={cur} now={now} />
            ) : (
              <p className="text-sm text-slate-700 dark:text-slate-200">
                {running ? (s.scanState === 'SCANNING' ? '매수 후보를 스캔하는 단계입니다. 신호가 나와도 필터·한도를 통과해야 주문이 나갑니다.' : '세션 단계 값을 해석할 수 없습니다.')
                  : '운영 중이 아닙니다. 아래 감시목록은 마지막으로 저장된 값입니다.'}
              </p>
            )}
            <div className="mt-3 border-t border-slate-100 pt-2 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
              <b className="font-medium text-slate-600 dark:text-slate-300">실시간 시세 구독</b>:{' '}
              {history.state !== 'ok' ? '보유 이력 조회가 성공하지 않아 판단하지 않습니다.'
                : openNow.length > 0 ? `OPEN 보유 ${openNow.map(p => coinLabel(p.coinPair)).join(', ')} 이 구독 대상입니다${isFresh(history) ? '' : '(마지막 확인 기준)'}.`
                : zeroConfirmed ? '현재 OPEN 보유 0건 — 무보유라면 이 세션 몫 구독 0이 정상일 수 있습니다. 실제 연결 상태는 미확인.'
                : '현재 보유를 확정하지 못해 구독 0이 정상인지 판단하지 않습니다.'}
              <details className="mt-1">
                <summary className="cursor-pointer select-none">구독 기준 보기</summary>
                <p className="mt-1">구독은 감시목록 전체가 아니라 RUNNING 세션의 OPEN 보유 코인 기준입니다. 세션별 구독·연결 상태 API 가 없어 이 화면은 연결 정상 여부를 판정하지 않습니다.</p>
              </details>
            </div>
          </Panel>

          <Panel title="감시 코인" aside={watch.state === 'ok' ? `${watch.coins.length}종목` : undefined}>
            {watch.state === 'missing' && <p className="text-sm text-slate-500">감시목록 미수신(값 없음) — 0종목과 다릅니다.</p>}
            {watch.state === 'invalid' && <p className="text-sm text-amber-800 dark:text-amber-300">감시목록 형식 오류 — 해석하지 않음.</p>}
            {watch.state === 'ok' && (watch.coins.length === 0 ? <p className="text-sm text-slate-500">정상 응답 — 감시 0종목.</p> : (
              <ul className="flex flex-wrap gap-1.5" aria-label="감시 코인">
                {watch.coins.map(c => {
                  const held = current.some(p => p.coinPair === c);
                  const pointer = s.currentCoinPair === c;
                  return (
                    <li key={c} className={`rounded border px-1.5 py-0.5 text-xs tabular-nums ${held ? 'border-amber-400 font-semibold text-amber-800 dark:border-amber-700 dark:text-amber-300' : 'border-slate-200 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}>
                      {coinLabel(c)}{held && ' · 보유'}{pointer && !held && ' · 현재 필드'}
                    </li>
                  );
                })}
              </ul>
            ))}
            <KV rows={[
              { k: '선택 흐름', v: <>거래량 상위 {num(s.maxCandidateSize).ok ? String(s.maxCandidateSize) : <Unknown />} → ATR≥{num(s.minAtrPct).ok ? `${String(s.minAtrPct)}%` : <Unknown />}, 스프레드≤{num(s.maxSpreadPct).ok ? `${String(s.maxSpreadPct)}%` : <Unknown />} → 최대 {num(s.targetWatchSize).ok ? String(s.targetWatchSize) : <Unknown />}</> },
              { k: '후보 선택/제외 사유', v: <span className="text-slate-500">원천 없음(코인별 사유 API 미제공)</span> },
              { k: '목록 저장 시각', v: <Time raw={s.watchlistRefreshedAt} empty="기록 없음" meaning="세션 watchlist_refreshed_at" />, hint: '공유 유니버스 사용 시 실제 갱신은 공용 시간 버킷을 따르며, 설정 주기와 다를 수 있음' },
            ]} />
          </Panel>
        </div>

        <Panel title="최근 판단" aside="신호 ≠ 주문 승인 ≠ 체결">
          {!logKind ? <p className="text-sm text-slate-500">자금 모드 미확인 — 로그 구분(DYNAMIC/DYN_PAPER)을 정할 수 없어 조회하지 않음.</p> : (
            <>
              <QueryState d={logs} what="판단 기록" now={now} />
              {latest && <p className={latest.tone === 'warn' ? 'text-sm text-amber-800 dark:text-amber-300' : 'text-sm text-slate-700 dark:text-slate-200'}>{latest.text}</p>}
            </>
          )}
        </Panel>
      </TabPanel>

      <TabPanel k="positions" active={tab}>
        <Panel title="현재 보유" aside="OPEN · CLOSING">
          <WithData d={history} what="보유 이력" now={now}>{() => <HoldTable rows={current} empty={zeroConfirmed ? '정상 응답 — 현재 보유 0건.' : `OPEN/CLOSING 행 없음 — ${zeroReason ?? '현재 미확인'}.`} />}</WithData>
        </Panel>
        {unknownPos.length > 0 && <Panel title="상태 불명 포지션" aside="합산 제외"><HoldTable rows={unknownPos} /></Panel>}
        <Panel title="청산 이력" aside="CLOSED · 최신순 · 수량은 기록 수량">
          <WithData d={history} what="보유 이력" now={now}>{() => <ClosedTable rows={closed} />}</WithData>
        </Panel>
        <Panel title="청산 통계" aside="세션 응답의 집계값">
          <ClosedStats s={s} />
        </Panel>
        <Panel title="주문" aside={orders.state === 'ok'
          ? `${orders.data.sessionKind} #${orders.data.sessionId} · 이 쪽 ${orders.data.content.length}건 / 전체 주문 행 ${num(orders.data.page.totalElements).ok ? String(orders.data.page.totalElements) : '미확인'}건 · 행 ≠ 체결`
          : orderKind ? `${orderKind} 범위 · 허용 필드` : undefined}>
          {!orderKind ? <p className="text-sm text-slate-500">자금 모드 미확인 — 주문 범위(DYNAMIC/DYN_PAPER)를 정할 수 없어 조회하지 않음.</p> : (
            <>
              <OrderPager label="DYNAMIC 주문" page={orderPage} sort={orderSort} totalPages={dataOf(orders)?.page.totalPages}
                onPage={setOrderPage} onSort={v => { setOrderSort(v); setOrderPage(0); }} />
              <WithData d={orders} what="주문" now={now}>{o => (
                <>
                  <OrderTable rows={o.content} empty={orderPage > 0 ? '정상 응답 — 이 쪽 주문 0건.' : undefined} />
                  <p className="mt-2 text-xs text-slate-500">서버 응답 시각 <Time raw={o.asOf} meaning="서버가 이 응답을 만든 시각 — 각 주문 값의 원천 시각 아님" /> · 정렬 {o.sort}</p>
                </>
              )}</WithData>
            </>
          )}
        </Panel>
      </TabPanel>

      <TabPanel k="decisions" active={tab}>
        <Panel title="판단 기록" aside={`최근 20건 · ${logKind ?? '구분 미확인'} · 10초 갱신`}>
          <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
            신호는 전략 판단, &lsquo;주문 진행&rsquo;은 주문을 냈는지(was_executed), 차단은 필터·한도·위험 거절 사유(blocked_reason)입니다.
          </p>
          {!logKind ? <p className="text-sm text-slate-500">자금 모드 미확인 — 조회하지 않음.</p>
            : <WithData d={logs} what="판단 기록" now={now}>{l => <DecisionTable logs={l.content} showCoin />}</WithData>}
        </Panel>
      </TabPanel>

      <TabPanel k="settings" active={tab}>
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="자본·위험 설정">
            <KV rows={[
              { k: '자금 모드', v: <Badge tone={mode.tone}>{mode.label}</Badge> },
              { k: '초기 자본', v: <Val raw={s.initialCapital} /> },
              { k: '투자 비율', v: (() => { const r = ratioToPct(s.investRatio); return r.ok ? `${r.v.toFixed(1)}%` : <Unknown n={r} />; })(), hint: '가용 KRW 대비' },
              { k: '손절률 하한', v: <Val raw={s.stopLossPct} kind="pct" signed={false} unit="" />, hint: '실제 손절가는 진입 시 ATR 와 비교해 넓은 쪽 — 포지션의 손절가를 보세요' },
              { k: '최대 보유', v: s.maxHoldHours == null ? <Unknown /> : (numOrNull(s.maxHoldHours) ?? 0) > 0 ? `${String(s.maxHoldHours)}시간` : '제한 없음(0)' },
              { k: '응답 수익률(returnPct)', v: <Val raw={s.returnPct} kind="pct" />, hint: '서버는 입력 누락 시 0 을 돌려준다 — 요약에서는 직접 계산값을 씀' },
            ]} />
          </Panel>
          <Panel title="감시목록 필터">
            <KV rows={[
              { k: '거래량 상위 후보', v: num(s.maxCandidateSize).ok ? `${String(s.maxCandidateSize)}개` : <Unknown /> },
              { k: '최종 감시 최대', v: num(s.targetWatchSize).ok ? `${String(s.targetWatchSize)}개` : <Unknown /> },
              { k: '최소 ATR(14)', v: <Val raw={s.minAtrPct} kind="pct" signed={false} unit="" /> },
              { k: '최대 스프레드', v: <Val raw={s.maxSpreadPct} kind="pct" signed={false} unit="" /> },
              { k: '감시목록 갱신 설정', v: num(s.watchlistRefreshMin).ok ? `${String(s.watchlistRefreshMin)}분` : <Unknown />, hint: '세션 설정값. 공유 유니버스 사용 시 실제 주기가 아닐 수 있음' },
            ]} />
          </Panel>
          <Panel title="세션 기록">
            <KV rows={[
              { k: '생성', v: <Time raw={s.createdAt} /> },
              { k: '시작', v: <Time raw={s.startedAt} empty="시작 전" /> },
              { k: '정지', v: <Time raw={s.stoppedAt} empty="정지 기록 없음" />, hint: stopped ? '정지 기록만으로 잔량·정산 완료를 뜻하지 않음' : undefined },
              { k: '현재 포지션 ID', v: s.currentPositionId == null ? '없음' : String(s.currentPositionId) },
            ]} />
          </Panel>
        </div>
        <TrialCostCapPanel d={cap} now={now} who={{ kind: 'DYNAMIC', id: sid, mode: mode.mode }} />
      </TabPanel>
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <Link href="/trading/dynamic" className="inline-block rounded text-sm text-slate-500 outline-none hover:text-slate-900 focus-visible:ring-2 focus-visible:ring-sky-500 dark:hover:text-slate-100">← DYNAMIC 세션 목록</Link>
      {children}
    </div>
  );
}

function CurrentPosition({ pos, now }: { pos: Row; now: number }) {
  const opened = toDate(pos.openedAt);
  const entry = num(pos.entryPrice), sl = num(pos.stopLossPrice), tp = num(pos.takeProfitPrice);
  const pct = (a: typeof sl) => (entry.ok && a.ok && entry.v > 0 ? fmtPctValue((a.v / entry.v - 1) * 100) : null);
  return (
    <KV rows={[
      { k: '코인', v: <b>{coinLabel(pos.coinPair) ?? <Unknown />}</b> },
      { k: '상태', v: (() => { const v = positionStatusView(pos.status, pos); return <Badge tone={v.tone}>{v.label}</Badge>; })() },
      { k: '진입가', v: <Val raw={pos.entryPrice} /> },
      { k: '손절가', v: <><Val raw={pos.stopLossPrice} />{pct(sl) && <span className="ml-1 text-xs text-slate-500">({pct(sl)})</span>}</> },
      { k: '익절가', v: <><Val raw={pos.takeProfitPrice} />{pct(tp) && <span className="ml-1 text-xs text-slate-500">({pct(tp)})</span>}</> },
      { k: '투입 KRW', v: <Val raw={pos.investedKrw} />, hint: '저장 투입액 — 매수 수수료 포함 여부는 정산 경로마다 다름' },
      { k: '미실현(저장)', v: <Val raw={pos.unrealizedPnl} pnl /> },
      { k: '진입', v: <><Time raw={pos.openedAt} />{opened && <span className="ml-1 text-xs text-slate-500">· {fmtMinutes((now - opened.getTime()) / 60000)} 보유</span>}</> },
    ]} />
  );
}

function HoldTable({ rows, empty = '정상 응답 — 현재 보유 0건.' }: { rows: Row[]; empty?: string }) {
  const cols: Col<Row>[] = [
    { key: 'c', head: '코인', cell: p => <b>{coinLabel(p.coinPair) ?? '—'}</b> },
    { key: 's', head: '상태', cell: p => { const v = positionStatusView(p.status, p); return <Badge tone={v.tone}>{v.label}</Badge>; } },
    { key: 'q', head: '수량', align: 'right', cell: p => <Val raw={p.size} kind="qty" /> },
    { key: 'a', head: '평균 단가', align: 'right', cell: p => <Val raw={p.avgPrice} /> },
    { key: 'i', head: '투입 KRW', align: 'right', cell: p => <Val raw={p.investedKrw} /> },
    { key: 'u', head: '미실현(저장)', align: 'right', cell: p => <Val raw={p.unrealizedPnl} pnl /> },
    { key: 'sl', head: '손절가', align: 'right', mobileHide: true, cell: p => <Val raw={p.stopLossPrice} /> },
    { key: 'tp', head: '익절가', align: 'right', mobileHide: true, cell: p => <Val raw={p.takeProfitPrice} /> },
    { key: 'o', head: '진입', cell: p => <Time raw={p.openedAt} /> },
    { key: 'r', head: '매수 사유', mobileHide: true, className: 'max-w-xs', cell: p => <span className="text-slate-600 dark:text-slate-300">{str(p.buyReason) ?? '사유 기록 없음'}</span> },
  ];
  return <DataTable rows={rows} cols={cols} rowKey={p => String(p.id)} caption="현재 보유" empty={empty} />;
}

/**
 * 무거래 확정 행만 청산가·실현·수익률을 '해당 없음' 으로 둔다(closedTradeKind 의 no-trade: ENTRY_REJECTED·수량 0·주문 0).
 * 🔴 CLOSED·수량 0 만으로는 숨기지 않는다 — 응답에 주문·체결·실현값이 있으면 그대로 보이고, 누락이면 '미확인'.
 */
const isNoTrade = (p: Row) => p.status === 'CLOSED' && closedTradeKind(p) === 'no-trade';
const NA = <span className="text-slate-500">해당 없음(무거래)</span>;

function ClosedTable({ rows }: { rows: Row[] }) {
  const cols: Col<Row>[] = [
    { key: 'c', head: '코인', cell: p => <b>{coinLabel(p.coinPair) ?? '—'}</b> },
    {
      key: 's', head: '결과', cell: p => {
        const v = positionStatusView(p.status, p);
        const label = exitLabel(p.exitReason);
        return (
          <span className="flex flex-wrap gap-1">
            <Badge tone={v.tone}>{v.label}</Badge>
            {label && <ExitReason reason={p.exitReason} fallback={<Badge>{label}</Badge>} />}
            {p.countsTowardPerformance === false && <Badge tone="warn">성과 제외</Badge>}
          </span>
        );
      },
    },
    { key: 'q', head: '기록 수량', align: 'right', mobileHide: true, cell: p => <Val raw={p.size} kind="qty" /> },
    { key: 'e', head: '진입가', align: 'right', mobileHide: true, cell: p => <Val raw={p.avgPrice ?? p.entryPrice} /> },
    { key: 'x', head: '청산가', align: 'right', cell: p => (isNoTrade(p) ? NA : p.exitPrice == null ? <Unknown label="기록 없음" /> : <Val raw={p.exitPrice} />) },
    { key: 'r', head: '저장 실현', align: 'right', cell: p => (isNoTrade(p) ? NA : <Val raw={p.realizedPnl} pnl />) },
    { key: 'p', head: '수익률(저장)', align: 'right', cell: p => (isNoTrade(p) ? NA : <Val raw={p.returnPct} kind="pct" pnl unit="" />) },
    { key: 'n', head: '주문 수', align: 'right', mobileHide: true, cell: p => (num(p.orderCount).ok ? String(p.orderCount) : <Unknown />) },
    { key: 'f', head: '수수료 환산(참고)', align: 'right', mobileHide: true, cell: p => <Val raw={p.totalFee} /> },
    { key: 'h', head: '보유', mobileHide: true, cell: p => fmtMinutes(p.holdMinutes) ?? <Unknown /> },
    { key: 't', head: '매도 확인', cell: p => (p.sellAt ? <Time raw={p.sellAt} meaning="매도 주문 filled_at — 앱 체결 확인 시각" /> : <Time raw={p.closedAt} meaning="포지션 closed_at" />) },
    { key: 'why', head: '매수/매도 사유', mobileHide: true, className: 'max-w-sm', cell: p => <span className="text-xs text-slate-600 dark:text-slate-300">매수: {str(p.buyReason) ?? '기록 없음'}<br />매도: <ExitReason reason={str(p.sellReason)} fallback={str(p.sellReason) ?? '기록 없음'} /></span> },
  ];
  return <DataTable rows={rows} cols={cols} rowKey={p => String(p.id)} caption="청산 이력" empty="정상 응답 — 청산 이력 0건." />;
}

function ClosedStats({ s }: { s: Row }) {
  const closedN = num(s.closedTradeCount);
  const counts = (s.exitReasonCounts && typeof s.exitReasonCounts === 'object') ? s.exitReasonCounts as Record<string, unknown> : null;
  return (
    <>
      <KV rows={[
        { k: '유효 청산', v: closedN.ok ? `${closedN.v}건` : <Unknown n={closedN} />, hint: '서버 집계 기준: 기록 수량>0 이고 저장 실현값이 있는 CLOSED 만' },
        { k: '승률', v: s.winRatePct == null ? (closedN.ok && closedN.v === 0 ? '표본 없음' : <Unknown />) : <>{String(s.winRatePct)}% <span className="text-xs text-slate-500">({String(s.winCount ?? '?')}승)</span></> },
        { k: '건당 평균(저장 실현)', v: s.avgPnl == null ? '—' : <Val raw={s.avgPnl} pnl /> },
        { k: '평균 보유', v: s.avgHoldMinutes == null ? '—' : fmtMinutes(s.avgHoldMinutes) ?? <Unknown /> },
        { k: '최고 / 최저', v: <>{coinLabel(s.bestCoin) ?? '—'} <Val raw={s.bestPnl ?? null} pnl /> / {coinLabel(s.worstCoin) ?? '—'} <Val raw={s.worstPnl ?? null} pnl /></> },
        { k: '수수료 환산(참고)', v: <Val raw={s.totalFee} />, hint: '서버가 투입액·청산가에 수수료율을 곱해 다시 계산한 값 — 저장 실현손익 반영 여부는 원천에서 보장되지 않아 화면에서 빼거나 더하지 않음' },
      ]} />
      {counts && Object.keys(counts).length > 0 && (
        <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
          청산 사유: {Object.entries(counts).map(([k, v]) => `${exitLabel(k)} ${String(v)}건`).join(' · ')}
        </p>
      )}
      {closedN.ok && closedN.v > 0 && closedN.v < 10 && <p className="mt-1 text-xs text-slate-500">표본 {closedN.v}건 — 승률·평균은 통계적 의미가 약합니다.</p>}
    </>
  );
}
