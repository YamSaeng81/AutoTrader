import { test, expect, type Page, type Request, type Locator } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * 모의 이력 상태·삭제 요청 경계(2026-12-01 검토 review-paper-history-ui-20261201 F1~F3) — Next dev + Chromium + MSW 합성.
 * 시나리오: src/mocks/paperHistoryScenarios.ts ('e2e:paper-history'='on', 'e2e:paper-history-mode'=모드). 값은 시험 대역이다.
 * 모든 시험에서 확인: /api/proxy 요청은 GET 만(삭제 호출 0) · 전부 MSW 응답 · localhost:3100 밖 요청 0건.
 * 1280px 에서 표가 보이고 카드는 같은 DOM 에 숨어 있다 — 두 쪽의 판정 속성·체크박스·버튼 상태를 행마다 대조한다.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-paperhistory-guard');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');
type Seen = { method: string; url: string; sw: boolean | null; status: number | null };
type Dlg = { type: string; message: string };

async function open(page: Page, mode: string, opts: { width?: number; theme?: 'light' | 'dark'; expectLoaded?: boolean } = {}) {
  const { width = 1280, theme = 'light', expectLoaded = true } = opts;
  const seen: Seen[] = [];
  const dialogs: Dlg[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => { const s = pending.get(res.request()); if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); } });
  page.on('dialog', d => { dialogs.push({ type: d.type(), message: d.message() }); void d.dismiss(); });
  await page.addInitScript(([t, m]) => {
    localStorage.setItem('theme', t);
    localStorage.setItem('e2e:paper-history', 'on');
    // 시험 중 page.evaluate 로 바꾼 모드를 다시 덮지 않도록 처음 한 번만 넣는다
    if (!sessionStorage.getItem('e2e:mode-set')) { localStorage.setItem('e2e:paper-history-mode', m); sessionStorage.setItem('e2e:mode-set', '1'); }
  }, [theme, mode] as const);
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/paper-trading/history');
  await expect(page.getByRole('heading', { name: '모의투자 이력' })).toBeVisible();
  if (expectLoaded) await expect(page.locator('[data-session-id]').first()).toBeAttached();
  return {
    dialogs,
    async setMode(m: string) {
      await page.evaluate((x) => localStorage.setItem('e2e:paper-history-mode', x), m);
    },
    async refresh() {
      const before = seen.filter(s => s.method === 'GET' && s.url.endsWith('/paper-trading/sessions') && s.status !== null).length;
      await page.getByRole('button', { name: '목록 다시 조회' }).first().click();
      await expect.poll(() => seen.filter(s => s.method === 'GET' && s.url.endsWith('/paper-trading/sessions') && s.status !== null).length).toBeGreaterThan(before);
      await expect(page.getByRole('button', { name: '목록 다시 조회' }).first()).toBeEnabled();   // 재시도까지 끝남
    },
    async verify(label: string) {
      await page.waitForTimeout(300);
      const proxy = seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy'));
      const external = seen.filter(s => { const u = new URL(s.url); return u.hostname !== 'localhost' || u.port !== '3100'; });
      fs.appendFileSync(LOG, JSON.stringify({ label, proxy: proxy.map(p => `${p.method} ${new URL(p.url).pathname} sw=${p.sw} ${p.status}`), external: external.map(e => e.url), dialogs }) + '\n');
      expect(external, '외부 요청 0건').toEqual([]);
      expect(proxy.filter(p => p.method !== 'GET'), '쓰기(삭제) 요청 0건').toEqual([]);
      const answered = proxy.filter(p => p.status !== null);
      expect(answered.length).toBeGreaterThan(0);
      expect(answered.filter(p => p.sw !== true), '모든 조회는 MSW 응답').toEqual([]);
    },
  };
}

const table = (page: Page) => page.getByTestId('paper-history-table');
const cards = (page: Page) => page.getByTestId('paper-history-cards');
const tRow = (page: Page, id: number) => table(page).locator(`tr[data-session-id="${id}"]`);
const cRow = (page: Page, id: number) => cards(page).locator(`article[data-session-id="${id}"]`);

