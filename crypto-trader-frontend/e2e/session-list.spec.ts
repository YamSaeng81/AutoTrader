import { test, expect, type Page, type Request } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * FE03 목록 정리 — LIVE·DYNAMIC 세션 목록 실제 렌더링(Next dev + Chromium + MSW 합성 시나리오).
 * 시나리오: src/mocks/sessionListScenarios.ts (localStorage 'e2e:session-list'). 값은 시험 대역이다.
 * 모든 시험에서 확인: /api/proxy 요청은 GET 만 · 전부 MSW 응답 · localhost:3100 밖 요청 0건.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-list');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');

type Seen = { method: string; url: string; sw: boolean | null; status: number | null };
type Scenario = 'normal' | 'empty' | 'missing' | 'error' | 'stale' | 'lifecycle';

async function open(page: Page, url: string, scenario: Scenario, theme: 'dark' | 'light' = 'dark') {
  const seen: Seen[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => { const s = pending.get(res.request()); if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); } });
  await page.addInitScript(([t, sc]) => { localStorage.setItem('theme', t); localStorage.setItem('e2e:session-list', sc); }, [theme, scenario] as const);
  await page.goto(url);
  return {
    async verify(label: string) {
      await page.waitForTimeout(300);
      const proxy = seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy'));
      const external = seen.filter(s => { const u = new URL(s.url); return u.hostname !== 'localhost' || u.port !== '3100'; });
      fs.appendFileSync(LOG, JSON.stringify({ label, proxy: proxy.map(p => `${p.method} ${new URL(p.url).pathname}${new URL(p.url).search} sw=${p.sw} ${p.status}`), external: external.map(e => e.url) }) + '\n');
      expect(external, '외부 요청 0건').toEqual([]);
      expect(proxy.filter(p => p.method !== 'GET'), '쓰기 요청 0건').toEqual([]);
      const answered = proxy.filter(p => p.status !== null);
      expect(answered.length).toBeGreaterThan(0);
      expect(answered.filter(p => p.sw !== true), '모든 조회는 MSW 응답').toEqual([]);
    },
  };
}

const shot = (page: Page, name: string) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
const rows = (page: Page) => page.getByRole('table').locator('tbody tr');
const filterBtn = (page: Page, name: string) => page.getByRole('group', { name: '상태 필터' }).getByRole('button', { name: new RegExp(`^${name} `) });

