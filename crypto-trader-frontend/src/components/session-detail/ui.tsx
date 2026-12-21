'use client';

/**
 * 세션 상세 공용 표시 부품 — 토스/업비트 스타일 모던 미니멀(저채도 바탕·rounded-2xl 카드·tabular 숫자 정렬).
 * 밝은/어두운 테마를 함께 지원한다.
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
  neutral: 'bg-[#f2f4f6] text-[#4e5968] border-transparent dark:bg-[#20232d] dark:text-[#b0b8c5]',
  info: 'bg-[#e8f3ff] text-[#3182f6] border-transparent dark:bg-[#4b94ff]/15 dark:text-[#7db3ff]',
  ok: 'bg-emerald-500/12 text-emerald-700 border-transparent dark:bg-emerald-500/15 dark:text-emerald-300',
  warn: 'bg-amber-500/12 text-amber-800 border-transparent dark:bg-amber-500/15 dark:text-amber-300',
  danger: 'bg-rose-500/12 text-rose-700 border-transparent dark:bg-rose-500/15 dark:text-rose-300',
};

export function Badge({ tone = 'neutral', children, title }: { tone?: BadgeTone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={cx('inline-flex items-center whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-4', BADGE[tone])}>
      {children}
    </span>
  );
}

// ── 값 표시 ───────────────────────────────────────────────────────────────────

const TONE_TEXT = {
  pos: 'text-emerald-700 dark:text-emerald-400',
  neg: 'text-rose-600 dark:text-rose-400',
  zero: 'text-[#4e5968] dark:text-[#b0b8c5]',
  unknown: 'text-[#8b95a1] dark:text-[#8b95a1]',
  plain: 'text-[#191f28] dark:text-[#f3f5f8]',
} as const;

/** 미확인/값 오류 — 0 과 시각적으로 다르게(점선 밑줄 + 글자). */
export function Unknown({ n, label }: { n?: Num; label?: string }) {
  const text = label ?? (n && !n.ok ? MISSING_LABEL[n.reason] : MISSING_LABEL.missing);
  return (
    <span title={n ? `원값: ${rawText(n.raw)}` : undefined}
      className="italic text-[#8b95a1] underline decoration-dotted underline-offset-2">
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
      {formatValue(kind, n.v, signed || pnl)}{u && <span className="ml-0.5 text-[0.85em] font-normal text-[#8b95a1]">{u}</span>}
    </span>
  );
}

/** 시각 — KST 표기, 원천 의미를 title 로. 해석 불가면 미확인. */
export function Time({ raw, meaning, empty }: { raw: unknown; meaning?: string; empty?: string }) {
  const s = fmtKstFull(raw);
  if (!s) {
    if (raw === null && empty) return <span className="text-[#8b95a1]">{empty}</span>;
    return <Unknown n={num(raw)} label={raw === null || raw === undefined ? '기록 없음' : '시각 해석 불가'} />;
  }
  return <time title={`${meaning ? meaning + ' · ' : ''}원값 ${rawText(raw)}`} className="tabular-nums">{s} <span className="text-[0.85em] text-[#8b95a1]">KST</span></time>;
}

// ── 레이아웃 ──────────────────────────────────────────────────────────────────