/** 표와 카드가 같은 판정·같은 컨트롤 상태인지 행마다 대조하고, 요청 가능 id 목록을 돌려준다 */
async function sameJudgement(page: Page): Promise<number[]> {
  const read = (scope: Locator, sel: string) => scope.locator(sel).evaluateAll(els => els.map(e => {
    const box = e.querySelector<HTMLInputElement>('input[type="checkbox"]');
    const del = [...e.querySelectorAll('button')].find(b => /^세션 #\d+ 삭제( 불가)?$/.test(b.getAttribute('aria-label') ?? ''));
    return {
      id: e.getAttribute('data-session-id'), lifecycle: e.getAttribute('data-lifecycle'), settlement: e.getAttribute('data-settlement'),
      requestable: e.getAttribute('data-requestable'), block: e.getAttribute('data-block'),
      boxDisabled: box?.disabled ?? null, boxChecked: box?.checked ?? null,
      del: del?.getAttribute('aria-label') ?? null, delTitle: del?.getAttribute('title') ?? null,
    };
  }));
  const t = await read(table(page), 'tbody tr[data-session-id]');
  const c = await read(cards(page), 'article[data-session-id]');
  expect(t.length).toBeGreaterThan(0);
  expect(c, '표·카드 같은 판정·같은 컨트롤 상태').toEqual(t);
  return t.filter(r => r.requestable === 'true').map(r => Number(r.id));
}

/** 1280px 표 안에 가로 스크롤이 생기지 않는다(새 배지·이유가 열을 넓히지 않음) */
async function noTableOverflow(page: Page) {
  const [sw, cw] = await table(page).locator('div.overflow-x-auto').evaluate(e => [e.scrollWidth, e.clientWidth]);
  expect(sw, `표 가로 넘침 ${sw}>${cw}`).toBeLessThanOrEqual(cw);
}

async function expectBlocked(page: Page, id: number, title: RegExp) {
  for (const row of [tRow(page, id), cRow(page, id)]) {
    await expect(row.getByLabel(`세션 #${id} 선택`)).toBeDisabled();
    const b = row.getByRole('button', { name: `세션 #${id} 삭제 불가`, includeHidden: true });
    await expect(b).toBeDisabled();
    await expect(b).toHaveAttribute('title', title);
  }
}

test('F1 — 청산 대기 9703: 정지와 별도 배지, 선택·삭제 불가, 전체 선택에서 제외(표·카드 동일)', async ({ page }) => {
  const s = await open(page, 'rows');
  await expect(tRow(page, 9703).getByText('정지', { exact: true })).toBeVisible();
  await expect(tRow(page, 9703).getByText('청산 대기 2건', { exact: true })).toBeVisible();
  await expect(tRow(page, 9703)).toContainText('삭제 불가(청산 대기)');
  await expect(tRow(page, 9703)).not.toContainText('정산 완료');
  await expectBlocked(page, 9703, /청산 대기 2건/);
  expect(await sameJudgement(page)).toEqual([9702, 9704, 588, 521]);
  await expect(page.getByText(/^정지 상태에서 청산 대기가 0건으로 확인된 세션/)).toBeVisible();
  await table(page).getByLabel('삭제 요청 대상 전체 선택').check();
  await expect(page.getByRole('button', { name: '선택 삭제 (4)' })).toBeVisible();
  await expect(tRow(page, 9703).getByLabel('세션 #9703 선택')).not.toBeChecked();
  await sameJudgement(page);
  // 요청 대상 행의 버튼은 살아 있다 — 확인창(서버 최종 검사 안내)까지만 보고 취소
  const trigger = tRow(page, 588).getByRole('button', { name: '세션 #588 삭제', exact: true });
  await trigger.click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText(/서버가 삭제 직전에 다시 검사/);
  await expect(dialog.getByRole('button', { name: '취소' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(trigger).toBeFocused();
  expect(s.dialogs).toEqual([]);
  await noTableOverflow(page);
  await page.screenshot({ path: path.join(OUT, 'guard-1280-rows.png'), fullPage: true });
  await s.verify('F1-rows');
});

test('F2 — PAUSED/UNKNOWN/null/누락은 상태 미확인: 원값, 청산 필드 누락·충돌은 미확인 — 요청 대상은 9808 하나', async ({ page }) => {
  const s = await open(page, 'status');
  const raw: [number, string][] = [[9801, 'PAUSED'], [9802, 'UNKNOWN'], [9803, 'null'], [9804, '없음']];
  for (const [id, v] of raw) {
    for (const row of [tRow(page, id), cRow(page, id)]) await expect(row).toContainText(`상태 미확인: ${v}`);
    await expect(tRow(page, id).getByText('정지', { exact: true })).toHaveCount(0);
    await expectBlocked(page, id, /상태를 확인할 수 없어/);
  }
  for (const id of [9805, 9806, 9807]) {
    await expect(tRow(page, id).getByText('정지', { exact: true })).toBeVisible();
    await expect(tRow(page, id).getByText('청산 상태 미확인', { exact: true })).toBeVisible();
    await expectBlocked(page, id, /청산 대기 여부를 확인할 수 없어/);
  }
  await expect(tRow(page, 9809).getByText('실행 중', { exact: true })).toBeVisible();
  await expect(tRow(page, 9809).getByText('청산 대기 1건', { exact: true })).toBeVisible();
  await expectBlocked(page, 9809, /실행 중인 세션/);
  await expect(tRow(page, 9808).getByLabel('세션 #9808 선택')).toBeEnabled();
  await expect(page.getByText(/정산 완료/)).toHaveCount(0);
  expect(await sameJudgement(page)).toEqual([9808]);
  await expect(page.getByTestId('paper-history-summary')).toContainText('상태 미확인 4개');
  await table(page).getByLabel('삭제 요청 대상 전체 선택').check();
  await expect(page.getByRole('button', { name: '선택 삭제 (1)' })).toBeVisible();
  await noTableOverflow(page);
  await page.screenshot({ path: path.join(OUT, 'guard-1280-status.png'), fullPage: true });
  expect(s.dialogs).toEqual([]);
  await s.verify('F2-status');
});

test('F2 대표 화면 — 390px 어둠 카드: 미확인 배지가 페이지를 넘치지 않음', async ({ page }) => {
  const s = await open(page, 'status', { width: 390, theme: 'dark' });
  await expect(cards(page)).toBeVisible();
  await expect(cRow(page, 9803)).toContainText('상태 미확인: null');
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  expect(sw, `페이지 가로 넘침 ${sw}>${cw}`).toBeLessThanOrEqual(cw);
  for (const id of [9801, 9805, 9809]) await cRow(page, id).screenshot({ path: path.join(OUT, `guard-390-dark-card-${id}.png`) });
  await s.verify('F2-status-390-dark');
});

for (const mode of ['http500', 'fail200', 'notlist', 'datanull'] as const) {
  test(`F3 — ${mode}: 조회 실패로 표시(빈 이력·0개 아님), 선택·삭제 컨트롤 없음, 원문 미표시`, async ({ page }) => {
    const s = await open(page, mode, { expectLoaded: false });
    await expect(page.getByTestId('paper-history-load-failed')).toBeVisible();
    await expect(page.getByTestId('paper-history-load-failed')).toContainText('이력이 없다는 뜻이 아닙니다');
    await expect(page.getByTestId('paper-history-summary')).toHaveText('목록 조회 실패 — 세션 수를 알 수 없습니다');
    await expect(page.getByTestId('paper-history-empty')).toHaveCount(0);
    await expect(page.getByText('열람 가능한 모의투자 이력이 없습니다.')).toHaveCount(0);
    await expect(page.getByText(/열람 가능 0개/)).toHaveCount(0);
    await expect(page.locator('input[type="checkbox"]')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /선택 삭제|세션 #\d+ 삭제/ })).toHaveCount(0);
    await expect(page.locator('body')).not.toContainText('INTERNAL_TRACE');
    await expect(page.locator('body')).not.toContainText('Exception');
    if (mode === 'http500') await page.screenshot({ path: path.join(OUT, 'guard-1280-http500.png'), fullPage: true });
    expect(s.dialogs).toEqual([]);
    await s.verify(`F3-${mode}`);
  });
}

test('F3 — 성공한 빈 배열만 확정 빈 이력·열람 가능 0개', async ({ page }) => {
  const s = await open(page, 'empty', { expectLoaded: false });
  await expect(page.getByTestId('paper-history-empty')).toBeVisible();
  await expect(page.getByTestId('paper-history-summary')).toContainText('열람 가능 0개 세션');
  await expect(page.getByTestId('paper-history-load-failed')).toHaveCount(0);
  await s.verify('F3-empty');
});

test('F3 — 정상 조회 뒤 갱신 실패: 이전 자료 경고, 선택·개별·일괄 삭제 잠금(호출 0), 성공하면 풀림', async ({ page }) => {
  const s = await open(page, 'rows');
  await tRow(page, 588).getByLabel('세션 #588 선택').check();
  await tRow(page, 9702).getByLabel('세션 #9702 선택').check();
  await expect(page.getByRole('button', { name: '선택 삭제 (2)' })).toBeEnabled();

  await s.setMode('http500');
  await s.refresh();
  await expect(page.getByTestId('paper-history-stale')).toBeVisible();
  await expect(page.getByTestId('paper-history-stale')).toContainText('이전 자료');
  await expect(page.getByTestId('paper-history-summary')).toContainText('(이전 자료)');
  await expect(page.locator('body')).not.toContainText('INTERNAL_TRACE');
  await expect(page.getByRole('button', { name: '선택 삭제 (2)' })).toBeDisabled();
  for (const scope of [table(page), cards(page)]) {
    await expect(scope.getByLabel('삭제 요청 대상 전체 선택')).toBeDisabled();
    const boxes = scope.locator('[data-session-id] input[type="checkbox"]');
    const n = await boxes.count();
    for (let i = 0; i < n; i++) await expect(boxes.nth(i)).toBeDisabled();
    await expect(scope.getByRole('button', { name: /^세션 #\d+ 삭제$/, includeHidden: true })).toHaveCount(0);
  }
  await expectBlocked(page, 588, /갱신에 실패/);
  await sameJudgement(page);   // 행 판정 자체는 이전 자료 그대로, 컨트롤은 양쪽 모두 잠김
  await page.screenshot({ path: path.join(OUT, 'guard-1280-stale.png'), fullPage: true });
  expect(s.dialogs, '잠금 중 확인창·요청 0').toEqual([]);

  await s.setMode('rows');
  await s.refresh();
  await expect(page.getByTestId('paper-history-stale')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '선택 삭제 (2)' })).toBeEnabled();
  await expect(tRow(page, 588).getByLabel('세션 #588 선택')).toBeEnabled();
  await s.verify('F3-stale');
});

test('갱신 뒤 선택한 588→청산 대기·521→실행 중: 표시 후 클릭 직전 재검사로 요청 전체 거절, 금지 행만 선택에서 뺌', async ({ page }) => {
  const s = await open(page, 'rows');
  await table(page).getByLabel('삭제 요청 대상 전체 선택').check();
  await expect(page.getByRole('button', { name: '선택 삭제 (4)' })).toBeVisible();

  await s.setMode('transition');
  await s.refresh();
  await expect(tRow(page, 588).getByText('청산 대기 1건', { exact: true })).toBeVisible();
  await expect(tRow(page, 521).getByText('실행 중', { exact: true })).toBeVisible();
  await expectBlocked(page, 588, /청산 대기 1건/);
  await expectBlocked(page, 521, /실행 중인 세션/);
  expect(await sameJudgement(page)).toEqual([9702, 9704]);
  const note = page.getByTestId('paper-history-stale-selection');
  await expect(note).toContainText('#588(청산 대기)');
  await expect(note).toContainText('#521(실행 중)');
  await noTableOverflow(page);
  await page.screenshot({ path: path.join(OUT, 'guard-1280-transition.png'), fullPage: true });

  // 일괄 삭제를 눌러도 확인창 없이 거절 안내만 — 나머지(9702·9704)만 보내지 않는다
  await page.getByRole('button', { name: '선택 삭제 (4)' }).click();
  const rejection = page.getByRole('alert').filter({ hasText: '삭제를 요청하지 않았습니다' });
  await expect(rejection).toContainText('#588(청산 대기)');
  await expect(rejection).toContainText('#521(실행 중)');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '선택 삭제 (2)' })).toBeVisible();
  await expect(note).toHaveCount(0);
  await expect(tRow(page, 588).getByLabel('세션 #588 선택')).not.toBeChecked();

  // 남은 선택으로 다시 누르면 그때 확인창(취소) — 여기까지 쓰기 요청 0
  await page.getByRole('button', { name: '선택 삭제 (2)' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('선택한 세션 2개');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(page.getByRole('button', { name: '선택 삭제 (2)' })).toBeFocused();
  expect(s.dialogs).toEqual([]);
  await s.verify('transition');
});