test.describe('LIVE 목록', () => {
  test('정상 — 기본 운영 중, 필터·검색·정렬, 상세 갔다 와도 상태 유지, 쓰기 0', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading', 'normal');
    await expect(rows(page)).toHaveCount(2);                                    // 기본: 운용 중(9202·9203)
    await expect(filterBtn(page, '운용 중')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByText('2 / 5')).toBeVisible();                        // 서버 요약
    await expect(page.locator('[title="원값: -61.196"]').first()).toBeVisible();
    await expect(page.getByText(/전역 WS 끊김/)).toBeVisible();
    await expect(page.getByText(/세션별 구독·시세 정상의 근거가 아님/)).toBeHidden(); // 정의는 접혀 있음
    await shot(page, 'list-live-normal-desktop-dark');

    await filterBtn(page, '전체').click();
    await expect(rows(page)).toHaveCount(5);
    await expect(page.getByRole('table').getByText('비상 정지')).toBeVisible();
    await page.getByRole('searchbox').fill('rsi');
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).first()).toContainText('LIVE #9203');
    await page.getByRole('searchbox').fill('#920');
    await expect(rows(page)).toHaveCount(4);                                     // 9201~9204 (9214 제외)
    await page.getByLabel('정렬').selectOption('id-asc');
    await expect(rows(page).first()).toContainText('LIVE #9201');

    // 정지 버튼 → 확인창(대상 유형#ID) 취소 → 쓰기 0
    page.once('dialog', d => { expect(d.message()).toContain('LIVE #9202'); expect(d.message()).toContain('시장가 청산'); d.dismiss(); });
    await page.getByRole('group', { name: 'LIVE #9202 제어' }).getByRole('button', { name: '정지', exact: true }).click();

    // 상세 이동 → 목록 링크로 복귀 → 필터·검색·정렬 유지
    await page.getByRole('table').getByRole('link', { name: 'LIVE #9202' }).click();
    await expect(page.getByRole('heading', { name: 'LIVE #9202' })).toBeVisible();
    await page.getByRole('link', { name: /실전 매매 목록/ }).click();
    await expect(page.getByRole('searchbox')).toHaveValue('#920');
    await expect(filterBtn(page, '전체')).toHaveAttribute('aria-pressed', 'true');
    await expect(rows(page).first()).toContainText('LIVE #9201');
    // 브라우저 뒤로가기도 같은 상태
    await page.getByRole('table').getByRole('link', { name: 'LIVE #9204' }).click();
    await expect(page.getByRole('heading', { name: 'LIVE #9204' })).toBeVisible();
    await page.goBack();
    await expect(page.getByRole('searchbox')).toHaveValue('#920');
    await expect(rows(page)).toHaveCount(4);
    await s.verify('list-live-normal');
  });

  test('정상 — 밝은 테마·모바일 390 카드', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading', 'normal', 'light');
    await expect(rows(page)).toHaveCount(2);
    await expect(page.locator('html')).not.toHaveClass(/dark/);
    await shot(page, 'list-live-normal-desktop-light');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await expect(page.getByRole('list', { name: 'LIVE 세션' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await shot(page, 'list-live-normal-mobile-light');
    await s.verify('list-live-light-mobile');
  });

  test('빈 목록 — 정상 응답 0개', async ({ page }) => {
    const s = await open(page, '/trading', 'empty');
    await expect(page.getByText('정상 응답 — 등록된 세션 0개.')).toBeVisible();
    await expect(page.getByText('0 / 0')).toBeVisible();
    await s.verify('list-live-empty');
  });

  test('누락·불명 — 모드 미확인을 REAL 로, 불명 상태를 정지로 접지 않음', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading', 'missing');
    await filterBtn(page, '전체').click();
    await expect(rows(page)).toHaveCount(3);
    const r9205 = rows(page).filter({ hasText: 'LIVE #9205' });
    await expect(r9205.getByText('자금 모드 미확인', { exact: true })).toBeVisible();
    await expect(r9205.getByText('REAL 실자금', { exact: true })).toHaveCount(0);
    await expect(r9205.getByText('값 오류')).toBeVisible();                    // availableKrw 'NaN'
    await expect(r9205.getByText(/장부 기준 미확인/)).toBeVisible();          // totalAssetKrw null
    const r9215 = rows(page).filter({ hasText: 'LIVE #9215' });
    await expect(r9215.getByText('상태 불명: HALTED')).toBeVisible();
    await expect(r9215.getByText('상태 불명 — 제어 없음')).toBeVisible();
    // 자금 모드 미확인 + 정지 → 삭제 비활성(PAPER 로 바꾸지 않음)
    await expect(r9205.getByRole('button', { name: '삭제' })).toBeDisabled();
    await expect(r9205.getByText('삭제 불가 — 자금 모드 미확인(실자금일 수 있음)')).toBeVisible();
    await expect(filterBtn(page, '상태 불명')).toContainText('1');
    await expect(filterBtn(page, '종료 이력')).toContainText('1');            // 9205 만, HALTED 는 종료로 세지 않음
    await expect(page.getByText('미확인').first()).toBeVisible();              // 서버 totalPnl null
    await shot(page, 'list-live-missing-unknown');
    await s.verify('list-live-missing');
  });

  test('조회 실패 — success=false 를 0개로 바꾸지 않고 원문 미노출', async ({ page }) => {
    const s = await open(page, '/trading', 'error');
    await expect(page.getByText(/LIVE 세션 목록 조회 실패/)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('조회 실패').first()).toBeVisible({ timeout: 15_000 });
    const html = await page.content();
    expect(html).not.toContain('SECRET-e2e');
    expect(html).not.toContain('relation "position"');
    expect(html).not.toContain('세션 0개');
    await shot(page, 'list-live-error');
    await s.verify('list-live-error');
  });

  test('오래된 자료 — 첫 성공 뒤 503 이면 마지막 자료와 경고', async ({ page }) => {
    const s = await open(page, '/trading', 'stale');
    await expect(rows(page)).toHaveCount(2);
    await expect(page.getByText(/LIVE 세션 목록: 오래된 자료/)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/마지막 확인 기준/).first()).toBeVisible();
    await expect(rows(page)).toHaveCount(2);
    await shot(page, 'list-live-stale');
    await s.verify('list-live-stale');
  });
});

