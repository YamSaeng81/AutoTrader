import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { constantTimeEqual, validateProxyPath } from '../src/lib/proxyGuard.ts';

test('validateProxyPath allows valid /api/v1/* paths and re-encodes ?/# to prevent query injection', () => {
    assert.equal(validateProxyPath(['api', 'v1', 'trading', 'status']), '/api/v1/trading/status');
    assert.equal(validateProxyPath(['api', 'v1', 'admin', 'health-check', 'data-quality']), '/api/v1/admin/health-check/data-quality');
    assert.equal(validateProxyPath(['api', 'v1', 'backtest', '123']), '/api/v1/backtest/123');
    assert.equal(validateProxyPath(['api', 'v1', 'trading', 'id?admin=1#frag']), '/api/v1/trading/id%3Fadmin%3D1%23frag');
});

test('validateProxyPath blocks actuator, traversal, encoded traversal, and malformed segments', () => {
    for (const bad of [
        null,
        undefined,
        [],
        ['api', 'v1'],
        ['actuator', 'prometheus'],
        ['actuator', 'env'],
        ['api', 'v2', 'trading'],
        ['api', 'v1', '..', '..', 'actuator', 'env'],
        ['api', 'v1', '.', 'trading'],
        ['api', 'v1', '%2e%2e', 'actuator', 'health'],
        ['api', 'v1', 'a%2fb'],
        ['api', 'v1', 'a\\b'],
        ['api', 'v1', ''],
        ['api', 'v1', 'evil@host'],
        ['api', 'v1', '%E0%A4%A'],
    ]) {
        assert.equal(validateProxyPath(bad), null, `should block: ${JSON.stringify(bad)}`);
    }
});

test('constantTimeEqual compares strings safely including length mismatch and empties', () => {
    assert.equal(constantTimeEqual('secret-token-123', 'secret-token-123'), true);
    assert.equal(constantTimeEqual('secret-token-123', 'secret-token-124'), false);
    assert.equal(constantTimeEqual('short', 'much-longer-secret'), false);
    assert.equal(constantTimeEqual('', ''), false);
    assert.equal(constantTimeEqual('', 'non-empty'), false);
});

test('proxy route strips cookie/authorization/set-cookie and enforces manual redirect + path guard', async () => {
    const source = await readFile(new URL('../src/app/api/proxy/[...path]/route.ts', import.meta.url), 'utf8');
    assert.ok(source.includes('validateProxyPath(pathSegments)'));
    assert.ok(source.includes("headers.delete('cookie')"));
    assert.ok(source.includes("headers.delete('authorization')"));
    assert.ok(source.includes("responseHeaders.delete('set-cookie')"));
    assert.ok(source.includes("responseHeaders.delete('location')"));
    assert.ok(source.includes("redirect: 'manual'"));
});

test('login route uses timingSafeEqual, checks AUTH_SECRET, handles malformed JSON as 400, and rate limits', async () => {
    const source = await readFile(new URL('../src/app/api/auth/login/route.ts', import.meta.url), 'utf8');
    assert.ok(source.includes('timingSafeEqual'));
    assert.ok(source.includes('status: 503'));
    assert.ok(source.includes('status: 429'));
    assert.ok(source.includes('status: 400'));
});
