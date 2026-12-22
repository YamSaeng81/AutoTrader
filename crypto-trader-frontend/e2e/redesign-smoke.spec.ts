import { test, expect, type Page } from '@playwright/test';

/**
 * 리디자인(상단 4탭 + 2차 서브바 + 모바일 드로어/바텀시트) 이후 주요 화면 스모크.
 * - pageerror 0건, h1 가시성, 라이트/다크 전환, 가로 오버플로우 <= 1
 * - 보호 66세션(PAPER #522..#587)이 목 데이터에 섞여 있어도 모의투자 목록에 렌더되지 않는지 확인
 */
const DESKTOP = { width: 1440, height: 900 };
const MOBILE = { width: 390, height: 844 };

const DESKTOP_PAGES = [
  '/',
  '/trading',
  '/trading/dynamic',
  '/trading/history',
  '/performance',
  '/paper-trading',
  '/paper-trading/forward',
  '/admin/briefing',
  '/backtest',
];
const MOBILE_PAGES = ['/', '/paper-trading/forward', '/admin/briefing'];
const PROTECTED_LIST_PAGES = ['/paper-trading', '/paper-trading/forward'];

// 보호 세션 번호(#522..#587)가 독립된 세션 번호로 렌더됐는지 판별
const PROTECTED_ID = /#(52[2-9]|5[3-7]\d|58[0-7])(?!\d)/;

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('theme', 'dark');
    const hide = () => {
      const style = document.createElement('style');
      style.textContent = 'nextjs-portal { display: none !important; }';
      document.head.appendChild(style);
    };
    if (document.head) hide();
    else document.addEventListener('DOMContentLoaded', hide);
  });
});

async function visit(page: Page, path: string): Promise<string[]> {
  const errors: string[] = [];
  page.on('pageerror', err => errors.push(`${path}: ${err.message}`));
  await page.goto(path);
  await page.waitForLoadState('networkidle');
  return errors;
}

async function expectNoOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
}

async function expectThemeToggle(page: Page) {
  const html = page.locator('html');
  await expect(html).toHaveClass(/dark/);
  await page.getByRole('button', { name: '라이트 모드로 전환' }).filter({ visible: true }).first().click();
  await expect(html).not.toHaveClass(/dark/);
  await page.getByRole('button', { name: '다크 모드로 전환' }).filter({ visible: true }).first().click();
  await expect(html).toHaveClass(/dark/);
}

test.describe('데스크톱 주요 화면 스모크 (1440x900)', () => {
  test.use({ viewport: DESKTOP });

  for (const path of DESKTOP_PAGES) {
    test(`${path} — 오류 없음 · h1 · 테마 전환 · 오버플로우`, async ({ page }) => {
      const errors = await visit(page, path);
      await expect(page.locator('main h1').first()).toBeVisible();
      await expectNoOverflow(page);
      await expectThemeToggle(page);
      expect(errors).toEqual([]);
    });
  }
});

test.describe('모바일 핵심 화면 스모크 (390x844)', () => {
  test.use({ viewport: MOBILE });

  for (const path of MOBILE_PAGES) {
    test(`${path} — 오류 없음 · h1 · 테마 전환 · 오버플로우`, async ({ page }) => {
      const errors = await visit(page, path);
      await expect(page.locator('main h1').first()).toBeVisible();
      await expectNoOverflow(page);
      await expectThemeToggle(page);
      expect(errors).toEqual([]);
    });
  }
});

test.describe('보호 66세션 목록 제외', () => {
  test.use({ viewport: DESKTOP });

  for (const path of PROTECTED_LIST_PAGES) {
    test(`${path} — #522..#587 이 목록에 렌더되지 않는다`, async ({ page }) => {
      const errors = await visit(page, path);
      await expect(page.locator('main h1').first()).toBeVisible();
      // 정책 안내 문구("PAPER #522~587 은 제외")는 번호 범위 설명이므로 빼고 본다
      const text = (await page.locator('main').innerText()).replace(/#522\s*[~.]+\s*#?587/g, '');
      expect(text).not.toMatch(PROTECTED_ID);
      // 공허한 통과 방지: 같은 목 응답의 일반 세션은 렌더돼야 한다
      if (path === '/paper-trading') expect(text).toMatch(/#701(?!\d)/);
      expect(errors).toEqual([]);
    });
  }
});