test.describe('DYNAMIC 목록', () => {
  test('정상 — 기본 운용 중, 시작 전 탭, 단계·모드 배지, 검색, 상세 복귀 유지, 쓰기 0', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/dynamic', 'normal');
    await expect(rows(page)).toHaveCount(2);                                    // 기본 운용 중: 9301·9302
    await expect(rows(page).filter({ hasText: 'DYNAMIC #9302' }).getByText('보유 감시 단계')).toBeVisible();
    await expect(rows(page).filter({ hasText: 'DYNAMIC #9302' }).getByText(/현재 필드 SOL/)).toBeVisible();
    await filterBtn(page, '시작 전').click();
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).filter({ hasText: 'DYNAMIC #9308' }).getByText('PAPER 모의')).toBeVisible();
    await expect(rows(page).filter({ hasText: 'DYNAMIC #9308' }).getByText('목록 미수신')).toBeVisible();
    await shot(page, 'list-dyn-normal-desktop-dark');

    // 시작 확인창(REAL 아님 = PAPER) 취소 → 쓰기 0
    page.once('dialog', d => { expect(d.message()).toContain('DYNAMIC #9308'); d.dismiss(); });
    await page.getByRole('group', { name: 'DYNAMIC #9308 제어' }).getByRole('button', { name: '시작' }).click();

    await filterBtn(page, '전체').click();
    await expect(rows(page)).toHaveCount(4);
    await page.getByRole('searchbox').fill('composite');
    await expect(rows(page)).toHaveCount(1);
    await page.getByRole('table').getByRole('link', { name: 'DYNAMIC #9304' }).click();
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9304' })).toBeVisible();
    await page.goBack();
    await expect(page.getByRole('searchbox')).toHaveValue('composite');
    await expect(filterBtn(page, '전체')).toHaveAttribute('aria-pressed', 'true');
    await expect(rows(page)).toHaveCount(1);
    await s.verify('list-dyn-normal');
  });

  test('정상 — 밝은 테마·모바일 390 카드', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const s = await open(page, '/trading/dynamic', 'normal', 'light');
    await expect(page.getByRole('list', { name: 'DYNAMIC 세션' })).toBeVisible();
    await expect(page.getByRole('list', { name: 'DYNAMIC 세션' }).getByRole('listitem')).toHaveCount(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await shot(page, 'list-dyn-normal-mobile-light');
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.waitForTimeout(300);
    await shot(page, 'list-dyn-normal-desktop-light');
    await s.verify('list-dyn-light-mobile');
  });

  test('누락·불명 — 모드 미확인·상태/단계 불명·감시목록 형식 오류', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/dynamic', 'missing');
    await filterBtn(page, '전체').click();
    await expect(rows(page)).toHaveCount(3);
    const r9305 = rows(page).filter({ hasText: 'DYNAMIC #9305' });
    await expect(r9305.getByText('자금 모드 미확인')).toBeVisible();
    await expect(r9305.getByText('상태 불명: PAUSED')).toBeVisible();
    await expect(r9305.getByText(/목록 형식 오류/)).toBeVisible();
    const r9316 = rows(page).filter({ hasText: 'DYNAMIC #9316' });
    await expect(r9316.getByText('단계 불명')).toBeVisible();
    await expect(r9316.getByText('미확인').first()).toBeVisible();             // availableKrw 누락
    await expect(page.getByText('1개', { exact: true }).first()).toBeVisible(); // 자금 모드 미확인 1개
    await shot(page, 'list-dyn-missing-unknown');
    await s.verify('list-dyn-missing');
  });

  test('조회 실패·빈 목록', async ({ page }) => {
    const s = await open(page, '/trading/dynamic', 'error');
    await expect(page.getByText(/DYNAMIC 세션 목록 조회 실패/)).toBeVisible({ timeout: 15_000 });
    const html = await page.content();
    expect(html).not.toContain('SECRET-e2e');
    expect(html).not.toContain('세션 0개');
    await shot(page, 'list-dyn-error');
    await s.verify('list-dyn-error');
  });

  test('빈 목록 — 정상 응답 0개', async ({ page }) => {
    const s = await open(page, '/trading/dynamic', 'empty');
    await expect(page.getByText('정상 응답 — 등록된 세션 0개.')).toBeVisible();
    await s.verify('list-dyn-empty');
  });

  test('오래된 자료', async ({ page }) => {
    const s = await open(page, '/trading/dynamic', 'stale');
    await expect(rows(page)).toHaveCount(2);
    await expect(page.getByText(/DYNAMIC 세션 목록: 오래된 자료/)).toBeVisible({ timeout: 20_000 });
    await expect(rows(page)).toHaveCount(2);
    await shot(page, 'list-dyn-stale');
    await s.verify('list-dyn-stale');
  });
});

