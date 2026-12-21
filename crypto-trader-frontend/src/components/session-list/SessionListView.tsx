'use client';

/**
 * LIVE·DYNAMIC 세션 목록 공용 보기 — FE03 목록 정리 + 모던 미니멀 리디자인.
 *
 * 🔴 규칙(상세 화면과 같다)
 *  - 목록 조회 실패·형식 불일치는 '세션 0개' 가 아니라 조회 실패다. 마지막 성공 뒤 실패는 오래된 자료로 표시한다.
 *  - 자금 모드가 없으면 REAL 로 채우지 않는다. 모르는 상태는 '불명' 필터로 따로 둔다.
 *  - 행의 금액은 세션 장부값(저장값)이다. 목록 일부(필터 결과)로 전체 총액·총손익을 만들지 않는다.
 *  - 필터·검색·정렬은 화면 안에서만 바뀐다(요청 없음). 상태는 sessionStorage 에 남겨 상세에서 돌아와도 유지한다.
 *  - 시작·정지 등 기존 제어는 '제어' 열에 두고 모두 대상 유형#ID 를 적은 확인창을 거친다. 제어 기능은 늘리지 않는다.
 *  - 단계 분리: 운용 중 / 시작 전 / 종료 이력(정지·비상정지·삭제됨). 기본은 운용 중이라 종료된 시험 세션이 기본 목록에 섞이지 않는다.
 *    종료 이력은 숨기거나 지우지 않는다 — 탭에서 그대로 보고, 각 행·번호 입력으로 과거 상세를 연다(조회만).
 *  - 상태 불명은 종료 이력으로 접지 않는다. 기본 탭에서도 개수 경고를 띄운다.
 *  - 삭제 보호: REAL·자금 모드 미확인 세션의 삭제 버튼은 비활성+이유 표시(서버도 거절). 탭 분리는 읽기 필터이며 상태를 바꾸지 않는다.
 */
import { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { num, str, coinLabel, fmtPctValue } from '@/lib/sessionDetail/format';
import type { Detail } from '@/lib/sessionDetail/query';
import { parseSessionStrategyBadges } from '@/lib/paperSessionBadges';
import {
  sessionStatusView, fundModeView, scanStateView, parseWatchlist, statusGroup, lifecycleOf, sessionDeleteBlock, type Lifecycle,
} from '@/lib/sessionDetail/model';
import { Badge, Val, Time, Unknown, QueryState, DataTable, RefreshState, ControlButton, type Col } from '@/components/session-detail/ui';
import { SurfaceCard } from '@/components/ui/MinimalLayout';

export type Row = Record<string, unknown>;
export type ListKind = 'LIVE' | 'DYNAMIC';

export type StatusFilter = 'running' | 'created' | 'ended' | 'unknown' | 'all';
type SortKey = 'id-desc' | 'id-asc' | 'status';

const FILTERS: { key: StatusFilter; label: string; match: (g: Lifecycle) => boolean }[] = [
  { key: 'running', label: '운용 중', match: g => g === 'running' },
  { key: 'created', label: '시작 전', match: g => g === 'created' },
  { key: 'ended', label: '종료 이력', match: g => g === 'ended' },
  { key: 'unknown', label: '상태 불명', match: g => g === 'unknown' },
  { key: 'all', label: '전체', match: () => true },
];
const STATUS_ORDER: Record<Lifecycle, number> = { running: 0, created: 1, unknown: 2, ended: 3 };
/** 이전 화면의 저장 필터 키 → 새 키. 'active'(운영·대기)는 운용 중으로, 'stopped' 는 종료 이력으로 옮긴다. */
const LEGACY_FILTER: Record<string, StatusFilter> = { active: 'running', stopped: 'ended' };

type Saved = { filter: StatusFilter; q: string; sort: SortKey };

/** 목록 화면 상태 — 처음 렌더는 기본값, 마운트 뒤 sessionStorage 값을 복원한다(서버 렌더와 어긋나지 않게). */
function useSavedListState(kind: ListKind, defaultFilter: StatusFilter) {
  const storageKey = `session-list:${kind}`;
  const [st, setSt] = useState<Saved>({ filter: defaultFilter, q: '', sort: 'id-desc' });
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(storageKey);
      if (!raw) return;
      const v = JSON.parse(raw) as Partial<Saved>;
      const f = typeof v.filter === 'string' ? (LEGACY_FILTER[v.filter] ?? v.filter) : undefined;
      // 마운트 뒤 1회 복원 — 저장된 필터를 서버 렌더 기본값 위에 덮는다.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setSt(prev => ({
        filter: FILTERS.some(x => x.key === f) ? f as StatusFilter : prev.filter,
        q: typeof v.q === 'string' ? v.q.slice(0, 60) : prev.q,
        sort: v.sort === 'id-asc' || v.sort === 'status' || v.sort === 'id-desc' ? v.sort : prev.sort,
      }));
    } catch { /* 저장값 손상 — 기본값 유지 */ }
  }, [storageKey]);
  const update = (patch: Partial<Saved>) => setSt(prev => {
    const next = { ...prev, ...patch };
    try { sessionStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* 저장 불가 — 화면 상태만 유지 */ }
    return next;
  });
  return [st, update] as const;
}

