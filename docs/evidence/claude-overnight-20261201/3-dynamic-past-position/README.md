# 3. 종료된 DYNAMIC의 과거 포지션 참조 표시 — 프런트 후보 `cdd901f8` 제출 (검토 대기)

[야간 지시 §3](../../overnight-order-20261201/CLAUDE.md)에 따른 작업이다.

- 후보: `46e78907` 위 독립 브랜치 `candidate/dynamic-past-position-46e78907`의 `cdd901f8`(origin 반영). 작업 1의 backend 후보와 섞지 않았다.
- 변경: 프런트 5파일 +220/−4([diff](46e78907-to-cdd901f8.diff)). 제품 2파일 외에 합성 목, 새 e2e, e2e 설정 `testMatch` 1줄이다.
- 하지 않은 것: backend 상태·거래 제어·삭제 정책 변경, 운영 조회, FE build, 전체 회귀, jar·이미지.

## 사실 (파일로만 확인)

- Codex 캡처(`output/playwright/deleteguard-20261201/dynamic-94-mobile.png`): #94 STOPPED인데 "현재 미확인"과 "세션 응답에는 현재 포지션 #4330이 있으나 보유 이력에 OPEN/CLOSING이 없습니다" 경고가 표시된다.
- 종료 근거([pair94-complete](../../pair94-complete-20261201/README.md)): 포지션 4330 CLOSED·FORCED_STOP, 게이트 PASS, SOL 잔량 0.

## 고정 backend의 참조 의미 (`46e78907`)

- **선언:** `DynamicSessionEntity.currentPositionId`의 주석은 "현재 보유 포지션 ID"다(`entity/DynamicSessionEntity.java:106-108`).
- **비우는 경로:**
  - 정상 매도 뒤 `transitionToScanning`이 `null`로 비운다(`DynamicTradingService.java:2566-2604`).
  - 매수 롤백 보상(`:2066`)도 비운다.
- **정지 경로는 비우지 않는다:** `stopSession`(`:689-729`)은 미종결 매수 취소 → `closeOpenPositions` → `clearSessionState` → STOPPED 순서다. 포인터를 직접 비우지 않는다. REAL 청산 체결은 비동기로 반영된다.
  - 따라서 정지 뒤 **마지막 포지션 번호가 남을 수 있다.** 12-01 #94의 4330이 이 경우다.
  - 즉 포인터만으로 "현재"를 뜻한다고 볼 수 없다.
- **상태 원천:** 상세 응답의 `currentPosition` Map에는 그 포지션의 실제 `status`가 들어 있다(`DynamicSessionController.java:122-145`). 포지션 목록(`/{id}/positions`)도 행별 `status`를 준다.
- **결론:** 계약이 분명한 부분(행의 실제 상태)만으로 판정한다. 포인터를 비우는 backend 변경은 하지 않았다.

## 보완

`lib/sessionDetail/model.ts`에 `closedPointerReference`를 추가했다. 아래 **모두**가 참일 때만 과거 참조로 본다.

1. 세션이 STOPPED 또는 EMERGENCY_STOPPED
2. 세션 응답과 보유 이력이 **모두 신선한 정상 응답**
3. 포인터 ID가 양의 정수이고, `currentPosition.id`가 있으면 그것과 같다
4. 이력에 그 ID 행이 정확히 1개 있고 status가 `CLOSED`
5. `currentPosition`이 있으면 그 status도 `CLOSED`
6. 이력에 OPEN·CLOSING·상태 불명 행이 0건

참일 때 화면(`trading/dynamic/[id]/page.tsx`):

- 포인터를 "현재 보유" 판정에서 뺀다. 그 결과 기존 F2 규칙으로 "보유 없음"이 확정되고, 보조 문구는 `현재 0건 — 세션의 #4330 는 CLOSED 과거 포지션 참조`다.
- 경고 대신 안내를 띄운다: "세션 응답의 포지션 #4330 는 CLOSED 상태인 마지막 포지션 참조입니다 — 현재 보유가 아닙니다. 그 행의 기록 수량은 현재 보유로 합산하지 않습니다."
- CLOSED 행의 수량이 남는 기존 규칙과, 그 수량을 현재 보유로 합산하지 않는 규칙은 그대로다.

