// FD17 2차: 죽은 TEST_TIMED 실전 생성 경로 제거 + 과거 키 표시 호환 보존 회귀 시험
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');
const tradingPage = read('src/app/trading/page.tsx');
const types = read('src/lib/types.ts');

test('trading 화면에 TEST_TIMED 생성 버튼/폼/분기가 없다', () => {
    for (const s of ['TEST_TIMED', 'isTestTimed', 'TEST_TIMED_FORM', '테스트 세션']) {
        assert.ok(!tradingPage.includes(s), `${s} 가 남아 있음`);
    }
});

test('trading 화면의 일반 생성 기능은 보존된다', () => {
    for (const s of ['+ 새 세션', 'DAILY_SMA20', 'allowExperimentalLive', 'EntryFilterFields', 'VolTargetFields', 'emergencyStopAll', 'createMulti']) {
        assert.ok(tradingPage.includes(s), `${s} 가 사라짐`);
    }
});

test('types.ts 에 과거 DB 전략 키 호환 타입이 보존된다', () => {
    for (const s of ["'COMPOSITE_MTF_BTC_STRICT'", "'TEST_TIMED'", "'H4_SQUEEZE_BREAKOUT'", "'LEGACY_HIDDEN'"]) {
        assert.ok(types.includes(s), `${s} 타입이 사라짐`);
    }
});