test.describe('종료 세션 분리(운용 중 / 시작 전 / 종료 이력)', () => {
  test('LIVE — 기본은 운용 중만, 종료 이력에 정지·비상정지·삭제됨, 불명은 따로 경고, 과거 상세 유지, 쓰기 0', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading', 'lifecycle');
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).first()).toContainText('LIVE #9202');
    await expect(filterBtn(page, '운용 중')).toHaveAttribute('aria-pressed', 'true');
    await expect(filterBtn(page, '시작 전')).toContainText('1');
    await expect(filterBtn(page, '종료 이력')).toContainText('3');
    await expect(filterBtn(page, '상태 불명')).toContainText('1');
    await expect(filterBtn(page, '전체')).toContainText('6');
    await expect(page.getByRole('status').filter({ hasText: '상태 불명 1개' })).toBeVisible();
    await shot(page, 'lifecycle-live-default');

    await filterBtn(page, '시작 전').click();
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).first()).toContainText('LIVE #9201');

    await filterBtn(page, '종료 이력').click();
    await expect(rows(page)).toHaveCount(3);
    const deleted = rows(page).filter({ hasText: 'LIVE #9206' });
    await expect(deleted.getByText('삭제됨(기록 보존)').first()).toBeVisible();
    await expect(deleted.getByText('삭제됨(기록 보존) — 제어 없음')).toBeVisible();
    await expect(deleted.getByRole('button')).toHaveCount(0);
    await expect(rows(page).filter({ hasText: 'LIVE #9215' })).toHaveCount(0);  // 불명은 종료 이력에 넣지 않음
    await expect(page.getByText(/종료 이력 — 정지·비상 정지·삭제됨/)).toBeVisible();
    await shot(page, 'lifecycle-live-ended');

    // 삭제 보호: REAL 삭제 버튼은 비활성 + 이유 표시(서버도 거절). 재시작 등 다른 제어는 그대로.
    const ctl9204 = page.getByRole('group', { name: 'LIVE #9204 제어' });
    await expect(ctl9204.getByRole('button', { name: '삭제' })).toBeDisabled();
    await expect(ctl9204.getByText('삭제 불가 — REAL 실자금 세션은 원장 보존 대상')).toBeVisible();
    await expect(ctl9204.getByRole('button', { name: '재시작' })).toBeEnabled();
    await expect(deleted.getByText(/청산·잔고 대조 완료를 뜻하지 않음/)).toBeVisible();

    // 과거 상세: 행 링크(삭제됨 포함) → 복귀 시 종료 이력 유지
    await page.getByRole('table').getByRole('link', { name: 'LIVE #9206' }).click();
    await expect(page.getByRole('heading', { name: 'LIVE #9206' })).toBeVisible();
    await page.goBack();
    await expect(filterBtn(page, '종료 이력')).toHaveAttribute('aria-pressed', 'true');
    // 번호로 상세 열기(잘못된 값은 버튼 비활성)
    const box = page.getByLabel('번호로 상세');
    await box.fill('abc');
    await expect(page.getByRole('button', { name: '열기' })).toBeDisabled();
    await box.fill('#9204');
    await page.getByRole('button', { name: '열기' }).click();
    await expect(page.getByRole('heading', { name: 'LIVE #9204' })).toBeVisible();
    await s.verify('lifecycle-live');
  });

  test('DYNAMIC — 기본 운용 중, 종료 이력 2건, 번호로 과거 상세(서버 목록에서 빠진 삭제 세션용)', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/dynamic', 'lifecycle');
    await expect(rows(page)).toHaveCount(1);
    await expect(page.getByRole('status').filter({ hasText: '상태 불명' })).toHaveCount(0);
    await filterBtn(page, '종료 이력').click();
    await expect(rows(page)).toHaveCount(2);
    await expect(page.getByText(/서버 목록 응답에서 빠지므로 번호로 엽니다/)).toBeVisible();
    await expect(page.getByRole('group', { name: 'DYNAMIC #9304 제어' }).getByRole('button', { name: '삭제' })).toBeDisabled();
    // 확인된 PAPER(시작 전 9308)는 삭제 버튼 사용 가능 — 확인창 취소로 쓰기 0
    await filterBtn(page, '시작 전').click();
    page.once('dialog', d => { expect(d.message()).toContain('DYNAMIC #9308'); expect(d.message()).toContain('서버가 거절'); d.dismiss(); });
    await page.getByRole('group', { name: 'DYNAMIC #9308 제어' }).getByRole('button', { name: '삭제' }).click();
    await filterBtn(page, '종료 이력').click();
    await shot(page, 'lifecycle-dyn-ended');
    await page.getByLabel('번호로 상세').fill('9304');
    await page.getByRole('button', { name: '열기' }).click();
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9304' })).toBeVisible();
    await s.verify('lifecycle-dyn');
  });

  test('이전 저장 필터 이전 — active→운용 중, stopped→종료 이력', async ({ page }) => {
    await page.addInitScript(() => {
      if (sessionStorage.getItem('e2e:seeded')) return;
      sessionStorage.setItem('e2e:seeded', '1');
      sessionStorage.setItem('session-list:DYNAMIC', JSON.stringify({ filter: 'active', q: '', sort: 'id-desc' }));
      sessionStorage.setItem('session-list:LIVE', JSON.stringify({ filter: 'stopped', q: '', sort: 'id-desc' }));
    });
    const s = await open(page, '/trading/dynamic', 'lifecycle');
    await expect(filterBtn(page, '운용 중')).toHaveAttribute('aria-pressed', 'true');
    await expect(rows(page)).toHaveCount(1);
    await page.goto('/trading');
    await expect(filterBtn(page, '종료 이력')).toHaveAttribute('aria-pressed', 'true');
    await expect(rows(page)).toHaveCount(3);
    await s.verify('lifecycle-legacy-filter');
  });
});
