import { test, expect, type Page, type Request } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * 감시 임대 상태 표시(backend 48f44109 GET /api/v1/trading/supervision-lease) — 모의 GET 만.
 * Next dev + Chromium + MSW 합성 시나리오(src/mocks/sessionDetailScenarios.ts 의 LEASE). 값은 시험 대역이다.
 *
 * 모든 시험에서 확인: ① /api/proxy 요청은 GET 만(임대 부여·시작·정지 POST 0) ② 전부 MSW 응답 ③ 외부 요청 0
 *                     ④ 오류 원문 미노출 ⑤ 임대 갱신 경로(/renew) 요청 0.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-lease');
fs.mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, 'requests.jsonl');
const LEAK = 'api_token=SECRET-e2e';

type Seen = { method: string; url: string; sw: boolean | null; status: number | null };

async function open(page: Page, url: string, opts: { theme?: 'dark' | 'light' } = {}) {
  const seen: Seen[] = [];
  const pending = new Map<Request, Seen>();
  page.on('request', r => { const s = { method: r.method(), url: r.url(), sw: null, status: null }; seen.push(s); pending.set(r, s); });
  page.on('response', res => {
    const s = pending.get(res.request());
    if (s) { s.sw = res.fromServiceWorker(); s.status = res.status(); }
  });
  await page.addInitScript(t => localStorage.setItem('theme', t), opts.theme ?? 'dark');
  await page.goto(url);
  return {
    async verify(label: string) {
      await page.waitForTimeout(300);
      const proxy = seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy'));
      const external = seen.filter(s => { const u = new URL(s.url); return u.hostname !== 'localhost' || u.port !== '3100'; });
      fs.appendFileSync(LOG, JSON.stringify({ label, proxy: proxy.map(p => `${p.method} ${new URL(p.url).pathname} sw=${p.sw} ${p.status}`), external: external.map(e => e.url) }) + '\n');
      expect(external, '외부 요청 0건').toEqual([]);
      expect(proxy.filter(p => p.method !== 'GET'), '쓰기 요청 0건(임대 부여·시작·정지 없음)').toEqual([]);
      expect(proxy.filter(p => new URL(p.url).pathname.endsWith('/supervision-lease/renew')), '임대 갱신 경로 0건').toEqual([]);
      expect(proxy.filter(p => new URL(p.url).pathname === '/api/proxy/api/v1/trading/supervision-lease').length, '임대 GET 조회').toBeGreaterThan(0);
      const answered = proxy.filter(p => p.status !== null);
      expect(answered.filter(p => p.sw !== true), '모든 조회는 MSW 응답').toEqual([]);
      expect(await page.content(), '오류 원문 미노출').not.toContain(LEAK);
    },
  };
}

const lease = (page: Page) => page.getByRole('region', { name: '감시 임대 상태' });
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
async function expectState(page: Page, state: string, label: RegExp) {
  await expect(lease(page)).toHaveAttribute('data-lease-state', state, { timeout: 15_000 });
  await expect(lease(page).getByText(label)).toBeVisible();
}
async function expectNot(page: Page, ...labels: RegExp[]) {
  for (const l of labels) await expect(lease(page).getByText(l)).toHaveCount(0);
}

