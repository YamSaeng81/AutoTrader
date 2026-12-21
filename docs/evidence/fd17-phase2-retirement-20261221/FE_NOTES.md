# FD17 2차 프런트엔드 정리 (2026-12-21)

## 변경
- `crypto-trader-frontend/src/app/trading/page.tsx`: 죽은 `TEST_TIMED` 실전 생성 경로 제거(`TEST_TIMED_FORM`, `isTestTimed` 분기, `🧪 테스트 세션` 버튼, 안내 배너, 고정값 표시, 버튼 색 분기). 백엔드가 `DEPRECATED`로 100% 거절하던 버튼이다. `+ 새 세션`·다중 생성·`DAILY_SMA20` H1 보정·`EXPERIMENTAL` 동의·`EntryFilter`·`VolTarget`·최대 보유시간·`EMERGENCY STOP ALL`은 그대로 둔다.
- `src/lib/types.ts`: 과거 키 유니온 유지 + `H4_SQUEEZE_BREAKOUT` 추가(백엔드 `LEGACY_HIDDEN/DEPRECATED` 보존 키, 과거 이력 표시 호환용). 삭제는 없다.
- `tests/fd17RetirementUi.test.mjs` 신규: TEST_TIMED 경로 부재, 일반 생성 기능 보존, 과거 키 타입 보존 확인.
- `src/mocks/data.ts`의 `COMPOSITE_MTF_BTC_STRICT`는 "운영 DB 세션 목록" 표시 픽스처(긴 전략명 레이아웃 확인용)이고 신규 선택지가 아니라서 유지한다. 같은 목록에 `COMPOSITE_MTF_BTC`가 이미 있어 바꾸면 중복이 된다.

## 신규 생성 화면 정적 점검
| 화면 | 카탈로그 필터 | LEGACY_HIDDEN/DEPRECATED 노출 |
|---|---|---|
| `/trading` | `isSessionStrategy`(AVAILABLE/LIMITED_TEST && tradable≠false) + `getStrategyAvailability`(REAL: BLOCKED/DEPRECATED 차단) | 선택 불가. 하드코딩 키 없음(TEST_TIMED 제거) |
| `/trading/dynamic` | 같은 필터 + 모드별 availability | 선택 불가 |
| `/paper-trading` | `isSessionStrategy` + `getPaperStrategyAvailability` | tradable=false 키는 목록 제외 |
| `/backtest`(+walk-forward) | `isResearchStrategy` | **의도적으로** LEGACY_HIDDEN+DEPRECATED 중 구현된 전략을 재검증용으로 노출(연구 전용, 실전 생성 아님) |

전제: 백엔드가 LEGACY_HIDDEN 전략에 `tradable=false`를 내려준다(FD17 1차 README 표 기준). 백엔드 계약은 이 작업에서 바꾸지 않았다.

## 검증 (로컬, `crypto-trader-frontend`)
- `npm test`: pass 201 / fail 0
- `npx tsc --noEmit`: 오류 0
- `npm run build`: 성공
