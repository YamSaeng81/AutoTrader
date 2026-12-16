# 진단 사전 검증
SQL 오류 뒤에도 [5] 로그를 실행하도록 경고 처리했다. telegram 원문 절단과 backend tail 제한을 제거하고 보호 번호 행을 제외했다. Alpha 고정 4종목/H4/원금/보유시간 조건과 0봉 포함 900봉 PASS/FAIL을 추가했다.
근거: scripts/ops/start_alpha6_h4_forward_prod.ps1:105, web-api/src/main/resources/db/migration/V16__create_telegram_notification_log.sql:2, V12__create_live_trading_session.sql:1, V50__create_dynamic_session.sql:1, V69__add_circuit_breaker_trip_count.sql:12, V4__create_position_order.sql:19, V52__add_session_kind_to_order.sql:5, V8__create_paper_trading_schema.sql:8. 대상 열의 삭제/변경 불일치는 발견하지 못했다.
실제 비상 로그 근거: web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java:320 및 :832, DynamicTradingService.java:822 및 :931. 서킷/거래소/DOWN 패턴 추가.
검증: PowerShell Parser ParseFile 오류 0; 원격 블록을 LF UTF8 임시 파일로 추출한 bash -n 결과 0. 운영/SSH/DB 실행 0회. Compose --since/--until RFC3339 지원은 운영 설치본에서 미실증. 동일 조건 과거 Alpha 세션은 started_kst로 구별 필요.
HEAD 0a59b19a는 2c6ec2ce의 후손이다(merge-base 정방향 1, 역방향 0). 운영 기준과 migration 및 entity diff는 비어 있다.
SHA256: 16D204063FF385CC1A11EAF5EF979A0CA8B4D6FB86E60B2E0829E4A6E3FF3D16

## Claude 검토·정정 (12-17, 위 W2 수정본 위에 덧붙임)
W2 수정본의 문제 3건을 고쳤다. 위 W2 SHA `16D20406…3D16`은 폐기하고 아래 최종 SHA를 기준으로 한다.
1. **UTF-8 BOM 제거 되돌림:** W2가 첫 3바이트 BOM을 지웠다. Windows PowerShell 5.1은 BOM 없는 파일을 ANSI(cp949)로 읽어 원격 본문의 한글(echo·grep '비상|장애|서킷|거래소')이 깨진다. BOM을 복원했다(원본 `0a59b19a`도 BOM 있음).
2. **보호 번호 제외 정규식이 너무 넓음:** `(^|[^0-9])(52[2-9]|5[3-7][0-9]|58[0-7])([^0-9]|$)`는 `95,550,000`의 `550`, 로그 밀리초 `.574` 같은 무관한 숫자에도 걸려 **비상정지 줄 자체를 숨길 수 있었다.** 세션 표기(`종류#ID`, `TelegramNotificationService.java:112`), `session …530`, `세션 …530` 형태로만 좁혔다. 로컬 시험: `...20:50:01.574Z WARN 비상정지 DYNAMIC#95 가격 95,550,000`·`LIVE#216 EXCHANGE_DOWN`은 남고 `PAPER#522`·`세션 #577`·`paper session 530`은 제외됨.
3. **텔레그램 type 필터 제거:** W2의 `type IN ('LIVE_EMERGENCY','DYN_EMERGENCY','EXCHANGE_DOWN','ERROR')`는 실제 type(`EXCHANGE_RECOVERED`, `HEALTH_CHECK_ALERT`, `EXCHANGE_*` 오류군 등)을 놓친다. 12시간 전체(30행)를 보이되 `session_label`이 `#522..587`이면 행 제외, 본문에 `#522..587`이 있거나 `BRIEFING_DAILY`면 본문만 생략한다.
4. Alpha #6 조회의 `initial_capital = 1000000 AND max_hold_hours = 0` 고정 조건은 생성 값이 다르면 세션을 놓치므로 제거했다(열로 출력해 사람이 확인). `strategy_name`·`id NOT BETWEEN 522 AND 587`은 유지.
5. 로그는 한 번 받아 [5a] 비상·거래소 핵심 줄 전체, [5b] WebSocket/Upbit/ERROR/WARN 마지막 300줄로 나눴다(W2의 무제한 출력은 30분 WARN 폭주 시 붙여넣기 불가 위험).

검증: PowerShell `Parser.ParseFile` 오류 0, 원격 본문 LF 추출 `bash -n` OK, 보호 필터 로컬 grep 시험 위 결과. 운영·SSH·DB 실행 0회.
최종 SHA-256: `251c140587bb7d50257b4babed0f5ec466a59f8ccfaed7681f59ade69a8bd22f` (W1 제안 grep 보강: INFO `거래소 상태 변경`·`ExchangeDown/RecoveredEvent`·`연속 실패`·`자동 재시작`·DB/네트워크 예외; [5a] 마지막 400줄)