test.describe('감시 임대 — 대상 DYNAMIC 회원', () => {
  test('무임대(부여 기록 없음) — 실행 중이어도 신규 매수 차단, 시작/정지 버튼은 기존 그대로', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const s = await open(page, '/trading/dynamic/9350');
    await expectState(page, 'blocked', /실행 중 · 임대 없음\/만료 — 신규 매수 차단/);
    await expect(lease(page).getByText(/현재 기동에서 부여 기록 없음/)).toBeVisible();
    await expect(lease(page).getByText(/매도·보호 청산·정지는 임대와 무관/)).toBeVisible();
    const ctl = page.getByRole('group', { name: '운영 제어' });
    await expect(ctl.getByRole('button', { name: '정지', exact: true })).toBeVisible();
    await expect(ctl.getByRole('button', { name: '비상정지' })).toBeVisible();
    await expect(ctl.getByRole('button', { name: /시작|임대/ })).toHaveCount(0);       // 임대 부여·자동 시작 버튼 없음
    await lease(page).getByText('임대 원천 값').click();
    await expect(lease(page).getByRole('definition').filter({ hasText: /^부여 기록 없음$/ })).toBeVisible();
    await shot(page, 'lease-9350-blocked');
    await s.verify('lease-9350');
  });

  test('유효 — 마지막 확인 시 유효, 보장 아님 문구, 남은 시간은 조회 시점 값(화면이 줄이지 않음)', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const s = await open(page, '/trading/dynamic/9351');
    await expectState(page, 'valid', /실행 중 · 마지막 확인 시 임대 유효/);
    await expect(lease(page).getByText(/매수 신호·누적 한도·기타 승인을 보장하지 않습니다/)).toBeVisible();
    await lease(page).getByText('임대 원천 값').click();
    const remain = lease(page).getByRole('definition').filter({ hasText: /^\d+초/ });
    await expect(remain).toHaveText(/^80초/);
    await page.waitForTimeout(6_000);                                                  // 다음 화면 시계 틱(5초) 뒤에도
    await expect(remain).toHaveText(/^80초/);                                          // 카운트다운·연장 없음
    await expect(lease(page).getByRole('definition').filter({ hasText: /^42회$/ })).toBeVisible();
    await shot(page, 'lease-9351-valid');
    await s.verify('lease-9351');
  });

  test('만료 + 최근 갱신 실패 — 차단, 실패 횟수·코드 표시', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9352');
    await expectState(page, 'blocked', /임대 없음\/만료 — 신규 매수 차단/);
    await expect(lease(page).getByText(/부여 기록 17회 있으나 현재 유효하지 않음/)).toBeVisible();
    await expect(lease(page).getByText(/최근 연속 실패 3회 · SUPERVISION_LEASE_NOT_QUIET/)).toBeVisible();
    await s.verify('lease-9352');
  });

  test('관측 뒤 조회 시점 남은 시간이 지나면 유효로 계속 보이지 않음(현재 미확인)', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9357');
    await expect(lease(page)).toHaveAttribute('data-lease-state', /valid|unknown/, { timeout: 15_000 });
    await expect(lease(page)).toHaveAttribute('data-lease-state', 'unknown', { timeout: 9_000 });
    await expect(lease(page).getByText(/마지막 확인 시 임대 유효 — 현재 미확인/)).toBeVisible();
    await s.verify('lease-9357');
  });

  test('첫 조회 뒤 갱신 실패 — 오래된 자료, 마지막 성공 값은 현재 값으로 표시하지 않음', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9358');
    await expectState(page, 'valid', /마지막 확인 시 임대 유효/);
    await expect(lease(page)).toHaveAttribute('data-lease-state', 'unknown', { timeout: 30_000 });
    await expect(lease(page).getByText(/감시 임대 오래된 자료 — 현재 미확인/)).toBeVisible();
    await expect(lease(page).getByText(/HTTP 503/)).toBeVisible();
    await expect(lease(page).getByText(/마지막 성공 응답 — 현재 값 아님/)).toBeVisible();
    await s.verify('lease-9358');
  });
});

test.describe('감시 임대 — 설정·조회 실패 경계', () => {
  test('부분/무효 설정 — 모든 REAL 신규 매수 차단(회원 판정 전)', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9353');
    await expectState(page, 'config-invalid', /감시 임대 설정 무효 — 모든 REAL 신규 매수 차단/);
    await expect(lease(page).getByText(/review-pin 형식 오류/).first()).toBeVisible();
    await s.verify('lease-9353');
  });

  test('503 — 조회 실패, 허용·차단·비활성으로 바꾸지 않음', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9354');
    await expectState(page, 'unknown', /감시 임대 조회 실패 — 현재 미확인/);
    await expect(lease(page).getByText(/HTTP 503/)).toBeVisible();
    await expectNot(page, /신규 매수 차단/, /임대 유효/, /비활성/, /대상 아님/);
    await shot(page, 'lease-9354-503');
    await s.verify('lease-9354');
  });

  test('구판 404 — 조회 실패(추정하지 않음)', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9355');
    await expectState(page, 'unknown', /감시 임대 조회 실패 — 현재 미확인/);
    await expect(lease(page).getByText(/HTTP 404.*이전 배포일 수 있으나 추정하지 않습니다/)).toBeVisible();
    await expectNot(page, /비활성/, /임대 유효/);
    await s.verify('lease-9355');
  });

  test('형식 오류(valid 문자열) — 형식 불일치로 미확인', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9356');
    await expectState(page, 'unknown', /감시 임대 조회 실패 — 현재 미확인/);
    await expect(lease(page).getByText(/응답 형식 불일치/)).toBeVisible();
    await expectNot(page, /임대 유효/);
    await s.verify('lease-9356');
  });

  test('비활성 설정(기본) — 기존 동작 표시', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9301');
    await expectState(page, 'disabled', /감시 임대 관문 비활성\(기존 동작\)/);
    await s.verify('lease-9301-off');
  });
});