/** 검색: `#123`·숫자는 ID 일치(앞부분), 그 밖은 전략·코인 부분 일치(대소문자 무시). */
function matchQuery(r: Row, q: string): boolean {
  const t = q.trim().toLowerCase();
  if (!t) return true;
  const idText = String(r.id ?? '');
  const digits = t.replace(/^#/, '');
  if (/^\d+$/.test(digits)) return idText.startsWith(digits);
  return [r.strategyType, r.coinPair, r.currentCoinPair].some(v => typeof v === 'string' && v.toLowerCase().includes(t));
}

export type Controls = {
  onStart?: (id: number) => void;
  onStop?: (id: number) => void;
  onEmergency?: (id: number) => void;
  onDelete?: (id: number) => void;
  pendingId?: number | null;
};

export function SessionListView({ kind, list, now, defaultFilter, controls, onCreateFirst }: {
  kind: ListKind;
  list: Detail<Row[]>;
  now: number;
  defaultFilter: StatusFilter;
  controls: Controls;
  onCreateFirst?: () => void;
}) {
  const [st, update] = useSavedListState(kind, defaultFilter);
  const rows = useMemo(() => (list.state === 'ok' ? list.data : []), [list]);

  const counts = useMemo(() => {
    const c: Record<StatusFilter, number> = { running: 0, created: 0, ended: 0, unknown: 0, all: 0 };
    for (const r of rows) {
      const g = lifecycleOf(r.status);
      for (const f of FILTERS) if (f.match(g)) c[f.key]++;
    }
    return c;
  }, [rows]);

  const shown = useMemo(() => {
    const f = FILTERS.find(x => x.key === st.filter) ?? FILTERS[FILTERS.length - 1];
    const out = rows.filter(r => f.match(lifecycleOf(r.status)) && matchQuery(r, st.q));
    const idOf = (r: Row) => (num(r.id).ok ? Number(r.id) : -1);
    out.sort((a, b) => st.sort === 'id-asc' ? idOf(a) - idOf(b)
      : st.sort === 'status' ? (STATUS_ORDER[lifecycleOf(a.status)] - STATUS_ORDER[lifecycleOf(b.status)]) || idOf(b) - idOf(a)
      : idOf(b) - idOf(a));
    return out;
  }, [rows, st]);

  const label = kind === 'LIVE' ? 'LIVE' : 'DYNAMIC';
  const detailHref = (id: unknown) => (kind === 'LIVE' ? `/trading/${String(id)}` : `/trading/dynamic/${String(id)}`);

  const cols: Col<Row>[] = [
    {
      key: 'id', head: '세션', cell: r => (
        <Link href={detailHref(r.id)} className="whitespace-nowrap rounded font-bold text-[#3182f6] underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#3182f6] dark:text-[#4b94ff]">
          {label} #{String(r.id)}
        </Link>
      ),
    },
    {
      key: 'st', head: '상태', cell: r => {
        const s = sessionStatusView(r.status);
        const m = fundModeView(kind === 'LIVE' ? r.sessionType : r.tradingMode);
        const running = r.status === 'RUNNING';
        return (
          <span className="flex flex-wrap gap-1">
            <Badge tone={m.tone}>{m.label}</Badge>
            <Badge tone={s.tone}>{s.label}</Badge>
            {kind === 'DYNAMIC' && running && (() => { const v = scanStateView(r.scanState, true); return <Badge tone={v.tone}>{v.label}</Badge>; })()}
          </span>
        );
      },
    },
    {
      key: 'sg', head: '전략·주기', cell: r => {
        const { entryFilterLabels, volTarget } = parseSessionStrategyBadges(r.strategyParams);
        return (
          <>
            <span className="break-all font-medium">{str(r.strategyType) ?? <Unknown />} <span className="font-normal text-[#8b95a1]">· {str(r.timeframe) ?? '?'}</span></span>
            {(entryFilterLabels.length > 0 || volTarget) && (
              <span className="mt-1 flex flex-wrap gap-1">
                {entryFilterLabels.length > 0 && <Badge tone="info" title="진입 품질 필터">{entryFilterLabels.join('+')}</Badge>}
                {volTarget && <Badge tone="ok" title="VolTarget">{volTarget.label}</Badge>}
              </span>
            )}
          </>
        );
      },
    },
    {
      key: 'coin', head: kind === 'LIVE' ? '코인' : '감시', cell: r => {
        if (kind === 'LIVE') return <><span className="font-medium">{coinLabel(r.coinPair) ?? <Unknown />}</span> <span className="text-xs text-[#8b95a1]">(고정)</span></>;
        const w = parseWatchlist(r.watchlistJson);
        return (
          <span className="text-sm">
            동적 · 최대 {num(r.targetWatchSize).ok ? String(r.targetWatchSize) : '?'}
            <span className="block text-xs text-[#8b95a1]">
              {w.state === 'ok' ? `저장 목록 ${w.coins.length}종목` : w.state === 'missing' ? '목록 미수신' : '목록 형식 오류'}
              {str(r.currentCoinPair) && ` · 현재 필드 ${coinLabel(r.currentCoinPair)}`}
            </span>
          </span>
        );
      },
    },
    { key: 'av', head: '세션 가용', align: 'right', cell: r => <Val raw={r.availableKrw} /> },
    {
      key: 'ta', head: '장부 자산', align: 'right', cell: r => {
        const i = num(r.initialCapital), t = num(r.totalAssetKrw);
        return (
          <span>
            <Val raw={r.totalAssetKrw} />
            <span className="block text-xs text-[#8b95a1]">
              장부 기준 {i.ok && t.ok && i.v > 0 ? fmtPctValue(((t.v - i.v) / i.v) * 100) : '미확인'}
            </span>
          </span>
        );
      },
    },
    {
      key: 'tm', head: '시작 / 정지', mobileHide: true, cell: r => (
        <span className="text-xs">
          <Time raw={r.startedAt} empty="시작 전" />
          {r.stoppedAt != null && <span className="block text-[#8b95a1]">정지 <Time raw={r.stoppedAt} /></span>}
        </span>
      ),
    },
    { key: 'ctl', head: '제어', cell: r => <RowControls kind={kind} r={r} controls={controls} /> },
  ];

  return (
    <SurfaceCard padding="md" className="space-y-4">
      <div aria-label={`${label} 세션 목록`} className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div role="group" aria-label="상태 필터" className="inline-flex flex-wrap gap-1 rounded-xl bg-[#f2f4f6] p-1 dark:bg-[#20232d]">
            {FILTERS.map(f => (
              <button key={f.key} type="button" aria-pressed={st.filter === f.key} onClick={() => update({ filter: f.key })}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[#3182f6] cursor-pointer ${st.filter === f.key
                  ? 'bg-white text-[#191f28] shadow-xs dark:bg-[#181a21] dark:text-[#f3f5f8]'
                  : 'text-[#8b95a1] hover:text-[#4e5968] dark:hover:text-[#d1d6db]'}`}>
                {f.label} <span className="ml-0.5 tabular-nums opacity-75">{list.state === 'ok' ? counts[f.key] : '–'}</span>
              </button>
            ))}
          </div>
          <div className="flex w-full items-center gap-2 sm:w-auto">
            <label className="sr-only" htmlFor={`q-${kind}`}>ID·전략 검색</label>
            <input id={`q-${kind}`} type="search" value={st.q} maxLength={60} placeholder="ID(#215) 또는 전략·코인"
              onChange={e => update({ q: e.target.value })}
              className="min-w-0 flex-1 rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3 py-1.5 text-sm text-[#191f28] outline-none transition-colors focus:border-[#3182f6] focus:bg-white sm:w-56 dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#f3f5f8] dark:focus:bg-[#181a21]" />
            <label className="sr-only" htmlFor={`sort-${kind}`}>정렬</label>
            <select id={`sort-${kind}`} value={st.sort} onChange={e => update({ sort: e.target.value as SortKey })}
              className="rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-2.5 py-1.5 text-sm text-[#4e5968] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#d1d6db]">
              <option value="id-desc">최신 ID</option>
              <option value="id-asc">오래된 ID</option>
              <option value="status">상태순</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#8b95a1]">
          <span>
            {list.state === 'ok' ? <>표시 <b className="tabular-nums text-[#4e5968] dark:text-[#d1d6db]">{shown.length}</b> / 응답 {rows.length}개</> : '목록'}
            {' · '}금액은 세션 장부값(저장값) — 목록 합계는 만들지 않음
          </span>
          <span>갱신 <RefreshState d={list} now={now} /></span>
        </div>

        <QueryState d={list} what={`${label} 세션 목록`} now={now} />

        {list.state === 'ok' && counts.unknown > 0 && st.filter !== 'unknown' && st.filter !== 'all' && (
          <div role="status" className="flex flex-wrap items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/8 px-3.5 py-2 text-xs text-amber-800 dark:text-amber-200">
            상태 불명 {counts.unknown}개 — 운용 중·종료 이력 어느 쪽으로도 분류하지 않았습니다.
            <button type="button" onClick={() => update({ filter: 'unknown' })} className="rounded font-semibold underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-[#3182f6] cursor-pointer">보기</button>
          </div>
        )}

        {st.filter === 'ended' && <EndedNote kind={kind} />}

        {list.state === 'ok' && (rows.length === 0 ? (
          <div className="py-10 text-center text-sm text-[#8b95a1]">
            {list.stale ? '마지막 확인 시 세션 0개 — 현재 미확인.' : '정상 응답 — 등록된 세션 0개.'}
            {onCreateFirst && !list.stale && (
              <button type="button" onClick={onCreateFirst} className="ml-2 rounded font-semibold text-[#3182f6] underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#3182f6] dark:text-[#4b94ff] cursor-pointer">첫 세션 만들기</button>
            )}
          </div>
        ) : shown.length === 0 ? (
          <div className="py-10 text-center text-sm text-[#8b95a1]">
            조건에 맞는 세션 없음(응답 {rows.length}개 중).
            <button type="button" onClick={() => update({ filter: 'all', q: '' })} className="ml-2 rounded font-semibold text-[#3182f6] underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#3182f6] dark:text-[#4b94ff] cursor-pointer">필터 해제</button>
          </div>
        ) : (
          <DataTable rows={shown} cols={cols} rowKey={r => String(r.id)} caption={`${label} 세션`} empty="" />
        ))}
      </div>
    </SurfaceCard>
  );
}

/** 종료 이력 안내 + 번호로 과거 상세 열기(화면 이동만 한다. 조회는 상세 화면이 기존대로 GET 한다). */
function EndedNote({ kind }: { kind: ListKind }) {
  const router = useRouter();
  const [v, setV] = useState('');
  const id = v.trim().replace(/^#/, '');
  const valid = /^[1-9]\d{0,9}$/.test(id);
  const href = kind === 'LIVE' ? `/trading/${id}` : `/trading/dynamic/${id}`;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#e5e8eb] bg-[#f9fafb] px-3.5 py-2.5 text-xs text-[#4e5968] dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#b0b8c5]">
      <span>
        종료 이력 — 정지·비상 정지·삭제됨(기록 보존) 세션. 기록은 지우지 않으며 행을 눌러 과거 상세를 봅니다.
        {kind === 'DYNAMIC' && ' 삭제(보존) 처리된 DYNAMIC 세션은 서버 목록 응답에서 빠지므로 번호로 엽니다.'}
      </span>
      <form className="flex items-center gap-1.5" onSubmit={e => { e.preventDefault(); if (valid) router.push(href); }}>
        <label htmlFor={`open-${kind}`} className="whitespace-nowrap font-medium">번호로 상세</label>
        <input id={`open-${kind}`} inputMode="numeric" value={v} maxLength={11} placeholder="#94" onChange={e => setV(e.target.value)}
          className="w-20 rounded-lg border border-[#e5e8eb] bg-white px-2 py-1 text-sm text-[#191f28] outline-none focus:border-[#3182f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#f3f5f8]" />
        <button type="submit" disabled={!valid}
          className="rounded-lg border border-[#e5e8eb] bg-white px-2.5 py-1 font-semibold outline-none hover:bg-[#f2f4f6] focus-visible:ring-2 focus-visible:ring-[#3182f6] disabled:opacity-40 dark:border-[#282c38] dark:bg-[#20232d] dark:hover:bg-[#282c38] cursor-pointer">열기</button>
      </form>
    </div>
  );
}

function RowControls({ kind, r, controls }: { kind: ListKind; r: Row; controls: Controls }) {
  const id = Number(r.id);
  if (!Number.isInteger(id)) return <span className="text-xs text-[#8b95a1]">ID 오류 — 제어 없음</span>;
  const g = statusGroup(r.status);
  const mode = fundModeView(kind === 'LIVE' ? r.sessionType : r.tradingMode);
  const target = `${kind} #${id} (${mode.label}${kind === 'LIVE' && str(r.coinPair) ? ` · ${coinLabel(r.coinPair)}` : ''})`;
  const pending = controls.pendingId === id;
  const real = mode.mode === 'REAL' ? ' 실자금 주문이 나갈 수 있습니다.' : mode.mode === null ? ' 자금 모드 미확인 — 실자금일 수 있습니다.' : '';
  return (
    <div role="group" aria-label={`${kind} #${id} 제어`} className="flex flex-wrap gap-1.5">
      {(g === 'created' || g === 'stopped') && controls.onStart && (
        <ControlButton label={g === 'created' ? '시작' : '재시작'} pendingLabel="요청 중…" pending={pending}
          onConfirm={() => controls.onStart!(id)} confirmText={`${target} 세션을 ${g === 'created' ? '시작' : '재시작'}합니다.${real}\n계속할까요?`} />
      )}
      {g === 'running' && controls.onStop && (
        <ControlButton label="정지" pendingLabel="정지 요청 중…" pending={pending} onConfirm={() => controls.onStop!(id)}
          confirmText={`${target} 세션을 정지합니다.\n\n정지에는 보유 포지션 시장가 청산이 포함됩니다(기존 계약).\n계속할까요?`} />
      )}
      {g === 'running' && controls.onEmergency && (
        <ControlButton danger label="비상정지" pendingLabel="처리 중…" pending={pending} onConfirm={() => controls.onEmergency!(id)}
          confirmText={`${target} 비상 정지 — 보유 포지션을 시장가로 청산합니다.\n계속할까요?`} />
      )}
      {(g === 'created' || g === 'stopped') && controls.onDelete && (() => {
        const block = sessionDeleteBlock(kind === 'LIVE' ? r.sessionType : r.tradingMode, r.status);
        if (block) {
          const why = `del-why-${kind}-${id}`;
          return (
            <span className="flex flex-wrap items-center gap-1.5">
              <button type="button" disabled aria-describedby={why} title={block}
                className="cursor-not-allowed rounded-xl border border-[#e5e8eb] px-3 py-1.5 text-xs font-semibold text-[#8b95a1] opacity-60 dark:border-[#282c38]">삭제</button>
              <span id={why} className="text-xs text-[#8b95a1]">{block}</span>
            </span>
          );
        }
        return (
          <ControlButton danger label="삭제" pendingLabel="처리 중…" pending={pending} onConfirm={() => controls.onDelete!(id)}
            confirmText={`${target} 세션을 삭제(기록 보존) 처리합니다. 종료 이력에 '삭제됨'으로 남고 주문·전략 로그는 보존됩니다.\n남은 포지션·진행 중 주문·정산·정리 대기가 있으면 서버가 거절합니다(삭제는 청산하지 않습니다).\n계속할까요?`} />
        );
      })()}
      {g === 'deleted' && <span className="text-xs text-[#8b95a1]">삭제됨(기록 보존) — 제어 없음. 청산·잔고 대조 완료를 뜻하지 않음</span>}
      {g === 'unknown' && <span className="text-xs text-[#8b95a1]">상태 불명 — 제어 없음</span>}
    </div>
  );
}
