import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getDecisionTags } from '../src/lib/sessionDetail/decisionTag.ts';

const cases = [
    [['ENTRY_PAUSED', '신규 진입 일시중지', '달력월 손실'], { code: 'ENTRY_PAUSE', label: '진입 중지', tone: 'danger' }],
    [['ENTRY_FILTER_F1'], { code: 'FILTER_F1', label: '필터 F1', tone: 'warn' }],
    [['ENTRY_FILTER_F2'], { code: 'FILTER_F2', label: '필터 F2', tone: 'warn' }],
    [['ENTRY_FILTER_F3'], { code: 'FILTER_F3', label: '필터 F3', tone: 'warn' }],
    [['VOL_TARGET', 'VT(', 'scale='], { code: 'VOL_TARGET', label: '변동성타겟', tone: 'info' }],
    [['비용 상한', 'POOL_LOSS', '서킷', '최대 포지션', '잔고 부족'], { code: 'RISK_BLOCK', label: '리스크 차단', tone: 'warn' }],
];

for (const [markers, tag] of cases) {
    test(`extracts ${tag.code} markers from either reason field`, () => {
        for (const marker of markers) {
            assert.deepEqual(getDecisionTags({ reason: `판단: ${marker} 상세` }), [tag]);
            assert.deepEqual(getDecisionTags({ reason: null, blockedReason: `차단: ${marker} 상세` }), [tag]);
        }
    });
}

test('combines tags across fields without duplicates or changes to the original text', () => {
    const log = Object.freeze({
        blockedReason: '  ENTRY_PAUSED / ENTRY_FILTER_F2 / POOL_LOSS  ',
        reason: '달력월 손실; ENTRY_FILTER_F2; VT(scale=0.42) / 잔고 부족',
    });
    assert.deepEqual(getDecisionTags(log), [cases[0][1], cases[2][1], cases[4][1], cases[5][1]]);
});

test('returns no tags for ordinary or missing reasons', () => {
    assert.deepEqual(getDecisionTags({ reason: '전략 신호 대기', blockedReason: null }), []);
    assert.deepEqual(getDecisionTags({ reason: null }), []);
});
