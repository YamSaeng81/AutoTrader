import test from 'node:test';
import assert from 'node:assert/strict';
import {
    createSignedSessionToken,
    resolveSessionSigningSecret,
    SESSION_TTL_SECONDS,
    verifySignedSessionToken,
} from '../src/lib/sessionToken.ts';

test('creates and verifies HMAC-SHA256 signed session tokens without exposing secret plaintext', async () => {
    const secret = 'super-secret-signing-key-2026';
    const now = Date.UTC(2026, 11, 16, 6, 0, 0);
    const token = await createSignedSessionToken(secret, now);

    assert.ok(!token.includes(secret), '쿠키 토큰에 비밀키 원문이 포함되면 안 된다');
    assert.equal(token.split('.').length, 4);
    assert.equal(await verifySignedSessionToken(token, secret, now + 1000), true);
    assert.equal(await verifySignedSessionToken(token, secret, now + (SESSION_TTL_SECONDS - 1) * 1000), true);
});

test('rejects legacy plaintext secret cookie, wrong secret, tampered payload, and expired tokens', async () => {
    const secret = 'super-secret-signing-key-2026';
    const now = Date.UTC(2026, 11, 16, 6, 0, 0);
    const token = await createSignedSessionToken(secret, now);

    // 옛 원문 AUTH_SECRET 쿠키 거부 (회수/만료 불가 방지)
    assert.equal(await verifySignedSessionToken(secret, secret, now), false);
    // 비밀키 교체 시 즉시 무효화
    assert.equal(await verifySignedSessionToken(token, 'rotated-secret-key', now), false);
    // 만료 시각 도달 시 즉시 거부
    assert.equal(await verifySignedSessionToken(token, secret, now + SESSION_TTL_SECONDS * 1000), false);
    // 미래 만료 변조 거부
    const parts = token.split('.');
    const tamperedExp = `${parts[0]}.${Number(parts[1]) + 10}.${parts[2]}.${parts[3]}`;
    assert.equal(await verifySignedSessionToken(tamperedExp, secret, now), false);
    // 서명 변조 거부
    const tamperedSig = `${parts[0]}.${parts[1]}.${parts[2]}.${parts[3].slice(0, -2)}AA`;
    assert.equal(await verifySignedSessionToken(tamperedSig, secret, now), false);
    // 빈 값/잘못된 포맷 거부
    assert.equal(await verifySignedSessionToken('', secret, now), false);
    assert.equal(await verifySignedSessionToken('v2.123.abc.def', secret, now), false);
});

test('resolveSessionSigningSecret prefers AUTH_SESSION_KEY and falls back to AUTH_SECRET', () => {
    assert.equal(resolveSessionSigningSecret({ AUTH_SESSION_KEY: 'dedicated', AUTH_SECRET: 'fallback' }), 'dedicated');
    assert.equal(resolveSessionSigningSecret({ AUTH_SECRET: 'fallback' }), 'fallback');
    assert.equal(resolveSessionSigningSecret({ AUTH_SECRET: '   ' }), null);
    assert.equal(resolveSessionSigningSecret({}), null);
});
