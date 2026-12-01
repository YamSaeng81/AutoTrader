# 후순위 — STRICT 신규 실자금 생성 차단과 목록 메타데이터

지시: [후속 지시 후순위](../../review-claude-overnight-20261202/CLAUDE.md). 근거: [전략 검토 M1·M2](../../strategy-review-20261201/README.md).
운영 0. 프리셋 삭제·#94/#203 설정 변경 없음.

- 가지 `candidate/strategy-metadata-strict-46e78907` **`248e44a6`**(46e78907 위, 작업 사본 `D:/tmp/meta-46e78907`). push하지 않았다.
- 차분: [46e78907-to-248e44a6-main.diff](46e78907-to-248e44a6-main.diff). 제품 5파일 +38/−6, 시험 1파일.

## 변경

| 대상 | 변경 | 효과 |
|---|---|---|
| `StrategyLiveStatusRegistry` | `COMPOSITE_MTF_BTC_STRICT` → **DEPRECATED** 1항목 | 기존 생성 관문(`LiveTradingService:412`, `DynamicTradingService:541` REAL만)이 거절한다 |
| `StrategyController.buildStrategyInfo` | `status`를 `listStatus()`로 정한다. `implemented` 칸 추가 | DAILY_SMA20 → `LIMITED_TEST`, TEST_TIMED → `TEST_TOOL`(둘 다 `implemented=true`). 나머지는 이전과 같다 |
| `LiveTradingService.LIMITED_TEST_STRATEGIES` | package-private → public | 컨트롤러가 같은 목록을 쓴다(목록 이중화 없음) |
| 프런트 `types.ts`·`strategies/page.tsx` | 상태 유니온 2개 추가, 배지 "제한 시험 전용"/"시험 도구" | 전략 화면이 "구현 예정"으로 잘못 표시하지 않는다 |

## 바꾸지 않은 것 — 호환성 검토

**정상 생성 목록**:

- 프런트 생성 화면 5곳은 `status === 'AVAILABLE' && isActive`로 고른다: 실전 `trading/page.tsx:77`, 동적 `trading/dynamic/page.tsx:83`, 모의 `paper-trading/page.tsx:54`, 백테스트 `BacktestForm.tsx:62`, 워크포워드 `walk-forward/page.tsx:110`.
- 새 상태는 AVAILABLE이 아니므로 **DAILY_SMA20·TEST_TIMED는 이전처럼 생성 목록에 나오지 않는다**. AVAILABLE로만 바꿨다면 다섯 화면 모두에 무제한 생성 가능 전략처럼 나왔을 것이다.
- TEST_TIMED 전용 버튼(`trading/page.tsx:124`)은 그대로다.

**서버 제약**:

- DAILY_SMA20의 LIVE 제한 시험 계약(`LIMITED_TEST_STRATEGIES`, `LiveTradingService:529,573`)은 그대로다.
- 준비도 표에 DAILY_SMA20은 여전히 없다(기본 EXPERIMENTAL, 생성 관문은 EXPERIMENTAL을 막지 않음). 목록 상태와 서버 허용은 별개 칸이다.

**STRICT 목록 상태**:

- AVAILABLE을 유지한다. 그래서 모의·백테스트(준비도를 쓰지 않는 검증 도구)는 이전 계약 그대로 고를 수 있다.
- 실전·동적 화면에도 보이며 서버가 DEPRECATED로 거절한다. 이는 기존 BLOCKED 전략(예: COMPOSITE_BREAKOUT_ICHIMOKU)과 같은 화면 동작이다.

**과거 키·기존 세션**:

- `isBlocked`는 신규 생성 두 곳에서만 쓴다.
- 기존 STRICT 세션의 조회·정지·청산·`startSession`(재시작)은 준비도를 보지 않으므로 영향이 없다.
- 프리셋 등록(`CompositePresets`)과 `isStrategyImplemented`·`isCompositeStrategy`·추천 코인의 STRICT 항목도 그대로다.

**과거 상세**: 세션 상세는 저장된 `strategyType` 문자열로 보이며 목록 상태를 쓰지 않는다.

## 시험 (H2 통합, 도커 0)

| 시험 | 결과 |
|---|---|
| **StrategyStrictDeprecatedAndListStatusTest (새)** | **6/6** |
| StrategyLiveStatusRegistryTest | 6/6 |
| StrategyControllerIntegrationTest | 16/16 |
| StrategyEnablementGateTest | 4/4 |
| WalkForwardGateDisabledSessionCreationTest | 1/1 |

원문: [runs/](runs/).

새 시험 6건:

1. 준비도: STRICT DEPRECATED, MTF_BTC ENABLED 불변
2. DYNAMIC REAL 직접 생성 거절, 행 0
3. LIVE 직접 생성 거절, 행 0
4. DYNAMIC PAPER 생성 허용
5. 기존 STRICT 세션 조회
6. `GET /api/v1/strategies`: 목록 상태·`implemented`·AVAILABLE 집합에 DAILY_SMA20/TEST_TIMED 없음

프런트는 이 작업 사본에 node_modules가 없어 형 검사·시험을 실행하지 않았다(통합판 FE 빌드 1회에서 확인).

## 남은 경계 (이번 범위 밖)

- **기존 STRICT 세션의 재시작은 여전히 가능하다.** 막으려면 `startSession`에 준비도 검사가 필요하다. 그러면 과거 세션 재활성화 계약이 바뀌므로 참조 세션 확인 뒤 별도로 결정한다.
- STRICT를 PAPER 신규 생성에서도 막을지는 미결정이다(검토 M2의 별도 결정).
- 실제 구현 삭제는 참조 세션 확인 뒤 별도다.
- `COMPOSITE_MTF_MOMENTUM_CLOSED`는 여전히 `isStrategyImplemented`에 없어 SKELETON("구현 예정")이다(M1 잔여). 일반 생성 목록에 넣을지가 결정 사항이라 건드리지 않았다.
- 준비도 표 누락(DAILY_SMA20·COMPOSITE_MEANREV_BB·MTF_MOMENTUM_CLOSED, 기본 EXPERIMENTAL)은 그대로다.
