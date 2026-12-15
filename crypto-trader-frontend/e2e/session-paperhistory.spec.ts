import { test, expect, type Page, type Request, type Locator } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * 모의 이력 화면 가독성(2026-12-01) — 1280px 표·375px 카드 × 밝은/어두운 테마 (Next dev + Chromium + MSW 합성).
 * 시나리오: src/mocks/paperHistoryScenarios.ts (localStorage 'e2e:paper-history'='on'). 값은 시험 대역이며 522·550·587 도 합성이다.
 * 모든 시험에서 확인: /api/proxy 요청은 GET 만 · 전부 MSW 응답 · localhost:3100 밖 요청 0건.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-paperhistory');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');
type Seen = { method: string; url: string; sw: boolean | null; status: number | null };

async function open(page: Page, theme: 'light' | 'dark', width: number) {
  const seen: Seen[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => { const s = pending.get(res.request()); if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); } });
  await page.addInitScript((t) => { localStorage.setItem('theme', t); localStorage.setItem('e2e:paper-history', 'on'); }, theme);
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/paper-trading/history');
  await expect(page.getByRole('heading', { name: '모의투자 이력' })).toBeVisible();
  if (theme === 'dark') await expect(page.locator('html')).toHaveClass(/dark/);
  else await expect(page.locator('html')).not.toHaveClass(/dark/);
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

/** 보이는 요소 중 글자가 잘린(scrollWidth > clientWidth) 것의 텍스트 목록 */
async function clipped(scope: Locator): Promise<string[]> {
  return scope.evaluate((root) => {
    const out: string[] = [];
    root.querySelectorAll<HTMLElement>('span, td, th, a, button, dd, dt, div').forEach(el => {
      if (!el.offsetParent || el.children.length > 3) return;
      if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX !== 'auto') out.push((el.textContent ?? '').trim().slice(0, 40));
    });
    return out;
  });
}

/** 공통 값 표시 규칙 — 표·카드 어느 쪽이든 같아야 한다 */
async function commonValueRules(scope: Locator, row: (id: number) => Locator) {
  // 수익률 미확인(null) → '평가 불가', 0% 로 바꾸지 않는다. 0 은 그대로 +0.00%.
  await expect(row(9704).getByText('평가 불가', { exact: true })).toBeVisible();
  await expect(row(9704)).not.toContainText('0.00%');
  await expect(row(588)).toContainText('+0.00%');
  // 청산 대기 — 평가 불가 + 마지막 기록(현재 평가 아님)
  await expect(row(9703)).toContainText('평가 불가 — 청산 대기');
  await expect(row(9703)).toContainText('마지막 기록 998,765(현재 평가 아님)');
  // 손실·자리수
  await expect(row(9702)).toContainText('-12.68%');
  await expect(row(9702)).toContainText('873,210');
  // 실행 중은 종료일 대신 '진행 중', 날짜 미기록은 '-'
  await expect(row(9701)).toContainText('진행 중');
  await expect(row(9701).getByText('실행 중', { exact: true })).toBeVisible();
  await expect(row(588).getByText('정지', { exact: true })).toBeVisible();   // 검토 F2: STOPPED 는 '정지'
  // 일반 행의 삭제 비활성 사유와 상세 접근 유지
  for (const [id, re] of [[9701, /실행 중인 세션/]] as const) {
    await expect(row(id).getByLabel(`세션 #${id} 선택`)).toBeDisabled();
    const b = row(id).getByRole('button', { name: `세션 #${id} 삭제 불가` });
    await expect(b).toBeDisabled();
    await expect(b).toHaveAttribute('title', re);
    await expect(row(id)).toContainText('삭제 불가');
  }
  for (const id of [522, 550, 587]) await expect(row(id)).toHaveCount(0);
  for (const id of [521, 588]) {
    await expect(row(id).getByLabel(`세션 #${id} 선택`)).toBeEnabled();
    await expect(row(id).getByRole('button', { name: `세션 #${id} 삭제`, exact: true })).toBeVisible();
    await expect(row(id).getByText('보존 대상', { exact: true })).toHaveCount(0);
  }
  for (const id of [9701, 521, 588]) {
    await expect(row(id).getByRole('link', { name: /상세/ })).toHaveAttribute('href', `/paper-trading/${id}`);
  }
  expect(await clipped(scope), '잘린 글자 없음').toEqual([]);
}

for (const theme of ['light', 'dark'] as const) {
  test(`1280px ${theme} — 표: 상태·날짜·제어가 잘리지 않고 가로 스크롤 없음`, async ({ page }) => {
    const s = await open(page, theme, 1280);
    const t = page.getByTestId('paper-history-table');
    await expect(t).toBeVisible();
    await expect(page.getByTestId('paper-history-cards')).toBeHidden();
    const row = (id: number) => t.locator('tbody tr').filter({ has: page.getByLabel(`세션 #${id} 선택`, { exact: true }) });
    await commonValueRules(t, row);
    // 표 안에서 가로 스크롤이 생기지 않는다
    const sc = t.locator('div.overflow-x-auto');
    const [sw, cw] = await sc.evaluate(e => [e.scrollWidth, e.clientWidth]);
    expect(sw, `표 가로 넘침 ${sw}>${cw}`).toBeLessThanOrEqual(cw);
    // 날짜·시각은 한 줄씩(줄 안에서 줄바꿈 없음)
    const dateLine = row(588).locator('td').nth(5).locator('> div').first();
    expect(await dateLine.evaluate(e => e.getBoundingClientRect().height)).toBeLessThan(24);
    // 전체 선택은 삭제 요청 대상만(9702·9704·588·521 = 4, 청산 대기 9703 제외 — 검토 F1)
    await t.locator('thead input[type="checkbox"]').check();
    await expect(page.getByRole('button', { name: '선택 삭제 (4)' })).toBeVisible();
    await page.screenshot({ path: path.join(OUT, `paperhistory-1280-${theme}.png`), fullPage: true });
    await s.verify(`paperhistory-1280-${theme}`);
  });

  test(`375px ${theme} — 카드: 페이지 가로 넘침 없음`, async ({ page }) => {
    const s = await open(page, theme, 375);
    const c = page.getByTestId('paper-history-cards');
    await expect(c).toBeVisible();
    await expect(page.getByTestId('paper-history-table')).toBeHidden();
    const row = (id: number) => c.getByRole('article', { name: `세션 #${id}`, exact: true });
    await commonValueRules(c, row);
    const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    expect(sw, `페이지 가로 넘침 ${sw}>${cw}`).toBeLessThanOrEqual(cw);
    await c.getByLabel('삭제 요청 대상 전체 선택').check();
    await expect(page.getByRole('button', { name: '선택 삭제 (4)' })).toBeVisible();
    await expect(row(9703).getByLabel('세션 #9703 선택')).not.toBeChecked();
    await expect(page.getByText(/보호 세션 #522~587/)).toBeVisible();
    await expect(page.getByTestId('paper-history-summary')).toContainText('열람 가능 6개 세션');
    for (const id of [522, 550, 587]) {
      await expect(page.locator(`[data-session-id="${id}"], a[href="/paper-trading/${id}"]`)).toHaveCount(0);
    }
    await page.screenshot({ path: path.join(OUT, `paperhistory-375-${theme}.png`), fullPage: true });
    for (const id of [9701, 9703, 588]) await row(id).screenshot({ path: path.join(OUT, `paperhistory-375-${theme}-card-${id}.png`) });
    await s.verify(`paperhistory-375-${theme}`);
  });
}
