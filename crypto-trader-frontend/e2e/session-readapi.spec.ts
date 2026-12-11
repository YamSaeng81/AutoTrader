import { test, expect, type Page, type Request } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * 읽기 API 통합(backend 12af16c0) — 세션 주문 OrderView 표시·DYNAMIC 주문 페이지·시험 누적 한도.
 * Next dev + Chromium + MSW 합성 시나리오(src/mocks/sessionDetailScenarios.ts). 값은 시험 대역이다.
 *
 * 모든 시험에서 확인: ① /api/proxy 요청은 GET 만 ② 전부 MSW 응답 ③ localhost:3100 밖 요청 0건
 *                     ④ 지워진 원문을 다시 가져오는 전역 주문 목록/상세(/trading/orders…) 요청 0건.
 */
const OUT = process.env.SESSION_DETAIL_OUT ?? path.join(__dirname, '..', 'test-results', 'session-readapi');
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
  const proxyPaths = () => seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy')).map(s => `${new URL(s.url).pathname}${new URL(s.url).search}`);
  return {
    seen,
    proxyPaths,
    async verify(label: string) {
      await page.waitForTimeout(300);
      const proxy = seen.filter(s => new URL(s.url).pathname.startsWith('/api/proxy'));
      const external = seen.filter(s => { const u = new URL(s.url); return u.hostname !== 'localhost' || u.port !== '3100'; });
      fs.appendFileSync(LOG, JSON.stringify({ label, proxy: proxy.map(p => `${p.method} ${new URL(p.url).pathname}${new URL(p.url).search} sw=${p.sw} ${p.status}`), external: external.map(e => e.url) }) + '\n');
      expect(external, '외부 요청 0건').toEqual([]);
      expect(proxy.filter(p => p.method !== 'GET'), '쓰기 요청 0건').toEqual([]);
      expect(proxy.filter(p => /\/api\/v1\/trading\/orders(\/|$|\?)/.test(new URL(p.url).pathname)), '전역 주문 목록/상세 우회 0건').toEqual([]);
      const answered = proxy.filter(p => p.status !== null);
      expect(answered.length, '조회 요청이 있었다').toBeGreaterThan(0);
      expect(answered.filter(p => p.sw !== true), '모든 조회는 MSW 응답').toEqual([]);
      expect(await page.content(), '오류 원문 미노출').not.toContain(LEAK);
    },
  };
}

const shot = (page: Page, name: string) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
const orderTable = (page: Page) => page.getByRole('table').filter({ hasText: '거래소 제출' });
const row = (page: Page, text: string) => orderTable(page).locator('tr', { hasText: text });

