// 공용 한국식 수익률·손익 색상(+ 빨강, - 파랑, 0 중립/다크 흰색) 회귀 시험
import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
    formatSignedKrw, formatSignedPct, pnlBadgeClass, pnlKpiTone, pnlSign, pnlTextClass, signedPrefix,
} from '../src/lib/pnlColor.ts';

test('pnlSign 은 양수·음수·0·미확인을 엄격히 구분하고 표시 자리수 반올림 0도 중립 처리한다', () => {
    assert.equal(pnlSign(0.01), 'pos');
    assert.equal(pnlSign('12.5'), 'pos');
    assert.equal(pnlSign(-0.01), 'neg');
    assert.equal(pnlSign('-5'), 'neg');
    assert.equal(pnlSign(0), 'zero');
    assert.equal(pnlSign(-0), 'zero');
    assert.equal(pnlSign('0'), 'zero');
    assert.equal(pnlSign(0.001, 2), 'zero');
    assert.equal(pnlSign(-0.001, 2), 'zero');
    assert.equal(pnlSign(0.1, 0), 'zero');
    assert.equal(pnlSign(-0.1, 0), 'zero');
    for (const v of [null, undefined, '', Number.NaN, Number.POSITIVE_INFINITY]) {
        assert.equal(pnlSign(v), 'unknown');
    }
});

test('pnlTextClass·pnlBadgeClass·pnlKpiTone 은 + 빨강, - 파랑, 0(반올림 0 포함) 다크 흰색을 반환한다', () => {
    assert.match(pnlTextClass(1), /#f04452/);
    assert.match(pnlTextClass(-1), /#3182f6/);
    assert.match(pnlTextClass(0), /dark:text-white/);
    assert.match(pnlTextClass(0.001, 2), /dark:text-white/);
    assert.doesNotMatch(pnlTextClass(0), /#f04452|#3182f6|red|rose|emerald|green/);
    assert.match(pnlBadgeClass(0), /dark:text-white/);
    assert.match(pnlBadgeClass(0.001, 2), /dark:text-white/);
    assert.equal(pnlKpiTone(10), 'positive');
    assert.equal(pnlKpiTone(-10), 'negative');
    assert.equal(pnlKpiTone(0), 'neutral');
    assert.equal(pnlKpiTone(0.1, 0), 'neutral');
    assert.equal(pnlKpiTone(null), 'neutral');
});

test('signedPrefix·formatSignedPct·formatSignedKrw 는 0 및 반올림 0에 + 부호를 붙이지 않는다', () => {
    assert.equal(signedPrefix(1), '+');
    assert.equal(signedPrefix(0), '');
    assert.equal(signedPrefix(0.1, 0), '');
    assert.equal(signedPrefix(-1), '');
    assert.equal(formatSignedPct(0), '0.00%');
    assert.equal(formatSignedPct(-0), '0.00%');
    assert.equal(formatSignedPct(0.001), '0.00%');
    assert.equal(formatSignedPct(-0.001), '0.00%');
    assert.equal(formatSignedPct(2.345), '+2.35%');
    assert.equal(formatSignedPct(-1.2), '-1.20%');
    assert.equal(formatSignedKrw(0), '0원');
    assert.equal(formatSignedKrw(0.1), '0원');
    assert.equal(formatSignedKrw(-0.1), '0원');
    assert.equal(formatSignedKrw(1500), '+1,500원');
    assert.equal(formatSignedKrw(-1500), '-1,500원');
});
