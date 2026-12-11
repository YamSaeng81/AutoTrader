import { defineConfig } from '@playwright/test';
import { AUTH_PASSWORD, AUTH_SECRET, STORAGE_STATE } from './e2e/auth-fixtures';

/**
 * FE03 — LIVE·DYNAMIC 세션 상세·목록 화면 확인 전용 설정.
 *
 * - 독립 포트 3100, 기존 3000/3210 서버를 재사용하지 않는다(reuseExistingServer=false).
 * - MSW 목 모드(NEXT_PUBLIC_USE_MOCK=true)로 합성 시나리오(src/mocks/sessionDetailScenarios.ts)를 쓴다.
 * - 목이 빠진 요청이 실서비스로 가지 않도록 프록시 대상은 도달 불가 주소(127.0.0.1:9, discard)로 고정하고 API_TOKEN 은 비운다.
 * - 인증은 테스트 전용 값(e2e/auth-fixtures.ts) — 운영 .env.local·토큰을 쓰지 않는다.
 */
const PORT = 3100;

export default defineConfig({
  testDir: './e2e',
  testMatch: /session-(detail|list|readapi|deleteguard|paperhistory|paperhistory-guard|dynpastref|lease)\.spec\.ts$/,
  globalSetup: './e2e/global-setup.ts',
  retries: 0,
  workers: 1,
  reporter: 'list',
  timeout: 90_000,
  use: {
    baseURL: `http://localhost:${PORT}`,
    headless: true,
    storageState: STORAGE_STATE,
  },
  webServer: {
    command: `npx next dev -p ${PORT}`,
    env: {
      NEXT_PUBLIC_USE_MOCK: 'true',
      AUTH_PASSWORD,
      AUTH_SECRET,
      INTERNAL_BACKEND_URL: 'http://127.0.0.1:9',
      API_TOKEN: '',
    },
    url: `http://localhost:${PORT}/login`,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
