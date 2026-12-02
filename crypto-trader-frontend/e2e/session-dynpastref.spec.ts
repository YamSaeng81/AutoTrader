import { test, expect, type Page, type Request } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * 종료된 DYNAMIC 의 과거 포지션 참조 표시(overnight-order-20261201 §3) — Next dev + Chromium + MSW 합성 GET.
 * 시나리오: src/mocks/sessionDetailScenarios.ts 9331~9340(합성 값). 운영 조회 없음.
 *
 * 모든 시험에서 확인: /api/proxy 요청은 GET 만 · 전부 MSW 응답 · localhost:3100 밖 요청 0건.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-dynpastref');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');

type Seen = { method: string; url: string; sw: boolean | null; status: number | null };

async function open(page: Page, url: string) {
  const seen: Seen[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => { const s = pending.get(res.request()); if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); } });
  await page.addInitScript(() => localStorage.setItem('theme', 'dark'));
  await page.goto(url);
  return {
    async verify(label: string) {
      await page.waitForTimeout(300);
      const proxy = seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy'));
      const external = seen.filter(s => { const u = new URL(s.url); return u.hostname !== 'localhost' || u.port !== '3100'; });
      fs.appendFileSync(LOG, JSON.stringify({ label, proxy: proxy.map(p => `${p.method} ${new URL(p.url).pathname} sw=${p.sw} ${p.status}`), external: external.map(e => e.url) }) + '\n');
      expect(external, '외부 요청 0건').toEqual([]);
      expect(proxy.filter(p => p.method !== 'GET'), '쓰기 요청 0건').toEqual([]);
      const answered = proxy.filter(p => p.status !== null);
      expect(answered.length).toBeGreaterThan(0);
      expect(answered.filter(p => p.sw !== true), '모든 조회는 MSW 응답').toEqual([]);
    },
  };
}

const shot = (page: Page, name: string) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
const PAST = /세션 응답의 포지션 #4330 는 CLOSED 상태인 마지막 포지션 참조입니다/;
const MISMATCH = /세션 응답에는 현재 포지션 #4330이 있으나 보유 이력에 OPEN\/CLOSING 이 없습니다/;

async function expectNotPast(page: Page) {
  await expect(page.getByText(PAST)).toHaveCount(0);
  await expect(page.getByText('보유 없음')).toHaveCount(0);
}

test('정상 — STOPPED + 포인터 4330 이 CLOSED 이력 행을 가리킴: 보유 없음 + 과거 참조 안내, 미확인 경고 없음', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 860 });
  const s = await open(page, '/trading/dynamic/9331');
  await expect(page.getByRole('heading', { name: 'DYNAMIC #9331' })).toBeVisible();
  await expect(page.getByText('보유 없음')).toBeVisible();
  await expect(page.getByText(/현재 0건 — 세션의 #4330 는 CLOSED 과거 포지션 참조/)).toBeVisible();
  await expect(page.getByText(PAST)).toBeVisible();
  await expect(page.getByText(MISMATCH)).toHaveCount(0);
  await expect(page.getByText('현재 미확인')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await shot(page, 'pastref-9331-mobile-dark');
  // 포지션 탭: 현재 보유 0, CLOSED 이력은 이력으로(기록 수량 그대로)
  await page.getByRole('tab', { name: /포지션·이력/ }).click();
  await expect(page.getByText('정상 응답 — 현재 보유 0건.')).toBeVisible();
  await shot(page, 'pastref-9331-positions-mobile-dark');
  await s.verify('9331');
});

test('RUNNING + 열린 참조 — 현재 보유로 표시, 과거 참조 안내 없음', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const s = await open(page, '/trading/dynamic/9332');
  await expect(page.getByRole('heading', { name: 'DYNAMIC #9332' })).toBeVisible();
  await expect(page.getByText(/^1건/).first()).toBeVisible();
  await expectNotPast(page);
  await s.verify('9332');
});

test('이력 조회 실패 — 조회 실패, 보유 0·과거 참조로 바꾸지 않음', async ({ page }) => {
  const s = await open(page, '/trading/dynamic/9333');
  await expect(page.getByText(/보유 이력 조회 실패/).first()).toBeVisible({ timeout: 15_000 });
  await expectNotPast(page);
  expect(await page.content()).not.toContain('SECRET-e2e');
  await s.verify('9333');
});

test('이력 오래됨 — 처음엔 과거 참조, 갱신 실패 뒤 현재 미확인으로 되돌림', async ({ page }) => {
  const s = await open(page, '/trading/dynamic/9334');
  await expect(page.getByText(PAST)).toBeVisible();
  await expect(page.getByText(/보유 이력: 오래된 자료/).first()).toBeVisible({ timeout: 25_000 });
  await expectNotPast(page);
  await expect(page.getByText('현재 미확인').first()).toBeVisible();
  await s.verify('9334');
});

test('세션 오래됨 — 갱신 실패 뒤 과거 참조·보유 없음을 유지하지 않음', async ({ page }) => {
  const s = await open(page, '/trading/dynamic/9338');
  await expect(page.getByText(PAST)).toBeVisible();
  await expect(page.getByText(/갱신 실패 · .*자료/).first()).toBeVisible({ timeout: 20_000 });
  await expectNotPast(page);
  await s.verify('9338');
});

for (const [sid, what] of [[9335, '없는 참조(이력에 4330 없음)'], [9336, '상태 불명 행 섞임'], [9337, '포인터 ID 불일치(4330/4331)'],
  [9340, 'currentPosition.status 가 CLOSED 아님']] as const) {
  test(`${what} — 현재 미확인 유지, 과거 참조로 바꾸지 않음`, async ({ page }) => {
    const s = await open(page, `/trading/dynamic/${sid}`);
    await expect(page.getByRole('heading', { name: `DYNAMIC #${sid}` })).toBeVisible();
    await expect(page.getByText('현재 미확인').first()).toBeVisible();
    await expectNotPast(page);
    await s.verify(String(sid));
  });
}

test('참조는 CLOSED 지만 다른 OPEN 행 잔존 — 현재 보유 1건과 정지 잔존 경고, 과거 참조로 덮지 않음', async ({ page }) => {
  const s = await open(page, '/trading/dynamic/9339');
  await expect(page.getByText(/정지 상태지만 OPEN\/CLOSING 포지션 1건이 남아 있습니다/)).toBeVisible();
  await expectNotPast(page);
  await s.verify('9339');
});
