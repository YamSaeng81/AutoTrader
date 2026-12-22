import { test, expect } from '@playwright/test';

const DESKTOP = { width: 1440, height: 900 };
const MOBILE = { width: 390, height: 844 };

/**
 * Next dev 서버의 개발자 오버레이(<nextjs-portal>)가 좌하단에 고정으로 떠서
 * 접힌 사이드바(w-16)의 하단 버튼을 덮어 클릭을 가로챈다. 운영 빌드에는 없는
 * 개발 전용 요소이므로 e2e에서만 숨긴다.
 */
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const hide = () => {
      const style = document.createElement('style');
      style.textContent = 'nextjs-portal { display: none !important; }';
      document.head.appendChild(style);
    };
    if (document.head) hide();
    else document.addEventListener('DOMContentLoaded', hide);
  });
});

test.describe('데스크톱 네비게이션 (상단 4탭 + 2차 서브바)', () => {
  test.use({ viewport: DESKTOP });

  const mainNav = (page: import('@playwright/test').Page) =>
    page.getByRole('navigation', { name: '주 메뉴' });
  const hub = (page: import('@playwright/test').Page) =>
    page.getByRole('dialog', { name: '분석 및 설정 전체 메뉴' });

  test('앱 진입 시 홈(/) 로드 + 상단 4탭 표시', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveURL('/');
    const nav = mainNav(page);
    for (const label of ['홈', '실전매매', '모의투자']) {
      await expect(nav.getByRole('link', { name: label, exact: true })).toBeVisible();
    }
    await expect(nav.getByRole('button', { name: /분석 · 설정/ })).toBeVisible();
    await expect(nav.getByRole('link', { name: '홈', exact: true })).toHaveAttribute('aria-current', 'page');
  });

  test('분석 · 설정 허브 → 5개 대분류가 보인다', async ({ page }) => {
    await page.goto('/');
    await mainNav(page).getByRole('button', { name: /분석 · 설정/ }).click();
    const panel = hub(page);
    await expect(panel).toBeVisible();
    for (const label of ['백테스트 · 모의투자', '실전매매', '전략관리', '분석', '설정']) {
      await expect(panel.getByText(label, { exact: true })).toBeVisible();
    }
  });

  test('허브 패널은 Escape 로 닫힌다', async ({ page }) => {
    await page.goto('/');
    await mainNav(page).getByRole('button', { name: /분석 · 설정/ }).click();
    await expect(hub(page)).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(hub(page)).toBeHidden();
  });

  for (const [href, label] of [
    ['/paper-trading/forward', '전향 검증 보드'],
    ['/admin/briefing', '아침 안전관제'],
    ['/backtest', '백테스트 이력'],
    ['/logs', '전략 로그'],
  ] as const) {
    test(`허브 → ${label} → ${href} 이동 후 패널 닫힘`, async ({ page }) => {
      await page.goto('/');
      await mainNav(page).getByRole('button', { name: /분석 · 설정/ }).click();
      await hub(page).getByRole('link', { name: label, exact: true }).click();
      await expect(page).toHaveURL(href);
      await expect(hub(page)).toBeHidden();
    });
  }

  test('모의투자 탭 → 2차 서브바(전향 비교 보드 · 모의 이력 …)', async ({ page }) => {
    await page.goto('/');
    await mainNav(page).getByRole('link', { name: '모의투자', exact: true }).click();
    await expect(page).toHaveURL('/paper-trading');
    for (const label of ['모의투자 세션', '전향 비교 보드', '모의 이력', '백테스트', '전략 비교']) {
      await expect(page.getByRole('banner').getByRole('link', { name: label, exact: true })).toBeVisible();
    }
    await page.getByRole('banner').getByRole('link', { name: '전향 비교 보드', exact: true }).click();
    await expect(page).toHaveURL('/paper-trading/forward');
  });

  test('실전매매 탭 → 2차 서브바(동적 멀티코인 · 실전 이력 …)', async ({ page }) => {
    await page.goto('/trading');
    for (const label of ['고정코인 LIVE', '동적 멀티코인', '계좌 현황', '실전 이력', '리스크 설정']) {
      await expect(page.getByRole('banner').getByRole('link', { name: label, exact: true })).toBeVisible();
    }
  });

  test('홈에서는 2차 서브바가 없다', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('banner').getByRole('link', { name: '전향 비교 보드' })).toHaveCount(0);
  });

  test('모바일 전용 UI는 데스크톱에서 보이지 않는다', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: '메뉴 열기' })).toBeHidden();
  });
});

test.describe('모바일 네비게이션', () => {
  test.use({ viewport: MOBILE });

  test('사이드바 대신 상단바 + 하단 탭바가 보인다', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: '메뉴 열기' })).toBeVisible();
    // 하단 탭 5개 대분류 + 홈
    const tabs = page.getByRole('navigation', { name: '빠른 메뉴' });
    for (const label of ['홈', '검증', '실전', '전략', '분석', '설정']) {
      await expect(tabs.getByText(label, { exact: true })).toBeVisible();
    }
    // 데스크톱 상단 4탭은 숨김
    await expect(page.getByRole('navigation', { name: '주 메뉴' })).toBeHidden();
  });

  test('본문이 상단바에 가리지 않는다 (main 상단 여백)', async ({ page }) => {
    await page.goto('/');
    const box = await page.locator('main').boundingBox();
    expect(box).not.toBeNull();
    // main 콘텐츠는 h-14(56px) 앱바 아래에서 시작해야 한다
    expect((await page.locator('main').evaluate(el => parseFloat(getComputedStyle(el).paddingTop)))).toBeGreaterThanOrEqual(56);
  });

  test('하단 탭 "실전" 탭 → 하위 메뉴 시트가 열리고 이동한다', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('navigation', { name: '빠른 메뉴' }).getByRole('button', { name: '실전' }).click();

    await expect(page.getByRole('dialog', { name: /실전매매 메뉴/ })).toBeVisible();
    await page.getByRole('link', { name: '동적 멀티코인' }).click();
    await expect(page).toHaveURL('/trading/dynamic');

    // 이동 후 시트는 닫힌다
    await expect(page.getByRole('dialog', { name: /실전매매 메뉴/ })).toBeHidden();
  });

  test('햄버거 → 전체 메뉴 드로어가 열리고 닫기 버튼으로 닫힌다', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: '메뉴 열기' }).click();

    const drawer = page.getByRole('dialog', { name: '전체 메뉴' });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole('link', { name: '홈', exact: true })).toBeVisible();

    await page.getByRole('button', { name: '메뉴 닫기' }).click();
    // 닫힌 드로어는 aria-hidden 으로 접근성 트리에서 빠진다(화면 밖으로 이동)
    await expect(drawer).toBeHidden();
  });

  test('드로어에서 그룹 펼쳐 이동 → /strategies', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: '메뉴 열기' }).click();

    const drawer = page.getByRole('dialog', { name: '전체 메뉴' });
    await drawer.getByRole('button', { name: /^전략관리/ }).click();
    await drawer.getByRole('link', { name: '전략 관리' }).click();

    await expect(page).toHaveURL('/strategies');
  });

  test('페이지가 가로로 스크롤되지 않는다', async ({ page }) => {
    await page.goto('/');
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBeLessThanOrEqual(1);
  });
});
