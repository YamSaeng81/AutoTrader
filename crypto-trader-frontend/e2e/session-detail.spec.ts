import { test, expect, type Page, type Request } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * FE03 1차 — LIVE·DYNAMIC 상세 화면 실제 렌더링(Next dev + Chromium + MSW 합성 시나리오).
 * 시나리오: src/mocks/sessionDetailScenarios.ts (LIVE 9201~, DYNAMIC 9301~). 값은 시험 대역이다.
 *
 * 모든 시험에서 확인: ① /api/proxy 요청은 GET 만 ② 전부 MSW(service worker)가 응답 ③ localhost:3100 밖으로 나간 요청 0건.
 * 화면 사진은 OUT 폴더에 남긴다.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-detail');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');

type Seen = { method: string; url: string; sw: boolean | null; status: number | null };

async function open(page: Page, url: string, opts: { theme?: 'dark' | 'light' } = {}) {
  const seen: Seen[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => {
    const s = pending.get(res.request());
    if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); }
  });
  const theme = opts.theme ?? 'dark';
  await page.addInitScript(t => localStorage.setItem('theme', t), theme);
  await page.goto(url);
  return {
    seen,
    async verify(label: string) {
      // 응답 대기 중인 요청이 끝나도록 잠깐 기다린 뒤 판정
      await page.waitForTimeout(300);
      const proxy = seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy'));
      const external = seen.filter(s => { const u = new URL(s.url); return u.hostname !== 'localhost' || u.port !== '3100'; });
      fs.appendFileSync(LOG, JSON.stringify({ label, proxy: proxy.map(p => `${p.method} ${new URL(p.url).pathname}${new URL(p.url).search} sw=${p.sw} ${p.status}`), external: external.map(e => e.url) }) + '\n');
      expect(external, '외부 요청 0건').toEqual([]);
      expect(proxy.filter(p => p.method !== 'GET'), '쓰기 요청 0건').toEqual([]);
      const answered = proxy.filter(p => p.status !== null);
      expect(answered.length, '조회 요청이 있었다').toBeGreaterThan(0);
      expect(answered.filter(p => p.sw !== true), '모든 조회는 MSW 응답').toEqual([]);
    },
  };
}

const shot = (page: Page, name: string) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });

