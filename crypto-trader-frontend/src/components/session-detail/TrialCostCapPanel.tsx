'use client';

/**
 * 등록 시험 누적 매수 원가 한도 — GET /api/v1/trading/trial-cost-cap (backend 12af16c0, 읽기 전용).
 *
 * 🔴 값은 **등록 시험 전체**의 누적 매수 원가다. 계좌 잔고·세션 가용 KRW·월 손실 한도가 아니다.
 * 🔴 사용액(bound/confirmed)은 선행 원가(prior)를 포함한다. 매도대금으로 한도가 복원되지 않는다.
 * 🔴 usage 가 있어도 blockingProblem 이 있으면 정상 사용 가능으로 표시하지 않는다. blockingProblem=null 도 '다음 매수 통과' 가 아니다.
 * 🔴 시험 회원·금액은 응답에서만 읽는다(하드코딩 없음). lastDecision 은 원천이 서버 로그뿐이라 수집하지 않는다.
 */
import type { TrialCostCapView } from '@/lib/types';
import type { Detail } from '@/lib/sessionDetail/query';
import { num, str } from '@/lib/sessionDetail/format';
import type { BadgeTone } from '@/lib/sessionDetail/model';
import { Badge, Val, Time, Unknown, Panel, KV, Notice, WithData } from './ui';

export type CapSubject = { kind: 'LIVE' | 'DYNAMIC'; id: number; mode: 'REAL' | 'PAPER' | null };

/** 이 세션 기준 한 줄 판정 — 원천 응답의 필드만 쓴다. */
export function capVerdict(c: TrialCostCapView, who: CapSubject): { tone: BadgeTone; label: string; detail: string } {
  if (!c.enabled) return { tone: 'neutral', label: '한도 비활성', detail: '설정이 비어 있어 시험 누적 한도 검사를 하지 않습니다(기존 동작).' };
  if (c.configProblem) return { tone: 'danger', label: '설정 무효 — 모든 실자금 매수 거절', detail: `${c.configProblem}. 회원·사용량을 계산하지 않습니다.` };
  if (who.mode === 'PAPER') return { tone: 'info', label: 'PAPER 세션 — 실자금 한도 판정 대상 아님', detail: '아래 값은 등록 시험 전체의 실자금 누적 값(참고)입니다.' };
  if (who.mode === null) return { tone: 'warn', label: '자금 모드 미확인 — 이 세션 판정 보류', detail: '세션 자금 모드를 몰라 회원·비회원 판정을 하지 않습니다.' };
  const me = c.members?.find(m => m.kind === who.kind && m.id === who.id) ?? null;
  // 판정 순서는 backend check 와 같다: 설정 무효 → 비회원(ALLOW 통과 / REJECT 거절) → 회원 무효 → 행 판정 불가 → 금액.
  if (!me) {
    if (c.nonMembers === 'REJECT') return { tone: 'danger', label: '비회원 · 새 실자금 매수 차단', detail: `이 세션(${who.kind} #${who.id})은 시험 회원이 아니고 nonMembers=REJECT 입니다 — 새 매수는 TRIAL_COST_CAP_NON_MEMBER 로 거절됩니다.` };
    if (c.nonMembers === 'ALLOW') return { tone: 'warn', label: '비회원 · 한도 판정 밖', detail: '이 세션은 시험 회원이 아니며 nonMembers=ALLOW — 이 한도 판정을 지나지 않습니다(다른 위험 검사는 별개).' };
    return { tone: 'warn', label: '비회원 · 처리 방식 미확인', detail: `nonMembers 값을 해석할 수 없습니다(${String(c.nonMembers)}).` };
  }
  if (c.blockingProblem) return { tone: 'danger', label: `새 매수 거절 상태 · ${c.blockingProblem}`, detail: '회원 매수 승인 전에 거절되는 사유가 있습니다. 사용액이 보여도 정상 사용 가능 상태가 아닙니다.' };
  if (!me.memberValid) return { tone: 'danger', label: '회원 무효 — 새 매수 거절', detail: (me.problems ?? []).join(', ') || '사유 코드 없음' };
  if (!c.usage) return { tone: 'danger', label: '사용액 미산출', detail: c.rowProblem ?? '사용량 없음' };
  if (c.usage.exceeded) return { tone: 'danger', label: '한도 초과(보수적 사용액 기준)', detail: '남은 보수적 한도가 음수입니다 — 새 매수는 승인되지 않습니다.' };
  return { tone: 'ok', label: '회원 · 차단 사유 없음', detail: '새 매수는 매수액×(1+수수료율) ≤ 남은 보수적 한도일 때만 승인됩니다 — 다음 매수 통과를 보장하지 않습니다.' };
}

