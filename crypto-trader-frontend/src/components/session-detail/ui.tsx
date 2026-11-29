'use client';

/**
 * 세션 상세 공용 표시 부품 — 저채도 바탕·얇은 구분선·숫자 tabular 정렬. 밝은/어두운 테마를 함께 지원한다.
 * 색만으로 상태를 구분하지 않는다: 배지는 항상 글자를 갖고, 미확인/오류 값은 글자와 점선 밑줄로 구분한다.
 */
import { useId, useRef, useState, type ReactNode, type KeyboardEvent } from 'react';
import {
  num, rawText, fmtKrwValue, fmtPctValue, fmtQtyValue, toneOf, fmtKstFull, fmtAgo, MISSING_LABEL, type Num,
} from '@/lib/sessionDetail/format';
import { describeFailure, type Detail } from '@/lib/sessionDetail/query';
import type { BadgeTone } from '@/lib/sessionDetail/model';

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ');

// ── 배지 ──────────────────────────────────────────────────────────────────────

const BADGE: Record<BadgeTone, string> = {
  neutral: 'border-slate-300 text-slate-600 dark:border-slate-700 dark:text-slate-300',
  info: 'border-sky-300 text-sky-700 dark:border-sky-800 dark:text-sky-300',
  ok: 'border-emerald-300 text-emerald-700 dark:border-emerald-800 dark:text-emerald-300',
  warn: 'border-amber-300 text-amber-800 dark:border-amber-800 dark:text-amber-300',
  danger: 'border-rose-300 text-rose-700 dark:border-rose-800 dark:text-rose-300',
};

export function Badge({ tone = 'neutral', children, title }: { tone?: BadgeTone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={cx('inline-flex items-center whitespace-nowrap rounded border px-1.5 py-px text-[11px] font-medium leading-4', BADGE[tone])}>
      {children}
    </span>
  );
}

// ── 값 표시 ───────────────────────────────────────────────────────────────────

const TONE_TEXT = {
  pos: 'text-emerald-700 dark:text-emerald-400',
  neg: 'text-rose-700 dark:text-rose-400',
  zero: 'text-slate-700 dark:text-slate-200',
  unknown: 'text-slate-500 dark:text-slate-400',
  plain: 'text-slate-900 dark:text-slate-100',
} as const;

/** 미확인/값 오류 — 0 과 시각적으로 다르게(점선 밑줄 + 글자). */
export function Unknown({ n, label }: { n?: Num; label?: string }) {
  const text = label ?? (n && !n.ok ? MISSING_LABEL[n.reason] : MISSING_LABEL.missing);
  return (
    <span title={n ? `원값: ${rawText(n.raw)}` : undefined}
      className="italic text-slate-500 underline decoration-dotted underline-offset-2 dark:text-slate-400">
      {text}
    </span>
  );
}

type ValueKind = 'krw' | 'pct' | 'qty' | 'count';

function formatValue(kind: ValueKind, v: number, signed: boolean): string {
  if (kind === 'krw') return fmtKrwValue(v, signed);
  if (kind === 'pct') return fmtPctValue(v, signed);
  if (kind === 'qty') return fmtQtyValue(v);
  return v.toLocaleString('ko-KR');
}

/**
 * 숫자 한 개. `raw` 는 응답 원값 그대로 넘긴다. 손익(`pnl`)이면 부호 색을 쓰고, 미확인은 회색 글자로 쓴다.
 * title 에 원값을 넣어 반올림 전 값을 확인하게 한다.
 */
export function Val({ raw, kind = 'krw', signed = false, pnl = false, unit, className }: {
  raw: unknown; kind?: ValueKind; signed?: boolean; pnl?: boolean; unit?: string; className?: string;
}) {
  const n = num(raw);
  if (!n.ok) return <Unknown n={n} />;
  const tone = pnl ? toneOf(n) : 'plain';
  const u = unit ?? (kind === 'krw' ? '원' : '');
  return (
    <span title={`원값: ${rawText(raw)}`} className={cx('whitespace-nowrap tabular-nums', TONE_TEXT[tone], className)}>
      {formatValue(kind, n.v, signed || pnl)}{u && <span className="ml-0.5 text-[0.85em] font-normal text-slate-500 dark:text-slate-400">{u}</span>}
    </span>
  );
}

