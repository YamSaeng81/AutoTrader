import { test, expect, type Page, type Request } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * 삭제 보호(2026-12-01) — 모의 이력·DB 초기화 화면의 비활성 표시(Next dev + Chromium + MSW 합성).
 * 시나리오: src/mocks/deleteGuardScenarios.ts (localStorage 'e2e:delete-guard'='on'). 값은 시험 대역이다.
 * 모든 시험에서 확인: /api/proxy 요청은 GET 만 · 전부 MSW 응답 · localhost:3100 밖 요청 0건.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-deleteguard');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');
type Seen = { method: string; url: string; sw: boolean | null; status: number | null };

async function open(page: Page, url: string) {
  const seen: Seen[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => { const s = pending.get(res.request()); if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); } });
  await page.addInitScript(() => { localStorage.setItem('theme', 'dark'); localStorage.setItem('e2e:delete-guard', 'on'); });
  await page.setViewportSize({ width: 1280, height: 900 });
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

test('모의 이력 — 보존 대상 522·587 선택·삭제 비활성, 경계 521·588 은 사용 가능, 전체 선택에서 제외', async ({ page }) => {
  const s = await open(page, '/paper-trading/history');
  const t = page.getByTestId('paper-history-table');   // 1280px — 표(카드는 숨김, 같은 DOM 에 있음)
  for (const id of [522, 587]) {
    await expect(t.getByLabel(`세션 #${id} 선택`)).toBeDisabled();
    await expect(t.getByRole('button', { name: `세션 #${id} 삭제 불가` })).toBeDisabled();
    await expect(t.getByRole('button', { name: `세션 #${id} 삭제 불가` })).toHaveAttribute('title', /보존 대상\(522~587\)/);
  }
  await expect(t.getByText('보존 대상', { exact: true })).toHaveCount(2);   // 522·587 행에 보이는 표시
  await expect(t.getByLabel('세션 #9601 선택')).toBeDisabled();             // 실행 중
  for (const id of [521, 588]) await expect(t.getByLabel(`세션 #${id} 선택`)).toBeEnabled();
  // 전체 선택은 보호·실행 중을 빼고 2개만
  await t.locator('thead input[type="checkbox"]').check();
  await expect(page.getByRole('button', { name: '선택 삭제 (2)' })).toBeVisible();
  await expect(t.getByLabel('세션 #522 선택')).not.toBeChecked();
  await page.screenshot({ path: path.join(OUT, 'deleteguard-paper-history.png'), fullPage: true });
  await s.verify('deleteguard-paper-history');
});

test('DB 초기화 — 실전·모의는 건수가 있어도 비활성+이유, 백테스트는 그대로', async ({ page }) => {
  const s = await open(page, '/settings/db-reset');
  await expect(page.getByRole('button', { name: '실전매매 초기화' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '모의투자 초기화' })).toBeDisabled();
  await expect(page.getByText(/실전 세션·주문·포지션은 원장 보존 대상/)).toBeVisible();
  await expect(page.getByText(/보존 대상 모의 기록\(522~587 등\)을 일괄 삭제하지 않습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '백테스트 초기화' })).toBeEnabled();
  await page.screenshot({ path: path.join(OUT, 'deleteguard-db-reset.png'), fullPage: true });
  await s.verify('deleteguard-db-reset');
});
