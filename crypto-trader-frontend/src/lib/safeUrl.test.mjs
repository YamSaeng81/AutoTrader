import test from 'node:test';
import assert from 'node:assert/strict';
import { safeExternalUrl } from './safeUrl.ts';

test('safeExternalUrl은 정상 http 및 https 외부 링크만 정규화해 허용한다', () => {
    assert.equal(safeExternalUrl('https://www.notion.so/page-123'), 'https://www.notion.so/page-123');
    assert.equal(safeExternalUrl('  http://example.com/news?id=1  '), 'http://example.com/news?id=1');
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