/** 시각 — KST 표기, 원천 의미를 title 로. 해석 불가면 미확인. */
export function Time({ raw, meaning, empty }: { raw: unknown; meaning?: string; empty?: string }) {
  const s = fmtKstFull(raw);
  if (!s) {
    if (raw === null && empty) return <span className="text-slate-500 dark:text-slate-400">{empty}</span>;
    return <Unknown n={num(raw)} label={raw === null || raw === undefined ? '기록 없음' : '시각 해석 불가'} />;
  }
  return <time title={`${meaning ? meaning + ' · ' : ''}원값 ${rawText(raw)}`} className="tabular-nums">{s} <span className="text-[0.85em] text-slate-500">KST</span></time>;
}

// ── 레이아웃 ──────────────────────────────────────────────────────────────────

export function Panel({ title, aside, children, className, id }: {
  title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; id?: string;
}) {
  return (
    <section id={id} aria-label={typeof title === 'string' ? title : undefined}
      className={cx('rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900/60', className)}>
      {(title || aside) && (
        <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-slate-200 px-4 py-2.5 dark:border-slate-800">
          {title && <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-100">{title}</h2>}
          {aside && <div className="text-xs text-slate-500 dark:text-slate-400">{aside}</div>}
        </header>
      )}
      <div className="px-4 py-3">{children}</div>
    </section>
  );
}

/** 핵심 요약 한 칸 — 값 아래에 정의/원천을 한 줄로. */
export function Metric({ label, value, sub, note }: { label: string; value: ReactNode; sub?: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0 bg-white px-3 py-2.5 sm:px-4 sm:py-3 dark:bg-slate-900">
      <div className="text-xs text-slate-500 dark:text-slate-400">{label}</div>
      <div className="mt-1 truncate text-lg font-semibold text-slate-900 dark:text-slate-50">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-600 dark:text-slate-300">{sub}</div>}
      {/* 정의·원천 열 이름은 접어 두고 MetricRow 의 '값 정의 보기'로 펼친다(모든 화면 폭) — 값을 먼저 읽게 한다 */}
      {note && <div className="mt-1 hidden text-[11px] leading-snug text-slate-500 group-data-[notes=on]:block dark:text-slate-500">{note}</div>}
    </div>
  );
}

export function MetricRow({ children }: { children: ReactNode }) {
  const [notes, setNotes] = useState(false);
  return (
    <div className="group" data-notes={notes ? 'on' : 'off'}>
      {/* 칸 사이 1px 간격에 바탕색을 비춰 구분선으로 쓴다(칸 수 4 고정). 모바일 2열, 태블릿 2열, 데스크톱 4열. */}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 lg:grid-cols-4 dark:border-slate-800 dark:bg-slate-800">
        {children}
      </div>
      <button type="button" aria-expanded={notes} onClick={() => setNotes(v => !v)}
        className="mt-1 rounded text-xs text-slate-500 underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-sky-500">
        {notes ? '값 정의 접기' : '값 정의 보기'}
      </button>
    </div>
  );
}

/** 정의 목록 — 설정·상세 값. */
export function KV({ rows }: { rows: { k: ReactNode; v: ReactNode; hint?: ReactNode }[] }) {
  return (
    <dl className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[minmax(7rem,40%)_1fr] gap-3 py-1.5">
          <dt className="text-slate-500 dark:text-slate-400">{r.k}</dt>
          <dd className="min-w-0 break-words text-slate-800 dark:text-slate-100">
            {r.v}
            {r.hint && <div className="text-[11px] text-slate-500">{r.hint}</div>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Notice({ tone = 'warn', children }: { tone?: BadgeTone; children: ReactNode }) {
  const bar: Record<BadgeTone, string> = {
    neutral: 'border-l-slate-400', info: 'border-l-sky-500', ok: 'border-l-emerald-500',
    warn: 'border-l-amber-500', danger: 'border-l-rose-500',
  };
  return (
    <div role={tone === 'danger' ? 'alert' : undefined}
      className={cx('rounded-r border border-l-4 border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200', bar[tone])}>
      {children}
    </div>
  );
}

// ── 조회 상태 ─────────────────────────────────────────────────────────────────

/**
 * 조회 상태 한 줄. ok+stale 이면 '마지막 성공 자료' 경고, error 면 실패(원문 없음), loading 이면 불러오는 중.
 * 정상 응답일 때는 아무것도 그리지 않는다(갱신 시각은 상단 헤더가 담당).
 */
export function QueryState<T>({ d, what, now }: { d: Detail<T>; what: string; now: number }) {
  if (d.state === 'loading') return <p role="status" className="text-sm text-slate-500">{what} 불러오는 중…</p>;
  if (d.state === 'idle') return null;
  if (d.state === 'error') {
    return <Notice tone="danger"><b>{what} 조회 실패</b> — {describeFailure(d.failure)}. 값을 0 이나 빈 목록으로 대신하지 않습니다.</Notice>;
  }
  if (d.stale) {
    const why = d.stale.reason === 'refetch-failed' ? `갱신 실패(${describeFailure(d.stale.failure)})` : '갱신 지연';
    return (
      <Notice tone="warn">
        <b>{what}: 오래된 자료</b> — {why}. 아래 값은 {fmtAgo(now - d.updatedAt)} 마지막 성공 응답입니다.
      </Notice>
    );
  }
  return null;
}

/** 자료가 있을 때만 children 을, 아니면 상태 줄을. */
export function WithData<T>({ d, what, now, children }: {
  d: Detail<T>; what: string; now: number; children: (data: T) => ReactNode;
}) {
  return (
    <>
      <QueryState d={d} what={what} now={now} />
      {d.state === 'ok' && children(d.data)}
    </>
  );
}

// ── 탭 ────────────────────────────────────────────────────────────────────────

/** WAI-ARIA 탭 — 좌우 화살표/Home/End 로 이동. 탭 변경은 화면 상태만 바꾼다(요청·쓰기 없음). */
export function Tabs<K extends string>({ tabs, active, onChange, label }: {
  tabs: { key: K; label: string; count?: ReactNode }[]; active: K; onChange: (k: K) => void; label: string;
}) {
  const base = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent, i: number) => {
    let j = i;
    if (e.key === 'ArrowRight') j = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') j = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = tabs.length - 1;
    else return;
    e.preventDefault();
    onChange(tabs[j].key);
    refs.current[j]?.focus();
  };
  return (
    <div role="tablist" aria-label={label}
      className="-mx-1 flex gap-1 overflow-x-auto border-b border-slate-200 px-1 dark:border-slate-800">
      {tabs.map((t, i) => {
        const sel = t.key === active;
        return (
          <button key={t.key} ref={el => { refs.current[i] = el; }} type="button" role="tab"
            id={`${base}-tab-${t.key}`} aria-controls={`tabpanel-${t.key}`} aria-selected={sel} tabIndex={sel ? 0 : -1}
            onClick={() => onChange(t.key)} onKeyDown={e => onKey(e, i)}
            className={cx(
              '-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-sky-500 rounded-t',
              sel ? 'border-slate-900 font-semibold text-slate-900 dark:border-slate-100 dark:text-slate-50'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200',
            )}>
            {t.label}{t.count !== undefined && <span className="ml-1 text-xs tabular-nums text-slate-500">{t.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

export function TabPanel({ k, active, children }: { k: string; active: string; children: ReactNode }) {
  if (k !== active) return null;
  return <div role="tabpanel" id={`tabpanel-${k}`} tabIndex={0} className="space-y-4 outline-none">{children}</div>;
}

// ── 표 (모바일은 행 카드) ─────────────────────────────────────────────────────

export type Col<R> = { key: string; head: ReactNode; cell: (r: R) => ReactNode; align?: 'right'; mobileHide?: boolean; className?: string };

/**
 * 데스크톱(md+)은 표, 모바일은 행마다 '라벨: 값' 목록. 같은 열 정의를 쓴다.
 * empty 는 **정상 응답의 빈 목록**일 때만 호출부가 넘긴다.
 */
export function DataTable<R>({ rows, cols, rowKey, empty, caption }: {
  rows: R[]; cols: Col<R>[]; rowKey: (r: R) => string; empty: ReactNode; caption: string;
}) {
  if (rows.length === 0) return <p className="py-3 text-sm text-slate-500 dark:text-slate-400">{empty}</p>;
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-slate-200 text-left text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
              {cols.map(c => <th key={c.key} scope="col" className={cx('whitespace-nowrap px-2 py-1.5 font-medium', c.align === 'right' && 'text-right')}>{c.head}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {rows.map(r => (
              <tr key={rowKey(r)} className="align-top text-slate-800 dark:text-slate-200">
                {cols.map(c => <td key={c.key} className={cx('px-2 py-2', c.align === 'right' && 'text-right tabular-nums', c.className)}>{c.cell(r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-slate-100 md:hidden dark:divide-slate-800" aria-label={caption}>
        {rows.map(r => (
          <li key={rowKey(r)} className="py-2.5">
            <dl className="grid grid-cols-[6.5rem_1fr] gap-x-3 gap-y-1 text-sm">
              {cols.filter(c => !c.mobileHide).map(c => (
                <div key={c.key} className="contents">
                  <dt className="text-xs leading-5 text-slate-500 dark:text-slate-400">{c.head}</dt>
                  <dd className="min-w-0 break-words text-slate-800 dark:text-slate-200">{c.cell(r)}</dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>
    </>
  );
}

// ── 상단 헤더 ─────────────────────────────────────────────────────────────────

export function HeaderFacts({ items }: { items: { k: string; v: ReactNode }[] }) {
  return (
    <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs">
      {items.map(i => (
        <div key={i.k} className="flex gap-1.5">
          <dt className="text-slate-500 dark:text-slate-400">{i.k}</dt>
          <dd className="text-slate-800 dark:text-slate-200">{i.v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** 상단 갱신 상태 — 마지막 성공 시각과 실패/지연. */
export function RefreshState<T>({ d, now }: { d: Detail<T>; now: number }) {
  if (d.state !== 'ok') return <span className="text-slate-500">—</span>;
  const at = fmtKstFull(d.updatedAt)?.slice(11);
  if (d.stale) return <Badge tone="warn" title={`마지막 성공 ${at} KST`}>갱신 {d.stale.reason === 'refetch-failed' ? '실패' : '지연'} · {fmtAgo(now - d.updatedAt)} 자료</Badge>;
  return <span className="tabular-nums" title="화면이 마지막으로 성공 응답을 받은 시각(브라우저 기준)">{at} KST 수신</span>;
}

// ── 운영 제어 ─────────────────────────────────────────────────────────────────

/** 기존 쓰기 동작을 조회 정보와 분리된 영역에 둔다. 확인창에 유형#ID·영향을 적는다. */
export function ControlButton({ label, pendingLabel, confirmText, onConfirm, pending, danger }: {
  label: string; pendingLabel: string; confirmText: string; onConfirm: () => void; pending: boolean; danger?: boolean;
}) {
  return (
    <button type="button" disabled={pending}
      onClick={() => { if (window.confirm(confirmText)) onConfirm(); }}
      className={cx(
        'rounded border px-3 py-1.5 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-sky-500 disabled:opacity-50',
        danger ? 'border-rose-400 text-rose-700 hover:bg-rose-50 dark:border-rose-700 dark:text-rose-300 dark:hover:bg-rose-950'
          : 'border-slate-300 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800',
      )}>
      {pending ? pendingLabel : label}
    </button>
  );
}

export function RawJson({ value, summary }: { value: unknown; summary: string }) {
  return (
    <details className="text-xs">
      <summary className="cursor-pointer select-none text-slate-500 hover:text-slate-800 dark:hover:text-slate-200">{summary}</summary>
      <pre className="mt-2 max-h-72 overflow-auto rounded bg-slate-100 p-2 text-[11px] text-slate-700 dark:bg-slate-950 dark:text-slate-300">{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