test.describe('LIVE 상세', () => {
  test('RUNNING/HOLD — 요약·탭·차트, 작은 비영값, 쓰기 요청 없음', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/9202');
    await expect(page.getByRole('heading', { name: 'LIVE #9202' })).toBeVisible();
    await expect(page.getByText('REAL 실자금')).toBeVisible();
    await expect(page.getByText('운영 중', { exact: true })).toBeVisible();
    // 실현 손익 0.004 — 0 으로 보이지 않는다
    await expect(page.locator('[title="원값: 0.004"]').first()).toHaveText(/\+0\.004/);
    await expect(page.getByText(/차단: TRIAL_COST_CAP/).first()).toBeHidden(); // 요약에는 최근 1건(HOLD)만
    await expect(page.getByText(/HOLD · 관망\(HOLD\)/)).toBeVisible();
    await expect(page.locator('.recharts-surface').first()).toBeVisible();
    await shot(page, 'live-9202-summary-desktop-dark');

    // 키보드 탭 이동: 요약 → 포지션·주문
    await page.getByRole('tab', { name: '요약' }).focus();
    await page.keyboard.press('ArrowRight');
    await expect(page.getByRole('tab', { name: /포지션·주문/ })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('heading', { name: '청산 이력' })).toBeVisible();
    await expect(page.getByText('과거 수량').first()).toBeVisible();
    await shot(page, 'live-9202-positions-desktop-dark');
    await page.keyboard.press('ArrowRight');
    await expect(page.getByText(/차단: TRIAL_COST_CAP/).first()).toBeVisible();
    await shot(page, 'live-9202-decisions-desktop-dark');
    await page.keyboard.press('ArrowRight');
    await expect(page.getByRole('heading', { name: /거래소 계좌 전체/ })).toBeVisible();
    await shot(page, 'live-9202-settings-desktop-dark');

    // 정지 버튼 → 확인창 취소 → 쓰기 요청 0
    page.once('dialog', d => { expect(d.message()).toContain('시장가 청산'); d.dismiss(); });
    await page.getByRole('button', { name: '정지', exact: true }).click();
    await s.verify('live-9202');
  });

  test('RUNNING/HOLD — 밝은 테마·모바일', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/9202', { theme: 'light' });
    await expect(page.getByRole('heading', { name: 'LIVE #9202' })).toBeVisible();
    await expect(page.locator('html')).not.toHaveClass(/dark/);
    await expect(page.locator('.recharts-surface').first()).toBeVisible();
    await shot(page, 'live-9202-summary-desktop-light');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await shot(page, 'live-9202-summary-mobile-light');
    await page.getByRole('tab', { name: /포지션·주문/ }).click();
    await expect(page.getByRole('list', { name: '현재 보유 포지션' })).toBeVisible(); // 모바일 행 카드
    await shot(page, 'live-9202-positions-mobile-light');
    const bodyWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(bodyWidth, '모바일 가로 넘침 없음').toBeLessThanOrEqual(390);
    await s.verify('live-9202-light-mobile');
  });

  test('모바일 어두운 테마', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const s = await open(page, '/trading/9202');
    await expect(page.getByRole('heading', { name: 'LIVE #9202' })).toBeVisible();
    await expect(page.getByText(/total_asset_krw — 앱 내부 장부값/)).toBeHidden();
    await page.getByRole('button', { name: '값 정의 보기' }).click();
    await expect(page.getByText(/total_asset_krw — 앱 내부 장부값/)).toBeVisible();
    await shot(page, 'live-9202-summary-mobile-dark');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await s.verify('live-9202-mobile-dark');
  });

  test('CREATED — 시작 전, 확정 0건', async ({ page }) => {
    const s = await open(page, '/trading/9201');
    await expect(page.getByText('대기(생성됨)')).toBeVisible();
    await expect(page.getByText('시작 전').first()).toBeVisible();
    await expect(page.getByText('보유 없음')).toBeVisible();
    await expect(page.getByText('정상 응답 — 표시할 캔들 0건.')).toBeVisible();
    await shot(page, 'live-9201-created');
    await s.verify('live-9201');
  });

  test('CLOSING·부분 체결·미확정 주문·정산 대기', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/9203');
    await expect(page.getByText(/미결 주문 2건/)).toBeVisible();
    await page.getByRole('tab', { name: /포지션·주문/ }).click();
    await expect(page.getByText('청산 진행 중').first()).toBeVisible();
    await expect(page.getByText('부분 체결').first()).toBeVisible();
    await expect(page.getByText('상태 미확정').first()).toBeVisible();
    await expect(page.getByText('정산 대기').first()).toBeVisible();
    await shot(page, 'live-9203-closing-partial');
    await s.verify('live-9203');
  });

  test('STOPPED — CLOSED 양수 과거 수량은 현재 보유로 합산하지 않음', async ({ page }) => {
    const s = await open(page, '/trading/9204');
    await expect(page.getByText('정지', { exact: true })).toBeVisible();
    await expect(page.getByText('보유 없음')).toBeVisible();
    await page.getByRole('tab', { name: /포지션·주문/ }).click();
    await expect(page.getByText('정상 응답 — 현재 보유 0건.')).toBeVisible();
    await expect(page.getByText('청산됨').first()).toBeVisible();
    await shot(page, 'live-9204-stopped');
    await s.verify('live-9204');
  });

  test('누락 숫자·불명 상태 — 0/REAL 로 채우지 않음', async ({ page }) => {
    const s = await open(page, '/trading/9205');
    await expect(page.getByText('자금 모드 미확인')).toBeVisible();
    await expect(page.getByText('값 오류').first()).toBeVisible();          // availableKrw 'NaN'
    await expect(page.getByText(/정지 상태지만 OPEN\/CLOSING 포지션 1건/)).toBeVisible();
    await expect(page.getByText(/상태를 알 수 없는 포지션 1건/)).toBeVisible();
    await expect(page.getByText(/실현 손익 값이 없는 포지션 1건/)).toBeVisible();
    // 상태 불명(HALTED) 포지션의 실현 5원은 합산하지 않고, 남은 값이 전부 누락이면 0 이 아니라 미확인
    await expect(page.getByText(/상태 불명 1건 제외/)).toBeVisible();
    await expect(page.locator('[title="원값: 5"]')).toHaveCount(0);
    await shot(page, 'live-9205-missing-unknown');
    await s.verify('live-9205');
  });

  test('조회 실패 — success=false·500·data null 을 0 건으로 바꾸지 않고 원문 미노출', async ({ page }) => {
    const s = await open(page, '/trading/9206');
    await expect(page.getByText(/포지션 조회 실패/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/주문 조회 실패/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/판단 기록 조회 실패/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/차트 조회 실패/).first()).toBeVisible({ timeout: 15_000 });
    const html = await page.content();
    expect(html).not.toContain('relation "position"');
    expect(html).not.toContain('SECRET-e2e');
    expect(html).not.toContain('보유 없음');
    await shot(page, 'live-9206-errors');
    await s.verify('live-9206');
  });

  test('세션 없음 404', async ({ page }) => {
    const s = await open(page, '/trading/9207');
    await expect(page.getByText(/LIVE #9207 세션 조회 실패/)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/HTTP 404 · NOT_FOUND/)).toBeVisible();
    await shot(page, 'live-9207-notfound');
    await s.verify('live-9207');
  });

  test('오래된 자료 — 첫 성공 뒤 갱신 실패', async ({ page }) => {
    const s = await open(page, '/trading/9208');
    await expect(page.getByRole('heading', { name: 'LIVE #9208' })).toBeVisible();
    await expect(page.getByText(/갱신 실패 · .*자료/)).toBeVisible({ timeout: 20_000 });
    await shot(page, 'live-9208-stale');
    await s.verify('live-9208');
  });

  test('RUNNING 거래 0 — 판단 기록 0건은 입력 미준비와 구분 불가로 표시', async ({ page }) => {
    const s = await open(page, '/trading/9209');
    await expect(page.getByText(/판단 기록 0건 — 입력\(캔들\) 준비 전/)).toBeVisible();
    await shot(page, 'live-9209-zero');
    await s.verify('live-9209');
  });
});

