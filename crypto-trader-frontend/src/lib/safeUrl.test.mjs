import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { safeExternalUrl } from './safeUrl.ts';
import { ALPHA6_H4_TREND_BADGE_LABEL, isAlpha6H4TrendSession, isFd14SelectorSession } from './paperSessionBadges.ts';

test('safeExternalUrl은 정상 http 및 https 외부 링크만 정규화해 허용한다', () => {
    assert.equal(safeExternalUrl('https://www.notion.so/page-123'), 'https://www.notion.so/page-123');
    assert.equal(safeExternalUrl('  http://example.com/news?id=1  '), 'http://example.com/news?id=1');
});

test('Alpha #6 배지는 H4 추세 확장 전략의 정상 이름을 식별한다', () => {
    assert.equal(isAlpha6H4TrendSession('H4_TREND_EXPANSION'), true);
    assert.equal(ALPHA6_H4_TREND_BADGE_LABEL, 'Alpha #6 · H4 추세 확장');
});

test('Alpha #6 전략 이름은 대소문자와 앞뒤 공백을 허용한다', () => {
    assert.equal(isAlpha6H4TrendSession('h4_trend_expansion'), true);
    assert.equal(isAlpha6H4TrendSession('  H4_Trend_Expansion\t'), true);
});

test('다른 전략과 빈 이름 및 null은 Alpha #6으로 식별하지 않는다', () => {
    for (const name of ['CMI_V2', 'H4_TREND_EXPANSION_OTHER', '', '   ', null, undefined]) {
        assert.equal(isAlpha6H4TrendSession(name), false);
    }
});

test('뉴스 소스·보고서·모의매매 페이지는 대체 문자 없이 유효한 UTF-8이다', () => {
    for (const path of ['../app/admin/news-sources/page.tsx', '../app/admin/reports/page.tsx', '../app/paper-trading/page.tsx']) {
        const bytes = readFileSync(new URL(path, import.meta.url));
        const source = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
        assert.equal(source.includes('\uFFFD'), false, path);
    }
});

test('safeExternalUrl은 javascript·data·vbscript·file 스킴과 제어문자 및 잘못된 문자열을 차단한다', () => {
    assert.equal(safeExternalUrl('javascript:alert(1)'), undefined);
    assert.equal(safeExternalUrl('JAVASCRIPT:alert(1)'), undefined);
    assert.equal(safeExternalUrl('data:text/html,<script>alert(1)</script>'), undefined);
    assert.equal(safeExternalUrl('vbscript:msgbox(1)'), undefined);
    assert.equal(safeExternalUrl('file:///etc/passwd'), undefined);
    assert.equal(safeExternalUrl('https://example.com/\nnewline'), undefined);
    assert.equal(safeExternalUrl(''), undefined);
    assert.equal(safeExternalUrl(null), undefined);
    assert.equal(safeExternalUrl(undefined), undefined);
    assert.equal(safeExternalUrl('/relative/path'), undefined);
});

test('FD14 SELECTOR_TREND_OR_CASH 세션 판별은 공백·대소문자를 정규화한다', () => {
    assert.equal(isFd14SelectorSession('SELECTOR_TREND_OR_CASH'), true);
    assert.equal(isFd14SelectorSession('selector_trend_or_cash'), true);
    assert.equal(isFd14SelectorSession('  Selector_Trend_Or_Cash\t'), true);
    for (const name of ['H4_TREND_EXPANSION', 'SELECTOR_TREND_OR_CASH_X', '', '   ', null, undefined]) {
        assert.equal(isFd14SelectorSession(name), false);
    }
});