test.describe('감시 임대 — 대상 아님', () => {
  test('PAPER — 실자금 보호 대상 아님(설정 무효여도)', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9359');
    await expectState(page, 'paper', /PAPER — 실자금 감시 임대 대상 아님/);
    await expectNot(page, /신규 매수 차단/);
    await s.verify('lease-9359-paper');
  });

  test('LIVE 비회원(#203 형) — 유효 설정에서 대상 아님', async ({ page }) => {
    const s = await open(page, '/trading/9230');
    await expectState(page, 'non-member', /감시 임대 대상 아님\(비회원\)/);
    await expect(lease(page).getByText(/LIVE #9230 는 임대 회원이 아니어서/)).toBeVisible();
    await shot(page, 'lease-live-9230-nonmember');
    await s.verify('lease-live-9230');
  });

  test('LIVE 비회원도 설정 무효면 차단', async ({ page }) => {
    const s = await open(page, '/trading/9231');
    await expectState(page, 'config-invalid', /감시 임대 설정 무효 — 모든 REAL 신규 매수 차단/);
    await s.verify('lease-live-9231');
  });

  test('자금 모드 불명 — 임대 판정 보류(허용·차단으로 단정하지 않음)', async ({ page }) => {
    const s = await open(page, '/trading/9205');
    await expectState(page, 'mode-unknown', /임대 판정 보류 — REAL\/PAPER 구분 불명/);
    await expectNot(page, /신규 매수 차단/, /임대 유효/);
    await s.verify('lease-live-9205-mode');
  });

  test('모바일 390·밝은 테마 — 가로 넘침 없음', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const s = await open(page, '/trading/dynamic/9350', { theme: 'light' });
    await expectState(page, 'blocked', /신규 매수 차단/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await shot(page, 'lease-9350-mobile-light');
    await s.verify('lease-9350-mobile');
  });
});

test.describe('감시 임대 — 서버 정의와 모순·시계 후퇴(12-02 후속)', () => {
  const cases = [
    [9360, '비활성인데 유효 대상 행'],
    [9361, '같은 대상이 유효/무효 두 번'],
    [9362, '유효 설정인데 holder 결측'],
  ] as const;
  for (const [id, what] of cases) {
    test(`${what} — 형식 실패로 현재 미확인(유효·비활성으로 고르지 않음)`, async ({ page }) => {
      const s = await open(page, `/trading/dynamic/${id}`);
      await expectState(page, 'unknown', /감시 임대 조회 실패 — 현재 미확인/);
      await expect(lease(page).getByText(/응답 형식 불일치/)).toBeVisible();
      await expectNot(page, /임대 유효/, /관문 비활성/, /신규 매수 차단/);
      await s.verify(`lease-${id}`);
    });
  }

  test('브라우저 시계 후퇴 — 유효 표시를 연장하지 않고 현재 미확인', async ({ page }) => {
    await page.clock.install({ time: new Date('2026-12-02T05:00:00Z') });
    const s = await open(page, '/trading/dynamic/9363');
    await expectState(page, 'valid', /마지막 확인 시 임대 유효/);
    await page.clock.setSystemTime(new Date('2026-12-02T04:58:00Z'));             // 벽시계만 2분 뒤로
    await expectState(page, 'unknown', /브라우저 시계 후퇴·불연속 — 현재 미확인/);
    await expectNot(page, /실행 중 · 마지막 확인 시 임대 유효$/);
    await shot(page, 'lease-9363-clock-back');
    await s.verify('lease-9363-clock-back');
  });
});
