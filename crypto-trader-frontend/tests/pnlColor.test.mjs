// 공용 한국식 수익률·손익 색상(+ 빨강, - 파랑, 0 중립/다크 흰색) 회귀 시험
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatSignedPct, pnlBadgeClass, pnlKpiTone, pnlSign, pnlTextClass, signedPrefix } from '../src/lib/pnlColor.ts';

test('pnlSign 은 양수·음수·0·미확인을 엄격히 구분한다', () => {
    assert.equal(pnlSign(0.01), 'pos');
    assert.equal(pnlSign('12.5'), 'pos');
    assert.equal(pnlSign(-0.01), 'neg');
    assert.equal(pnlSign('-5'), 'neg');
    assert.equal(pnlSign(0), 'zero');
    assert.equal(pnlSign(-0), 'zero');
    assert.equal(pnlSign('0'), 'zero');
    for (const v of [null, undefined, '', Number.NaN, Number.POSITIVE_INFINITY]) {
        assert.equal(pnlSign(v), 'unknown');
    }
});

test('pnlTextClass·pnlBadgeClass·pnlKpiTone 은 + 빨강, - 파랑, 0 다크 흰색(중립)을 반환한다', () => {
    assert.match(pnlTextClass(1), /#f04452/);
    assert.match(pnlTextClass(-1), /#3182f6/);
    assert.match(pnlTextClass(0), /dark:text-white/);
    assert.doesNotMatch(pnlTextClass(0), /#f04452|#3182f6|red|rose|emerald|green/);
    assert.match(pnlBadgeClass(0), /dark:text-white/);
    assert.equal(pnlKpiTone(10), 'positive');
    assert.equal(pnlKpiTone(-10), 'negative');
    assert.equal(pnlKpiTone(0), 'neutral');
    assert.equal(pnlKpiTone(null), 'neutral');
});

test('signedPrefix 와 formatSignedPct 는 0 에 + 부호를 붙이지 않는다', () => {
    assert.equal(signedPrefix(1), '+');
    assert.equal(signedPrefix(0), '');
    assert.equal(signedPrefix(-1), '');
    assert.equal(formatSignedPct(0), '0.00%');
    assert.equal(formatSignedPct(-0), '0.00%');
    assert.equal(formatSignedPct(2.345), '+2.35%');
    assert.equal(formatSignedPct(-1.2), '-1.20%');
});