test.describe('LIVE 주문 — OrderView 계약', () => {
  test('허용 필드 표시: 실패 원문 비공개·식별값 꼬리·정산 표시·정정·부분 체결·NULL/불명', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const s = await open(page, '/trading/9214');
    await page.getByRole('tab', { name: /포지션·주문/ }).click();
    await expect(page.getByText(/이 쪽 20건 \/ 전체 주문 행 25건 · 행 ≠ 체결/)).toBeVisible();

    const f1 = row(page, '계약-실패코드');
    await expect(f1.getByText('실패 코드 EXCHANGE_REJECTED')).toBeVisible();
    await expect(f1.getByText('식별값 없음')).toBeVisible();
    const f2 = row(page, '계약-원문만');
    await expect(f2.getByText('실패 원문 비공개')).toBeVisible();
    await expect(f2.getByText('제출 식별값 있음')).toBeVisible();
    await expect(f2.locator('.font-mono')).toHaveCount(0); // 짧은 식별값 — 꼬리도 없음
    await expect(row(page, '계약-정상체결').getByText('…e2e1401')).toBeVisible();
    await expect(row(page, '계약-정상체결').getByText('정산 확정', { exact: true })).toBeVisible();
    const unk = row(page, '계약-불명');
    await expect(unk.getByText('상태 미확정')).toBeVisible();
    await expect(unk.getByText('불명 근거 SUBMIT_TIMEOUT')).toBeVisible();
    const nul = row(page, '계약-NULL');
    await expect(nul.getByText('불명', { exact: true }).first()).toBeVisible();
    await expect(nul.getByText('정산 표시 미확인')).toBeVisible();
    const part = row(page, '계약-부분체결');
    await expect(part.getByText('부분 체결')).toBeVisible();
    await expect(part.getByText('일부만 체결 — 잔량 진행 중')).toBeVisible();
    await expect(part.getByText('정산 대기')).toBeVisible();
    const canc = row(page, '계약-취소일부');
    await expect(canc.getByText('취소/실패 전 일부 체결')).toBeVisible();
    await expect(canc.getByText('확정 표시 없음')).toBeVisible(); // settlementFinal=false ≠ 미정산 확정
    await expect(row(page, '계약-정정').getByText('정산 확정 · 정정 기록')).toBeVisible();
    await expect(row(page, '계약-정정').getByText('체결대금 보고·반영 차이')).toBeVisible();
    await expect(row(page, '계약-추정수수료').getByText('수수료 추정값')).toBeVisible();
    const html = await page.content();
    for (const banned of ['synthetic-', 'responseJson', 'clientOrderId', 'intentOwner']) expect(html).not.toContain(banned);
    await shot(page, 'live-9214-orders-desktop-dark');

    // 다음 쪽 — 같은 정렬의 오래된 5행, 첫 쪽 행은 남지 않는다
    await page.getByRole('button', { name: '다음' }).click();
    await expect(page.getByText('2 / 2 쪽')).toBeVisible();
    await expect(page.getByText('합성 과거 주문 16').first()).toBeVisible();
    await expect(page.getByText('계약-실패코드')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '다음' })).toBeDisabled();
    // 정렬 변경 → 첫 쪽으로
    await page.getByLabel('정렬').selectOption('createdAt,asc');
    await expect(page.getByText('1 / 2 쪽')).toBeVisible();
    await expect(orderTable(page).locator('tbody tr').first()).toContainText('합성 과거 주문 16');
    const paths = s.proxyPaths();
    expect(paths).toContain('/api/proxy/api/v1/trading/sessions/9214/orders?page=1&size=20&sort=createdAt,desc');
    expect(paths).toContain('/api/proxy/api/v1/trading/sessions/9214/orders?page=0&size=20&sort=createdAt,asc');
    await s.verify('ra-live-9214');
  });

  test('모바일 390·밝은 테마 — 가로 넘침 없음', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const s = await open(page, '/trading/9214', { theme: 'light' });
    await page.getByRole('tab', { name: /포지션·주문/ }).click();
    await expect(page.getByRole('list', { name: '주문' }).getByText('실패 원문 비공개')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await shot(page, 'live-9214-orders-mobile-light');
    await s.verify('ra-live-9214-mobile');
  });

  test('응답 범위 불일치 — 다른 세션 종류 행이 섞이면 자료로 쓰지 않음', async ({ page }) => {
    const s = await open(page, '/trading/9215');
    await page.getByRole('tab', { name: /포지션·주문/ }).click();
    await expect(page.getByText(/주문 조회 실패/).first()).toBeVisible();
    await expect(page.getByText(/응답 범위가 선택한 세션·요청과 맞지 않음 · ROW_SESSION_MISMATCH/).first()).toBeVisible();
    await expect(page.getByText('…e2e1601')).toHaveCount(0);
    await expect(page.getByText('정상 응답 — 주문 0건.')).toHaveCount(0);
    await s.verify('ra-live-9215');
  });
});

