# Claude — 12칸 수집을 집계·운영 읽기에 연결 (새 사본, 운영 0)

지시: [CLAUDE_NEXT](../evaluation-gate-queue-20261207/CLAUDE_NEXT.md). Codex v2·scan11/read11·scan12·control·현재 계획은 바꾸지 않았다. 게이트/제품 코드 0. 운영 조회·설정·세션·임대·주문·배포 0, SSH 0(대역).

## 만든 것

- `segments_checked_v3.py`: v2를 `make_v3.py`로 복사·치환(치환마다 정확히 1회 검사). 새 원천 모양 `scan_read12`.
  - 원천의 `product_sha`(소문자 40자)를 `PRODUCT_CONTRACTS`에서 **정확히** 찾는다: `bf2514f5a6cf…`→scan11/1(11칸), `709cfd4d4e04…`·`14c8d600b062…`→scan12/1(12칸). 접두사·대문자·모르는 SHA·원천 목록 핀 불일치·계약과 다른 파서 해시는 그 원천 스캔 전체 `미수집(사유)`.
  - 세 SHA는 `git show <sha>:…/DynamicTradingService.java`로 로그 원문을 대조했다: bf2514f5a 1366~1370행 11칸, 709/14c 1371~1375행 **같은** 12칸(`평가원장차단={}`=attemptBlocked).
  - 12칸 행은 r9의 엄격 검증(`scan_rows11`을 칸 목록 인자로)을 그대로 쓴다. `scan12.classify`는 검증기로 쓰지 않는다.
  - 평가원장차단은 별도 칸이다. HOLD·BUY 관문·DB 오류 건수에 넣지 않으며 칸 없는 코인 사건은 감시−12칸 합이다. 12칸 원천이 있으면 `ranges.ledger_blocked_meaning`에 “DB 오류 건수 아님(대기시간 초과·작업자 경합 포함)”을 적는다.
  - 11/12 혼합 구간의 평가원장차단: `미수집(11칸 이하 원천 N회차, 12칸 부분합 M)`. 11칸 컨테이너에는 칸 자체를 만들지 않는다(0 채움 없음).
- `read12.py`: read11의 새 사본. `--product-sha`(전체 SHA)로만 파서를 고르고, 파서·`control.py`(SSH 진입점)·원본 read11의 실제 바이트 해시를 SSH 전에 확인한다. 원격은 git HEAD가 그 SHA일 때만 읽고 출력에 `product_sha`·파서/진입점/원격 코드 해시를 붙인다. `--check-only`는 SSH 없이 핀·조립만.

## 직접 시험

- `test_scan12_integration.py` **16/16** ([출력](test_scan12_integration.txt)): 정상 12칸(원장 차단이 HOLD에서 빠짐)·709=14c 동일·끝 칸 결측(TRUNCATED→미확정, 0 아님)·12칸 합 초과·11/12 혼합·미지원 SHA 4종·핀/파서 해시 변조 4종·12 SHA 아래 scan11 머리·값+결함/상태 충돌/건수 불일치·시각 불명·로그 창 공백 / v2↔v3 과거 5원천 출력 **바이트 동일** / read12 `python -I` 실제 실행: 전체 SHA 선택, 접두사·대문자·미지 SHA·인자 누락 거절, 파서·control·read11 변조 시 SSH 전 거절, SSH는 자식 프로세스 안 대역에서만 닿음(argv에 `cat-prod`, 결과 파일 0), 원격 코드 앞부분=고정 파서 원문.
- 영향 시험: cause-r9의 기존 시험을 v3로 연결 r9 33·r8 17·r7 24·r6 16·기존 19·22 = **131/131** ([related-v3.txt](related-v3.txt)). scan12 원 시험 11/11 재실행 OK.
- Java 회귀·PG·jar·FE 빌드는 하지 않았다(새 Java 경로 없음).

## 한계·미완료

- 실제 12칸 운영 로그는 없다(709/14c 미배포). 12칸 행은 실제 11칸 원천의 시각·값으로 만든 줄을 scan12로 수집한 합성 원천이다.
- read12의 원격 HEAD 확인은 서버 작업 사본의 git HEAD이며 실행 중 jar와 같다는 증명이 아니다(read11과 같은 한계). 실제 실행·결과 판정은 Codex 몫.
- 새 후보 SHA가 생기면 로그 원문을 대조한 뒤 두 표(`PRODUCT_CONTRACTS`, `read12.PRODUCTS`)에 전체 SHA로 추가해야 한다.

체크섬: [SHA256SUMS](SHA256SUMS).