test.describe('DYNAMIC 상세', () => {
  test('무보유 SCANNING — 구독 0 은 정상 유휴', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/dynamic/9301');
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9301' })).toBeVisible();
    await expect(page.getByText('스캔 단계', { exact: true }).first()).toBeVisible();
    await expect(page.getByText(/정상 유휴이며 연결 장애가 아닙니다/)).toBeVisible();
    await expect(page.getByRole('list', { name: '감시 코인' }).getByRole('listitem')).toHaveCount(5);
    await expect(page.getByText(/공유 유니버스 사용 시/).first()).toBeVisible();
    await shot(page, 'dyn-9301-scanning-desktop-dark');
    await s.verify('dyn-9301');
  });

  test('POSITION_MONITORING — 현재 보유·청산 이력·판단 기록·설정', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/dynamic/9302');
    await expect(page.getByText('보유 감시 단계', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('SOL', { exact: true }).first()).toBeVisible();
    await shot(page, 'dyn-9302-summary-desktop-dark');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByText('미체결 정리').first()).toBeVisible();
    await expect(page.getByText('성과 제외').first()).toBeVisible();
    await shot(page, 'dyn-9302-positions-desktop-dark');
    await page.getByRole('tab', { name: '판단 기록' }).click();
    await expect(page.getByText(/주문 진행\(체결은 주문 탭 확인\)/).first()).toBeVisible();
    await shot(page, 'dyn-9302-decisions-desktop-dark');
    await page.getByRole('tab', { name: '설정·위험' }).click();
    await expect(page.getByText('감시목록 갱신 설정')).toBeVisible();
    await shot(page, 'dyn-9302-settings-desktop-dark');
    await s.verify('dyn-9302');
  });

  test('POSITION_MONITORING — 밝은 테마·모바일', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/dynamic/9302', { theme: 'light' });
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9302' })).toBeVisible();
    await shot(page, 'dyn-9302-summary-desktop-light');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await shot(page, 'dyn-9302-summary-mobile-light');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByRole('list', { name: '청산 이력' })).toBeVisible();
    await shot(page, 'dyn-9302-positions-mobile-light');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await s.verify('dyn-9302-light-mobile');
  });

  test('모바일 어두운 테마', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const s = await open(page, '/trading/dynamic/9302');
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9302' })).toBeVisible();
    await shot(page, 'dyn-9302-summary-mobile-dark');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await s.verify('dyn-9302-mobile-dark');
  });

  test('CLOSING — 청산 진행 중', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9303');
    await expect(page.getByText('청산 진행 중').first()).toBeVisible();
    await shot(page, 'dyn-9303-closing');
    await s.verify('dyn-9303');
  });

  test('STOPPED — 마지막 감시목록·CLOSED 만', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9304');
    await expect(page.getByText(/운영 중이 아닙니다/)).toBeVisible();
    await expect(page.getByText('보유 없음')).toBeVisible();
    await expect(page.getByRole('button', { name: '재시작' })).toBeVisible();
    await shot(page, 'dyn-9304-stopped');
    await s.verify('dyn-9304');
  });

  test('누락·불명 — 모드 미확인이면 로그를 조회하지 않음', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9305');
    await expect(page.getByText('자금 모드 미확인').first()).toBeVisible();
    await expect(page.getByText('상태 불명: PAUSED').first()).toBeVisible();
    await expect(page.getByText(/감시목록 원문을 해석할 수 없습니다/)).toBeVisible();
    await expect(page.getByText(/로그 구분\(DYNAMIC\/DYN_PAPER\)을 정할 수 없어 조회하지 않음/)).toBeVisible();
    expect(s.seen.some(r => r.url.includes('/logs/strategy')), '로그 조회 없음').toBe(false);
    await shot(page, 'dyn-9305-missing-unknown');
    await s.verify('dyn-9305');
  });

  test('조회 실패 — 보유 이력 실패를 유휴로 바꾸지 않음', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9306');
    await expect(page.getByText(/보유 이력 조회 실패/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/잔량·정산 여부를 확인할 수 없습니다/)).toBeVisible();
    const html = await page.content();
    expect(html).not.toContain('정상 유휴');
    expect(html).not.toContain('보유 없음');
    expect(html).not.toContain('SECRET-e2e');
    await shot(page, 'dyn-9306-errors');
    await s.verify('dyn-9306');
  });

  test('오래된 자료', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9307');
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9307' })).toBeVisible();
    await expect(page.getByText(/갱신 실패 · .*자료/)).toBeVisible({ timeout: 20_000 });
    await shot(page, 'dyn-9307-stale');
    await s.verify('dyn-9307');
  });

  test('PAPER CREATED — 감시목록 미수신은 0 종목과 다름', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9308');
    await expect(page.getByText('PAPER 모의').first()).toBeVisible();
    await expect(page.getByText(/감시목록 미수신\(값 없음\)/)).toBeVisible();
    await expect(page.getByRole('button', { name: '시작' })).toBeVisible();
    await shot(page, 'dyn-9308-paper-created');
    await s.verify('dyn-9308');
  });
});
