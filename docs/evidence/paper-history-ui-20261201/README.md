# 모의 이력 화면 가독성 후보 (2026-12-01, 검토 대기)

- 후보: `candidate/paper-history-readability-4af5bf6c` @ `1cf01b83` (기점 `4af5bf6c`, 작업 사본 `cat-paper-history-ui`)
- 범위: 프런트엔드 6파일만 — `paper-trading/history/page.tsx`, 합성 목 `paperHistoryScenarios.ts`·`handlers.ts` 등록, 시험 `session-paperhistory.spec.ts`(신규)·`session-deleteguard.spec.ts`(표 범위로 한정), `playwright.session-detail.config.ts`(시험 패턴 1개 추가). 백엔드·API·의존성·운영 설정 변경 0. 운영 접속·배포·삭제·세션 제어 0.

## 바뀐 점
1. **1024px 이상 표**: 전략·코인·주기를 '세션' 한 열, 시작·종료를 한 열(날짜·시각 한 줄씩)로 합쳐 13열→8열. 1280px 양 테마에서 표 가로 넘침 0·잘린 글자 0(시험이 측정).
2. **1024px 미만 카드**: 배지·금액·날짜·삭제/상세를 카드로, 카드용 '삭제 가능한 세션 전체 선택' 추가. 390px 페이지 가로 넘침 0.
3. **상태 구분**: 실행 중(초록·점멸 점)/종료(회색) 배지와 보존 대상(호박색·방패) 배지를 분리. 삭제 불가는 잠금 아이콘 + 화면에 '삭제 불가 (실행 중|보존 대상)' 글자, 기존 title·접근성 이름 유지. 삭제 버튼은 마우스 올림 없이도 보임. 모든 행 상세 링크 유지.
4. **숫자·단위·날짜**: 금액 고정폭 숫자·KRW 단위(표는 머리글, 카드는 값 옆). 수익률 null 은 중립색 '평가 불가'(종전엔 초록색), 초기 자금 null 은 '-'(종전 `Number(null)`→0). 실행 중 종료일은 '진행 중'. 손익·수익률 정의·청산 대기 문구 그대로.
5. 긴 전략 이름은 밑줄 뒤에서만 줄바꿈, 한국어 문구는 어절 단위 줄바꿈.

## 확인
- `tsc --noEmit` 통과, 변경 파일 eslint 0건.
- `playwright -c playwright.session-detail.config.ts session-paperhistory + session-deleteguard` **6/6 통과** (1280·390 × 밝은·어두운 4건 + 기존 삭제 보호 2건). 합성 자료만(9701~9704, 521·522·587·588 은 시험 대역) — 실제 522~587 조회 0.
- 요청: 각 시험 `/api/proxy` GET 1건·전부 MSW 응답·외부 요청 0 ([requests.jsonl](requests.jsonl), 마지막 통과 실행분).
- 화면: [1280 밝음](paperhistory-1280-light.png) · [1280 어둠](paperhistory-1280-dark.png) · 390 전체 [밝음](paperhistory-390-light.png)/[어둠](paperhistory-390-dark.png) · 카드 9701/9703/522 각 테마.
- 미실행: 전체 회귀·FE 빌드·jar(지시대로 반복 안 함).
