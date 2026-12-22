// 모던 미니멀 리디자인(Wave 1~2) 구조·계약 회귀 시험
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');

test('MinimalLayout 공용 프리미티브 6종이 export 된다', () => {
    const src = read('src/components/ui/MinimalLayout.tsx');
    for (const name of ['SurfaceCard', 'PageHeader', 'KpiMetricCard', 'SegmentTabs', 'ExpandableRow', 'SlideModal']) {
        assert.match(src, new RegExp(`export function ${name}\\b`), `${name} export 누락`);
    }
});

test('Sidebar 상단 4탭 네비게이션과 분석·설정 허브(navGroups)가 보존된다', () => {
    const src = read('src/components/layout/Sidebar.tsx');
    assert.match(src, /export function Sidebar\b/);
    for (const label of ['홈', '실전매매', '모의투자', '분석 · 설정', 'navGroups']) {
        assert.ok(src.includes(label), `Sidebar 에 ${label} 누락`);
    }
});

test('MainContent 가 중앙 max-w-6xl 레이아웃을 사용한다', () => {
    const src = read('src/components/layout/MainContent.tsx');
    assert.ok(src.includes('max-w-6xl'), 'max-w-6xl 누락');
});

test('대시보드(page.tsx)는 Depth 1 요약 + ExpandableRow 점진적 공개 구조를 따른다', () => {
    const src = read('src/app/page.tsx');
    for (const token of ['PageHeader', 'KpiMetricCard', 'ExpandableRow', 'EntryPauseNotice', 'getDashboardSummary', '/trading/dynamic', '/paper-trading']) {
        assert.ok(src.includes(token), `대시보드에 ${token} 누락`);
    }
});

test('실전 매매 목록(trading/page.tsx)은 SlideModal 과 비상정지 확인 모달을 유지한다', () => {
    const src = read('src/app/trading/page.tsx');
    for (const token of ['PageHeader', 'SlideModal', 'showEmergencyConfirm', 'SessionListView', 'EntryPauseBanner']) {
        assert.ok(src.includes(token), `trading/page.tsx 에 ${token} 누락`);
    }
});

test('LIVE 세션 상세(trading/[sessionId]/page.tsx)는 상단 과밀 카드를 탭 내부로 분리한다', () => {
    const src = read('src/app/trading/[sessionId]/page.tsx');
    assert.match(src, /<TabPanel k="summary"[\s\S]*?<SessionEquityCurveCard/);
    assert.match(src, /<TabPanel k="decisions"[\s\S]*?<DecisionEvidenceCard detailKind="LIVE"/);
    assert.match(src, /<TabPanel k="settings"[\s\S]*?<SessionConfigSummary/);
});

test('DecisionEvidenceCard 선택 기간 버튼은 hover 시에도 대비가 깨지지 않는다', () => {
    const src = read('src/components/DecisionEvidenceCard.tsx');
    assert.ok(src.includes('const btnSelected'), 'btnSelected 상수 누락');
    assert.ok(src.includes('hover:bg-[#1b64da]'), '라이트 선택 버튼 hover 배경 누락');
    assert.ok(src.includes('days === d ? btnSelected : btn'), '선택 버튼 분기 누락');
});

test('홈·이력·손익 대시보드에 DYNAMIC 실전 세션 통합 및 공용 손익 색상 규칙이 적용된다', () => {
    const home = read('src/app/page.tsx');
    for (const token of ['useDynamicSessions', 'TrialCostCapStrip', 'getTrialCostCap', 'pnlTextClass', 'formatSignedPct']) {
        assert.ok(home.includes(token), `홈(page.tsx)에 ${token} 누락`);
    }
    const history = read('src/app/trading/history/page.tsx');
    for (const token of ['useDynamicSessions', '/trading/dynamic/', 'pnlBadgeClass', 'formatSignedPct', 'PageHeader']) {
        assert.ok(history.includes(token), `이력(trading/history/page.tsx)에 ${token} 누락`);
    }
    const perf = read('src/app/performance/page.tsx');
    for (const token of ['DynamicRealPerformanceSection', 'useDynamicSessions', '/trading/dynamic/', 'pnlTextClass']) {
        assert.ok(perf.includes(token), `손익(performance/page.tsx)에 ${token} 누락`);
    }
});