거짓일 때: 종전과 같다. 누락, 조회 실패, 오래된 자료, 없는 참조, 일치하지 않는 ID, 불명 행을 **보유 0으로 바꾸지 않는다.**

## 합성 GET 시험 (Next dev 3100 + Chromium + MSW)

시나리오 9331~9340은 합성 값이다(12-01 #94의 모양만 따름). 모든 시험에서 다음을 확인했다.

- `/api/proxy`는 GET만
- 모든 응답이 MSW
- localhost:3100 밖 요청 0건([requests.jsonl](runs/requests.jsonl))

| 회차 | 결과 | 구분 |
|---|---|---|
| [r1](runs/e2e-r1.txt) | 서버 기동 실패, 시험 0 | **시험기 환경**: `node_modules` junction이 저장소 밖을 가리켜 Turbopack이 거부. 로컬 복사(robocopy, 네트워크 설치 없음)로 바꿈 |
| [r2](runs/e2e-r2.txt) | 10건 중 실패 9 | **시험기 결함**: 삽입 기준 문구가 LIVE 시나리오에 먼저 있어 9331~9340이 LIVE 표에 들어감 → 기본 목 응답. DYN 표로 옮김(제품 코드 변경 없음) |
| [r3](runs/e2e-r3.txt) | **10/10** | |
| [관련 기존](runs/e2e-related-detail-dynamic.txt) | **15/15** | 기존 `session-detail.spec.ts`의 DYNAMIC 상세와 2차 보완 경계(9301~9312). 9311(포인터는 있으나 이력 빈 목록 → 미확인)도 그대로 통과 |
| [r4](runs/e2e-r4.txt) | **10/10** | 관련 실행이 `test-results`를 비워 r3 캡처가 지워졌다. 캡처를 바깥 폴더에 남기려고 같은 코드로 1회 더 실행 |

시험별 확인:

- **9331 STOPPED + 닫힌 참조**: 보유 없음, 과거 참조 안내 표시, 미확인 경고 0. 390px에서 가로 넘침 없음. 포지션 탭은 "정상 응답 — 현재 보유 0건."
- **9332 RUNNING + 열린 참조**: 현재 보유 1건, 과거 참조 안내 0.
- **9333 이력 조회 실패**: 조회 실패, 보유 없음·과거 참조 0. 원문(`SECRET-e2e`) 미표시.
- **9334 이력 오래됨**: 처음에는 과거 참조였다가 갱신 실패 뒤 현재 미확인으로 되돌아가고, 보유 없음 0.
- **9338 세션 오래됨**: 갱신 실패 뒤 과거 참조·보유 없음을 유지하지 않음.
- **현재 미확인을 유지하는 경우**: 9335 없는 참조, 9336 불명 행 섞임, 9337 ID 불일치, 9340 `currentPosition.status`가 CLOSING.
- **9339 참조는 CLOSED, 다른 OPEN 행 잔존**: 정지 잔존 경고와 현재 보유를 표시하고, 과거 참조로 덮지 않음.

`tsc --noEmit` 통과. 변경 파일 eslint 문제 0.

**캡처** (Claude가 이미지를 직접 확인함):

- [pastref-9331-mobile-dark.png](runs/pastref-9331-mobile-dark.png): "보유 없음 / 현재 0건 — 세션의 #4330 는 CLOSED 과거 포지션 참조"와 안내 문구가 보이고, 미확인 경고는 없다.
- [pastref-9331-positions-mobile-dark.png](runs/pastref-9331-positions-mobile-dark.png)

## 범위 밖 관찰

- 같은 캡처의 감시 코인 칸에 정지 세션인데도 `SOL · 현재 필드`가 표시된다. `currentCoinPair`도 정지 뒤 남는 같은 원인으로 보인다. 이번 범위(보유 판정)가 아니어서 바꾸지 않았다.
- backend에서 정지 정리 때 포인터를 비우는 쪽이 근본 보완일 수 있다. 다만 제품 상태 변경이어서 지시대로 하지 않았다.

## 다음 단계

검토 수용 뒤 FE build 1회. 운영 반영은 별도 승인을 받는다.