export function TrialCostCapPanel({ d, now, who }: { d: Detail<TrialCostCapView>; now: number; who: CapSubject }) {
  return (
    <Panel title="등록 시험 누적 매수 원가 한도" aside="전체 시험 값 · 계좌 잔고·월 손실 한도 아님">
      {d.state === 'idle' && <p className="text-sm text-slate-500">아직 조회하지 않음.</p>}
      <WithData d={d} what="시험 누적 한도" now={now}>{c => <CapBody c={c} who={who} />}</WithData>
    </Panel>
  );
}

function CapBody({ c, who }: { c: TrialCostCapView; who: CapSubject }) {
  const v = capVerdict(c, who);
  const u = c.usage;
  const me = c.members?.find(m => m.kind === who.kind && m.id === who.id) ?? null;
  return (
    <div className="space-y-3">
      <Notice tone={v.tone}><b>{v.label}</b> — {v.detail}</Notice>
      {c.enabled && !c.configProblem && (
        <>
          <KV rows={[
            { k: '한도', v: <Val raw={c.capKrw} />, hint: '누적 매수대금 + 수수료 상한' },
            {
              k: '보수적 사용액', v: u ? <Val raw={u.boundKrw} /> : <Unknown label={c.rowProblem ? '행 판정 불가' : '미산출'} />,
              hint: u ? <>{u.includesPriorKrw === true ? '선행 원가 포함' : <span className="text-amber-800 dark:text-amber-300">선행 원가 포함 표시 없음 — 정의 불일치</span>} · 미확정 행은 상한으로 계산</> : undefined,
            },
            { k: '확정 원가 합', v: u ? <Val raw={u.confirmedKrw} /> : <Unknown />, hint: u?.includesPriorKrw === true ? '선행 원가 포함 · 확정 원가가 있는 행만' : undefined },
            {
              k: '남은 보수적 한도', v: u ? <Val raw={u.remainingBoundKrw} signed /> : <Unknown />,
              hint: '한도 − 보수적 사용액. 매도대금으로 복원하지 않음. 계좌 가용 KRW 아님',
            },
            { k: '선행 원가(prior)', v: <Val raw={c.priorKrw} />, hint: '앱 DB 밖 선행 원가 — 위 두 사용액에 이미 포함' },
            { k: '앱 DB 회원 행 상한', v: u ? <Val raw={u.memberRowsBoundKrw} /> : <Unknown />, hint: '선행 원가 제외' },
            {
              k: 'BUY 행', v: u ? <span className="tabular-nums">{u.rows}행 · 확정 {u.confirmedRows} · 미확정 {u.unconfirmedRows} · 무체결 입증 {u.provenZeroRows}</span> : <Unknown />,
              hint: u && num(u.unconfirmedRows).ok && u.unconfirmedRows > 0 ? <span className="text-amber-800 dark:text-amber-300">미확정 {u.unconfirmedRows}행 — 확정 원가가 아니라 상한으로 계산</span> : undefined,
            },
            { k: '이 세션', v: who.mode === 'PAPER' ? 'PAPER(대상 아님)' : me ? <>회원 {me.memberValid ? <Badge tone="ok">유효</Badge> : <Badge tone="danger">무효</Badge>}{me.problems && me.problems.length > 0 && <span className="ml-1 text-xs text-rose-700 dark:text-rose-400">{me.problems.join(', ')}</span>}</> : <>비회원 · nonMembers={str(c.nonMembers) ?? <Unknown />}</> },
            { k: '회원 목록', v: c.members && c.members.length > 0 ? c.members.map(m => `${m.kind} #${m.id}${m.memberValid ? '' : '(무효)'}`).join(', ') : <Unknown label="회원 없음/미수신" /> },
            { k: '차단 사유', v: c.blockingProblem ?? '없음', hint: c.blockingProblem ? undefined : '없음 ≠ 다음 매수 통과(금액 판정은 새 매수액에 달림)' },
            { k: '수수료율 상한', v: num(c.feeRate).ok ? `${+((num(c.feeRate) as { v: number }).v * 100).toFixed(4)}%` : <Unknown n={num(c.feeRate)} /> },
            { k: '기준 시각(epoch)', v: <Time raw={c.epoch} meaning="회원 세션은 이 시각 이후 생성이어야 함" /> },
            { k: '시험 ID', v: str(c.trialId) ?? <Unknown /> },
          ]} />
        </>
      )}
      {c.configProblem && c.configProblemDetail && (
        <details className="text-xs text-slate-500"><summary className="cursor-pointer select-none">설정 무효 상세</summary><p className="mt-1">{c.configProblemDetail}</p></details>
      )}
      <p className="text-xs text-slate-500 dark:text-slate-400">
        마지막 승인 판정: {c.lastDecision == null ? `수집 안 함(${str(c.lastDecisionSource) ?? '원천 미표시'} — 원천은 서버 로그뿐)` : '응답에 있으나 이 화면은 해석하지 않음'}
        {' · '}조회 <Time raw={c.asOf} meaning="서버 조회 시각" />{str(c.snapshot) && ` · 스냅숏 ${c.snapshot}`}
      </p>
    </div>
  );
}