test.describe('DYNAMIC 주문 탭', () => {
  test('REAL — 범위 표시·계약 표시·다음 쪽 지연 동안 이전 쪽 행을 보이지 않음·정렬', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const s = await open(page, '/trading/dynamic/9302');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByText(/DYNAMIC #9302 · 이 쪽 20건 \/ 전체 주문 행 25건 · 행 ≠ 체결/)).toBeVisible();
    await expect(row(page, '계약-원문만').getByText('실패 원문 비공개')).toBeVisible();
    await expect(row(page, '계약-부분체결').getByText('정산 대기')).toBeVisible();
    await expect(row(page, '계약-취소일부').getByText('확정 표시 없음')).toBeVisible();
    await expect(page.getByText(/정렬 createdAt,desc/)).toBeVisible();
    await shot(page, 'dyn-9302-orders-desktop-dark');

    await page.getByRole('button', { name: '다음' }).click();
    await expect(page.getByText('주문 불러오는 중…')).toBeVisible();
    await expect(page.getByText('계약-실패코드')).toHaveCount(0);
    await expect(page.getByText('합성 과거 주문 16').first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('2 / 2 쪽')).toBeVisible();
    await page.getByLabel('정렬').selectOption('id,asc');
    await expect(page.getByText(/정렬 id,asc/)).toBeVisible();
    await expect(orderTable(page).locator('tbody tr').first()).toContainText('계약-정상체결'); // id 2401 이 가장 작다
    expect(s.proxyPaths()).toContain('/api/proxy/api/v1/dynamic-sessions/9302/orders?page=0&size=20&sort=id,asc');
    await s.verify('ra-dyn-9302');
  });

  test('세션 전환 — 늦게 오는 새 세션 응답 전까지 이전 세션 주문을 보이지 않음', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const s = await open(page, '/trading/dynamic/9302');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(row(page, '계약-정상체결')).toBeVisible();
    const pushed = await page.evaluate(() => {
      const r = (window as unknown as { next?: { router?: { push: (u: string) => void } } }).next?.router;
      if (!r) return false;
      r.push('/trading/dynamic/9301');
      return true;
    });
    test.skip(!pushed, 'Next 앱 라우터 핸들 없음 — 화면 내 전환을 재현할 수 없음');
    await expect(page.getByRole('heading', { name: 'DYNAMIC #9301' })).toBeVisible();
    const tab = page.getByRole('tab', { name: /포지션·이력/ });
    if ((await tab.getAttribute('aria-selected')) !== 'true') await tab.click();
    await expect(page.getByText('계약-정상체결')).toHaveCount(0);
    await expect(page.getByText(/DYNAMIC #9301 · 이 쪽 0건/)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('정상 응답 — 주문 0건.')).toBeVisible();
    await expect(page.getByText('계약-정상체결')).toHaveCount(0);
    await s.verify('ra-dyn-switch-9302-9301');
  });

  test('PAPER — DYN_PAPER 범위, 정상 0건', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9308');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByText(/DYN_PAPER #9308 · 이 쪽 0건/)).toBeVisible();
    await expect(page.getByText('정상 응답 — 주문 0건.')).toBeVisible();
    await s.verify('ra-dyn-9308');
  });

  test('자금 모드 미확인 — 주문을 조회하지 않음', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9305');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByText(/자금 모드 미확인 — 주문 범위\(DYNAMIC\/DYN_PAPER\)를 정할 수 없어 조회하지 않음/)).toBeVisible();
    await page.waitForTimeout(500);
    expect(s.proxyPaths().filter(p => p.includes('/dynamic-sessions/9305/orders'))).toEqual([]);
    await s.verify('ra-dyn-9305');
  });

  test('success=false — 빈 목록으로 바꾸지 않고 원문 미노출', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9306');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    const panel = page.getByRole('region', { name: '주문', exact: true });
    await expect(panel.getByText(/주문 조회 실패/)).toBeVisible();
    await expect(panel.getByText(/응답 실패 · INTERNAL_ERROR/)).toBeVisible();
    await expect(panel.getByText('정상 응답 — 주문 0건.')).toHaveCount(0);
    await shot(page, 'dyn-9306-orders-error');
    await s.verify('ra-dyn-9306');
  });

  test('응답 범위 불일치 — REAL 세션에 DYN_PAPER 봉투', async ({ page }) => {
    const s = await open(page, '/trading/dynamic/9314');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByText(/SESSION_KIND_MISMATCH/)).toBeVisible();
    await expect(page.getByText('정상 응답 — 주문 0건.')).toHaveCount(0);
    await s.verify('ra-dyn-9314');
  });

  test('오래된 자료 — 첫 성공 뒤 503 이면 마지막 행 유지 + 경고', async ({ page }) => {
    test.setTimeout(90_000);
    const s = await open(page, '/trading/dynamic/9315');
    await page.getByRole('tab', { name: /포지션·이력/ }).click();
    await expect(page.getByText('…e2e3501')).toBeVisible();
    await expect(page.getByText(/주문: 오래된 자료/)).toBeVisible({ timeout: 40_000 });
    await expect(page.getByText('…e2e3501')).toBeVisible();
    await shot(page, 'dyn-9315-orders-stale');
    await s.verify('ra-dyn-9315');
  });
});

