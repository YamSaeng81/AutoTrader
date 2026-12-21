# 전향 모의 주간 리포트 로컬 사전 검증

- 운영 SSH·DB 조회·배포·commit·push 없음. 기존 리포트 3종 원형 보존.
- CURRENT_HANDOFF 접점 최신화, T0 없음 문구 정정. 계획의 #95 임대 유효 문구는 현재 FD05 관측으로 정정. PROGRESS 최신 배포·세션 표기는 일치하여 수정하지 않음.
- EntryPriorityRoundsTest: 단독 offline 재현 10건/실패 1, sameApprovalRegardlessOfArrivalAndThreads 승인 목록이 빈 목록. processDue 인자와 별개로 후보별 EntryClock.now()가 실제 날짜를 읽어 과거 회차를 만료 처리. 테스트의 처리 시각을 Clock.fixed로 고정하고 AfterEach 원복. 수정 후 동일 명령 BUILD SUCCESSFUL, 10건/실패 0/오류 0. 프로덕션 수정 없음.
- 스키마 대조: VirtualBalanceEntity(total_krw), PaperPositionEntity(avg_price, invested_krw, stop_loss_price, take_profit_price), StrategyLogEntity(session_type, strategy_name, blocked_reason, was_executed), MarketDataCacheEntity, LiveTradingSessionEntity, DynamicSessionEntity. paper_trading 스키마 V8/V9, invested_krw V73과 일치.
- A/B: 고정 #607..624로 보호 성과 제외, T0 08:29 적용. READ ONLY 후 COMMIT이며 ON_ERROR_STOP 없음, 명시적 NOT BETWEEN 이중 방어는 없음.
- Arm C: 기본 #625..633 + VT JSON 조건, T0 12:58 적용. READ ONLY 후 COMMIT이며 ON_ERROR_STOP 없음. 빈 ID 자동 탐색 경로는 보호 범위 명시 제외가 없어 방어가 약함. 마지막 전체 모의 조회는 상태 건수만 조회하며 성과 없음. 축소 건수 임계값 0.79는 설명의 0.8과 다름(통합본도 기존 산식 보존, 판정 전 확인 필요). G8은 마감/만료 문자열 부분 일치 건수로 정확한 사유 분류의 한계 있음.
- Alpha: READ ONLY/ROLLBACK/ON_ERROR_STOP 적용. 전략명 + 보호 범위 제외이나 #634..637 명시 제한은 없음. H4 캐시 개수는 결측 코인 행이 나타나지 않는 한계가 있음.
- 통합본: 고정 A/B·C·Alpha ID와 보호 NOT BETWEEN 병행, 포지션/로그도 제외. 단일 SSH 임시파일 실행으로 stdin 소비 완료 후 bash 실행. 단일 READ ONLY/ROLLBACK 및 ON_ERROR_STOP. A/B 요약·상세, B/C 요약·상세·G8, Alpha 현황·종료성과·열린포지션·H4 900봉·최근신호, RUNNING LIVE/DYNAMIC 상태 출력. SavePath 지원.
- Windows PowerShell 5.1.26100.10248 ParseFile: 오류 0건. 실제 PostgreSQL 실행·운영 스키마 일치·출력 결과는 미검증(운영 접속 금지 범위 준수).

실행 예시(사용자 실행):
```powershell
.\scripts\ops\report_forward_weekly_prod.ps1 -SavePath docs/evidence/forward-weekly-report.txt
```