export function Panel({ title, aside, children, className, id }: {
  title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; id?: string;
}) {
  return (
    <section id={id} aria-label={typeof title === 'string' ? title : undefined}
      className={cx('rounded-2xl border border-[#e5e8eb]/80 bg-white shadow-[0_2px_12px_rgba(15,23,42,0.03)] dark:border-[#282c38] dark:bg-[#181a21]', className)}>
      {(title || aside) && (
        <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-[#f2f4f6] px-5 py-3.5 dark:border-[#222632]">
          {title && <h2 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">{title}</h2>}
          {aside && <div className="text-xs text-[#8b95a1]">{aside}</div>}
        </header>
      )}
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

/** 핵심 요약 한 칸 — 값 아래에 정의/원천을 한 줄로. */
export function Metric({ label, value, sub, note }: { label: string; value: ReactNode; sub?: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0 bg-white px-4 py-4 sm:px-5 dark:bg-[#181a21]">
      <div className="text-xs font-semibold text-[#8b95a1]">{label}</div>
      <div className="mt-1.5 truncate text-xl font-bold tracking-tight text-[#191f28] dark:text-[#f3f5f8]">{value}</div>
      {sub && <div className="mt-1 text-xs text-[#4e5968] dark:text-[#b0b8c5]">{sub}</div>}
      {/* 정의·원천 열 이름은 접어 두고 MetricRow 의 '값 정의 보기'로 펼친다(모든 화면 폭) — 값을 먼저 읽게 한다 */}
      {note && <div className="mt-1.5 hidden text-[11px] leading-snug text-[#8b95a1] group-data-[notes=on]:block">{note}</div>}
    </div>
  );
}

export function MetricRow({ children }: { children: ReactNode }) {
  const [notes, setNotes] = useState(false);
  return (
    <div className="group" data-notes={notes ? 'on' : 'off'}>
      {/* 칸 사이 1px 간격에 바탕색을 비춰 구분선으로 쓴다(칸 수 4 고정). 모바일 2열, 태블릿 2열, 데스크톱 4열. */}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-[#e5e8eb]/80 bg-[#e5e8eb]/80 shadow-[0_2px_12px_rgba(15,23,42,0.03)] lg:grid-cols-4 dark:border-[#282c38] dark:bg-[#282c38]">
        {children}
      </div>
      <button type="button" aria-expanded={notes} onClick={() => setNotes(v => !v)}
        className="mt-1.5 rounded text-xs font-medium text-[#8b95a1] underline-offset-2 outline-none hover:text-[#4e5968] hover:underline focus-visible:ring-2 focus-visible:ring-[#3182f6] dark:hover:text-[#b0b8c5]">
        {notes ? '값 정의 접기' : '값 정의 보기'}
      </button>
    </div>
  );
}

/** 정의 목록 — 설정·상세 값. */
export function KV({ rows }: { rows: { k: ReactNode; v: ReactNode; hint?: ReactNode }[] }) {
  return (
    <dl className="divide-y divide-[#f2f4f6] text-sm dark:divide-[#222632]">
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[minmax(7rem,40%)_1fr] gap-3 py-2.5">
          <dt className="text-[#8b95a1]">{r.k}</dt>
          <dd className="min-w-0 break-words font-medium text-[#191f28] dark:text-[#f3f5f8]">
            {r.v}
            {r.hint && <div className="mt-0.5 text-[11px] font-normal text-[#8b95a1]">{r.hint}</div>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Notice({ tone = 'warn', children }: { tone?: BadgeTone; children: ReactNode }) {
  const style: Record<BadgeTone, string> = {
    neutral: 'border-[#e5e8eb] bg-[#f9fafb] text-[#4e5968] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#b0b8c5]',
    info: 'border-[#3182f6]/25 bg-[#e8f3ff]/60 text-[#1b64da] dark:border-[#4b94ff]/30 dark:bg-[#4b94ff]/10 dark:text-[#a8ccff]',
    ok: 'border-emerald-500/25 bg-emerald-500/8 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200',
    warn: 'border-amber-500/30 bg-amber-500/8 text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200',
    danger: 'border-rose-500/30 bg-rose-500/8 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200',
  };
  return (
    <div role={tone === 'danger' ? 'alert' : undefined}
      className={cx('rounded-2xl border px-4 py-3 text-sm leading-relaxed', style[tone])}>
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
  if (d.state === 'loading') return <p role="status" className="text-sm text-[#8b95a1]">{what} 불러오는 중…</p>;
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
      className="flex gap-1 overflow-x-auto border-b border-[#e5e8eb] dark:border-[#282c38]">
      {tabs.map((t, i) => {
        const sel = t.key === active;
        return (
          <button key={t.key} ref={el => { refs.current[i] = el; }} type="button" role="tab"
            id={`${base}-tab-${t.key}`} aria-controls={`tabpanel-${t.key}`} aria-selected={sel} tabIndex={sel ? 0 : -1}
            onClick={() => onChange(t.key)} onKeyDown={e => onKey(e, i)}
            className={cx(
              '-mb-px inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 px-4 py-2.5 text-[13.5px] font-bold outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[#3182f6] cursor-pointer',
              sel ? 'border-[#3182f6] text-[#191f28] dark:border-[#4b94ff] dark:text-[#f3f5f8]'
                : 'border-transparent text-[#8b95a1] hover:text-[#4e5968] dark:hover:text-[#b0b8c5]',
            )}>
            <span>{t.label}</span>
            {t.count !== undefined && (
              <span className={cx(
                'rounded-full px-1.5 py-0.5 text-[11px] tabular-nums',
                sel
                  ? 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#4b94ff]'
                  : 'bg-[#f2f4f6] text-[#8b95a1] dark:bg-[#20232d]',
              )}>
                {t.count}
              </span>
            )}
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
  if (rows.length === 0) return <p className="py-5 text-center text-sm text-[#8b95a1]">{empty}</p>;
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-[#f2f4f6] text-left text-xs text-[#8b95a1] dark:border-[#222632]">
              {cols.map(c => <th key={c.key} scope="col" className={cx('whitespace-nowrap px-3 py-2.5 font-semibold', c.align === 'right' && 'text-right')}>{c.head}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
            {rows.map(r => (
              <tr key={rowKey(r)} className="align-top text-[#191f28] transition-colors hover:bg-[#f9fafb] dark:text-[#e5e8eb] dark:hover:bg-[#20232d]/60">
                {cols.map(c => <td key={c.key} className={cx('px-3 py-3', c.align === 'right' && 'text-right tabular-nums', c.className)}>{c.cell(r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-[#f2f4f6] md:hidden dark:divide-[#222632]" aria-label={caption}>
        {rows.map(r => (
          <li key={rowKey(r)} className="py-3">
            <dl className="grid grid-cols-[6.5rem_1fr] gap-x-3 gap-y-1.5 text-sm">
              {cols.filter(c => !c.mobileHide).map(c => (
                <div key={c.key} className="contents">
                  <dt className="text-xs leading-5 text-[#8b95a1]">{c.head}</dt>
                  <dd className="min-w-0 break-words text-[#191f28] dark:text-[#e5e8eb]">{c.cell(r)}</dd>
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
    <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 text-xs">
      {items.map(i => (
        <div key={i.k} className="flex items-center gap-1.5">
          <dt className="text-[#8b95a1]">{i.k}</dt>
          <dd className="font-medium text-[#4e5968] dark:text-[#d1d6db]">{i.v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** 상단 갱신 상태 — 마지막 성공 시각과 실패/지연. */
export function RefreshState<T>({ d, now }: { d: Detail<T>; now: number }) {
  if (d.state !== 'ok') return <span className="text-[#8b95a1]">—</span>;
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
        'rounded-xl border px-3 py-1.5 text-xs font-semibold outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[#3182f6] disabled:opacity-50 cursor-pointer',
        danger ? 'border-rose-300 bg-rose-500/8 text-rose-700 hover:bg-rose-500/15 dark:border-rose-500/40 dark:text-rose-300 dark:hover:bg-rose-500/20'
          : 'border-[#e5e8eb] bg-white text-[#4e5968] hover:bg-[#f2f4f6] dark:border-[#282c38] dark:bg-[#20232d] dark:text-[#d1d6db] dark:hover:bg-[#282c38]',
      )}>
      {pending ? pendingLabel : label}
    </button>
  );
}

export function RawJson({ value, summary }: { value: unknown; summary: string }) {
  return (
    <details className="text-xs">
      <summary className="cursor-pointer select-none font-medium text-[#8b95a1] hover:text-[#191f28] dark:hover:text-[#f3f5f8]">{summary}</summary>
      <pre className="mt-2 max-h-72 overflow-auto rounded-xl border border-[#e5e8eb] bg-[#f9fafb] p-3 text-[11px] text-[#4e5968] dark:border-[#282c38] dark:bg-[#14161c] dark:text-[#b0b8c5]">{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