test.describe('시험 누적 한도 — 설정·위험 탭', () => {
  test('LIVE 회원 정상 — prior 포함·미확정 행·남은 보수적 한도, 계좌 잔고와 구분', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const s = await open(page, '/trading/9202');
    expect(s.proxyPaths().filter(p => p.includes('trial-cost-cap')), '설정 탭 전에는 읽지 않음').toEqual([]);
    await page.getByRole('tab', { name: '설정·위험' }).click();
    const panel = page.getByRole('region', { name: '등록 시험 누적 매수 원가 한도' });
    await expect(panel.getByText('회원 · 차단 사유 없음')).toBeVisible();
    await expect(panel.getByText('전체 시험 값 · 계좌 잔고·월 손실 한도 아님')).toBeVisible();
    await expect(panel.locator('[title="원값: 9876.25"]')).toBeVisible();
    await expect(panel.locator('[title="원값: 21123.75"]')).toBeVisible();
    await expect(panel.locator('[title="원값: 31000"]')).toBeVisible();
    await expect(panel.getByText(/선행 원가 포함 · 미확정 행은 상한으로 계산/)).toBeVisible();
    await expect(panel.getByText(/미확정 1행 — 확정 원가가 아니라 상한으로 계산/)).toBeVisible();
    await expect(panel.getByText('LIVE #9202, DYNAMIC #9302')).toBeVisible();
    await expect(panel.getByText(/수집 안 함\(NOT_COLLECTED/)).toBeVisible();
    await expect(panel.getByText('e2e-trial-a')).toBeVisible();
    await shot(page, 'cap-live-9202-member');
    await s.verify('ra-cap-live-9202');
  });

  test('LIVE 변형 — 비활성·설정 무효·503·비회원 ALLOW·모드 미확인', async ({ page }) => {
    const cases: [number, RegExp][] = [
      [9204, /한도 비활성/],
      [9203, /설정 무효 — 모든 실자금 매수 거절/],
      [9206, /시험 누적 한도 조회 실패.*HTTP 503 · TRIAL_COST_CAP_READ_FAILED/],
      [9209, /비회원 · 한도 판정 밖/],
      [9205, /자금 모드 미확인 — 이 세션 판정 보류/],
    ];
    const s = await open(page, `/trading/${cases[0][0]}`);
    for (const [id, re] of cases) {
      if (id !== cases[0][0]) await page.goto(`/trading/${id}`);
      await page.getByRole('tab', { name: '설정·위험' }).click();
      const panel = page.getByRole('region', { name: '등록 시험 누적 매수 원가 한도' });
      await expect(panel.getByText(re).first()).toBeVisible();
      await expect(panel.getByText('회원 · 차단 사유 없음')).toHaveCount(0);
      if (id === 9206) await expect(panel.locator('[title^="원값:"]')).toHaveCount(0); // 실패 시 값 0 으로 채우지 않음
      if (id === 9203 || id === 9206) await shot(page, `cap-live-${id}`);
    }
    await s.verify('ra-cap-live-variants');
  });

  test('DYNAMIC — 비회원 REJECT 차단·회원 무효(사용액 있어도 정상 아님)·행 판정 불가·초과·PAPER', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const cases: [number, RegExp, string | null][] = [
      [9301, /비회원 · 새 실자금 매수 차단/, 'TRIAL_COST_CAP_NON_MEMBER'],
      [9304, /새 매수 거절 상태 · TRIAL_COST_CAP_MEMBER_INVALID/, 'NOT_REAL'],
      [9313, /새 매수 거절 상태 · TRIAL_COST_CAP_ROW_INVALID/, '행 판정 불가'],
      [9312, /한도 초과\(보수적 사용액 기준\)/, 'e2e-trial-b'],
      [9308, /PAPER 세션 — 실자금 한도 판정 대상 아님/, null],
      [9302, /회원 · 차단 사유 없음/, 'e2e-trial-a'],
    ];
    const s = await open(page, `/trading/dynamic/${cases[0][0]}`);
    for (const [id, re, extra] of cases) {
      if (id !== cases[0][0]) await page.goto(`/trading/dynamic/${id}`);
      await page.getByRole('tab', { name: '설정·위험' }).click();
      const panel = page.getByRole('region', { name: '등록 시험 누적 매수 원가 한도' });
      await expect(panel.getByText(re).first()).toBeVisible();
      if (extra) await expect(panel.getByText(extra).first()).toBeVisible();
      if (id !== 9302) await expect(panel.getByText('회원 · 차단 사유 없음')).toHaveCount(0);
      if (id === 9304) await expect(panel.locator('[title="원값: 9876.25"]')).toBeVisible(); // 사용액이 있어도 차단 표시
      if (id === 9312) { await expect(panel.locator('[title="원값: 12000"]')).toBeVisible(); await expect(panel.locator('[title="원값: -500.5"]')).toBeVisible(); }
      if (id === 9301 || id === 9304 || id === 9312) await shot(page, `cap-dyn-${id}`);
    }
    await s.verify('ra-cap-dyn-variants');
  });
});
