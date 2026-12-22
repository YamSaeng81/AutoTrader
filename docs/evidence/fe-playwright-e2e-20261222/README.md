# 프런트 Playwright E2E 스모크·네비게이션 현행화 (2026-12-22)

- 베이스: `2aad85db` · 실행: 로컬 headless chromium, `NEXT_PUBLIC_USE_MOCK=true` dev 서버(MSW)
- 범위: 프런트 테스트·목만. 백엔드·Flyway·compose·프로덕션 페이지 동작 변경 없음, push·SSH·배포 없음.

## 변경
- `e2e/navigation.spec.ts`: 옛 사이드바 기준 → 상단 4탭(홈·실전매매·모의투자·분석·설정 허브), 허브 5대분류·4경로 이동·Escape 닫힘, 모의투자/실전매매 2차 서브바, 모바일 하단 탭·`실전` 시트→`/trading/dynamic`·드로어 열고 닫기·가로 오버플로우 ≤1.
- `e2e/redesign-smoke.spec.ts`(신규): 데스크톱 9화면 + 모바일 3화면에서 pageerror 0, `main h1` 가시, 라이트↔다크 전환, 오버플로우 ≤1; `/paper-trading`·`/paper-trading/forward`에서 보호 세션 `#522..#587` 미렌더(정책 안내 문구 `#522~587`은 제외하고 판정, `/paper-trading`은 같은 목의 일반 세션 `#701` 렌더로 공허 통과 방지).
- `e2e/theme.spec.ts`: 베이스에서 이미 4건 실패하던 `getByTitle('라이트/다크 모드')`를 현재 `aria-label`(`… 모드로 전환`) 기준 `getByRole('button')`으로 교체(조정자 승인).
- `src/mocks/handlers.ts`: 읽기 전용 `GET /api/v1/paper-trading/sessions` 목 추가(#522 보호·#610·#701).

## 결과
- `npx playwright test e2e/navigation.spec.ts e2e/theme.spec.ts e2e/redesign-smoke.spec.ts`: **38 passed** (navigation 17, theme 7, smoke 14)
- `npm test`: 218/218 · `npx tsc --noEmit`: 통과

## 한계
- 과제에 나열된 trial-cost-cap·supervision-lease·entry-pause·runtime-metrics·telegram-logs 목은 추가하지 않았다. 해당 화면들은 그 목 없이도 pageerror 0으로 통과했고, 응답 실패 시의 빈/오류 상태 화면만 검증된다.
- `/paper-trading/forward`는 다른 API로 코호트를 구성하므로 #522 제외는 "미렌더"만 확인했고, 목의 양성 렌더 대조는 `/paper-trading`에서만 했다.
