'use client';

/**
 * 감시 임대 상태 줄 — LIVE/DYNAMIC 상세 상단. GET /api/v1/trading/supervision-lease 만 읽는다.
 * 시작·정지 버튼 동작은 바꾸지 않고, 임대 부여·갱신 POST 나 자동 시작을 만들지 않는다.
 * 판정 규칙은 @/lib/sessionDetail/lease 에 있다.
 */
import { useEffect, useRef, useState } from 'react';
import type { SupervisionLeaseView } from '@/lib/types';
import type { Detail } from '@/lib/sessionDetail/query';
import { leaseVerdict, type LeaseSubject } from '@/lib/sessionDetail/lease';
import { fmtAgo, fmtKstFull } from '@/lib/sessionDetail/format';
import { Badge, KV, Notice, Unknown } from './ui';

type ObservedClock = { u: number | null; wall: number; monoElapsed: number | null };

/**
 * 같은 응답(updatedAt)을 처음 본 순간부터의 단조 시계(performance.now) 경과 + 그때의 수신 지연.
 * 벽시계가 뒤로 가도 이 값은 줄지 않는다. 판정은 그 응답에 대한 값일 때만 쓴다(u 대조) — 새 응답 직후 한 틱은 벽시계만 본다.
 */
function useObservedClock(updatedAt: number | null, tickMs = 1000): ObservedClock {
  const anchor = useRef<{ u: number; mono0: number; lag: number } | null>(null);
  const [c, setC] = useState<ObservedClock>({ u: null, wall: 0, monoElapsed: null });
  useEffect(() => {
    const tick = () => {
      const wall = Date.now();
      const mono = performance.now();
      if (updatedAt === null) {
        anchor.current = null;
        setC({ u: null, wall, monoElapsed: null });
        return;
      }
      if (!anchor.current || anchor.current.u !== updatedAt) anchor.current = { u: updatedAt, mono0: mono, lag: wall - updatedAt };
      setC({ u: updatedAt, wall, monoElapsed: anchor.current.lag + (mono - anchor.current.mono0) });
    };
    const first = setTimeout(tick, 0);
    const t = setInterval(tick, tickMs);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [updatedAt, tickMs]);
  return c;
}

export function SupervisionLeaseStatus({ d, now, who }: { d: Detail<SupervisionLeaseView>; now: number; who: LeaseSubject }) {
  const clock = useObservedClock(d.state === 'ok' ? d.updatedAt : null);
  const mine = d.state === 'ok' && clock.u === d.updatedAt;
  // 판정 시각: 이 응답에 맞춘 시계 틱이 있으면 그 벽시계·단조 경과, 아니면 화면 시계(벽시계만 — 음수면 미확인).
  const v = leaseVerdict(d, who, mine ? clock.wall : now, mine ? clock.monoElapsed : null);
  const at = mine ? clock.wall : now;
  const data = d.state === 'ok' ? d.data : null;
  const me = v.me ?? null;
  const observed = d.state === 'ok' ? `${fmtKstFull(d.updatedAt)?.slice(11) ?? '?'} KST 수신 · ${fmtAgo(Math.max(0, at - d.updatedAt))}` : null;
  return (
    <section aria-label="감시 임대 상태" data-lease-state={v.state} className="space-y-1">
      <Notice tone={v.tone}>
        <span className="mr-1"><Badge tone={v.tone}>감시 임대</Badge></span>
        <b>{v.label}</b> — {v.detail}
      </Notice>
      {data && who.mode !== 'PAPER' && (
        <details className="text-xs text-slate-600 dark:text-slate-300">
          <summary className="cursor-pointer select-none text-slate-500">
            임대 원천 값{v.lastSeen ? ' (마지막 성공 응답 — 현재 값 아님)' : ''}
          </summary>
          <div className="mt-2">
            <KV rows={[
              { k: '이 세션 대상', v: `${who.kind}:${who.id}` },
              { k: '관문', v: !data.enabled ? '비활성' : data.configValid ? '활성 · 설정 유효' : <>설정 무효 · {data.configProblem ?? <Unknown />}</> },
              {
                k: '이 세션 임대', v: me ? (me.valid ? <Badge tone="ok">유효</Badge> : <Badge tone="danger">없음/만료</Badge>) : data.enabled && data.configValid ? '회원 아님' : <Unknown label="판정 안 함" />,
              },
              {
                k: '조회 시점 남은 시간', v: me && me.valid ? `${Math.floor(me.remainingMillis / 1000)}초` : me ? '0초' : <Unknown label="해당 없음" />,
                hint: '서버 조회 시점 값 — 화면 시계로 늘리지 않음',
              },
              { k: '갱신 횟수', v: me ? (me.renewCount === null ? '부여 기록 없음' : `${me.renewCount}회`) : <Unknown label="해당 없음" /> },
              { k: '연속 실패', v: me ? `${me.consecutiveFailures}회${me.lastFailureCode ? ` · ${me.lastFailureCode}` : ''}` : <Unknown label="해당 없음" /> },
              { k: '임대 보유자', v: me?.leaseHolder ?? (me ? '없음' : <Unknown label="해당 없음" />), hint: data.holder ? `허용 감시자 ${data.holder}` : undefined },
              { k: '회원', v: data.targets.length > 0 ? data.targets.map(t => t.target).join(', ') : '없음' },
              { k: '제품 기동 ID', v: data.productBootId ? `${data.productBootId.slice(0, 8)}…` : <Unknown />, hint: '재기동하면 바뀌고 임대는 없음으로 시작' },
              { k: '관측', v: observed ?? <Unknown /> },
            ]} />
          </div>
        </details>
      )}
    </section>
  );
}
