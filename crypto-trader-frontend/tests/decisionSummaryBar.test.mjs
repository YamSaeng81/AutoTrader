// 판단 기록 상단 1줄 요약 바(DecisionSummaryBar) 집계 로직 회귀 시험
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { formatBlockedReasonLabel } from '../src/lib/decisionEvidence.ts';

test('DecisionLog.tsx 에 summarizeDecisionLogs 와 DecisionSummaryBar 가 포함된다', () => {
    const src = readFileSync(new URL('../src/components/session-detail/DecisionLog.tsx', import.meta.url), 'utf8');
    for (const token of ['summarizeDecisionLogs', 'DecisionSummaryBar', 'formatBlockedReasonLabel', '최근 차단:']) {
        assert.ok(src.includes(token), `DecisionLog.tsx 에 ${token} 누락`);
    }
    assert.equal(formatBlockedReasonLabel('TRIAL_COST_CAP_REACHED'), '시험 비용 한도 도달');
});

test('신규 화면 2종(forward, briefing)과 네비게이션 연결이 안전 계약을 지킨다', () => {
    const fwd = readFileSync(new URL('../src/app/paper-trading/forward/page.tsx', import.meta.url), 'utf8');
    const brf = readFileSync(new URL('../src/app/admin/briefing/page.tsx', import.meta.url), 'utf8');
    const nav = readFileSync(new URL('../src/components/layout/navConfig.ts', import.meta.url), 'utf8');
    assert.ok(fwd.includes('buildForwardCohortReport'), 'forward 보드에 코호트 집계 누락');
    assert.ok(fwd.includes('#522~587'), 'forward 보드에 보호 66세션 안내 누락');
    assert.ok(brf.includes('maskProtectedTelegramLog'), 'briefing 화면에 텔레그램 보호 마스킹 누락');
    assert.doesNotMatch(brf, /\.post\(|useMutation/, 'briefing 화면은 읽기 전용이어야 함');
    assert.ok(nav.includes('/paper-trading/forward'), 'navConfig 에 /paper-trading/forward 누락');
    assert.ok(nav.includes('/admin/briefing'), 'navConfig 에 /admin/briefing 누락');
});
