# FD05 활성화 사전 검토 — 2026-12-17

## 결론
현재는 실행 보류 권고다. 05:50 비상정지 원인 규명과 별개로 이 스크립트는 Stage-C compose를 실제 변경하므로 현재 무변경 원칙과 충돌한다. 원인 규명, 재기동 영향 수용, compose 기준선 변경의 명시적 승인 후 별도 변경으로 진행해야 한다. 본 검토는 로컬 소스만 읽었으며 운영 접속·실행·보호 세션 데이터 열람은 0회다. 현재 세션 상태는 과제에서 제공한 사실이며 독립 확인하지 않았다.

## 검토 기준과 구문 검사
- 대상 활성화 스크립트의 최근 변경 f2e1e71d는 `git merge-base --is-ancestor f2e1e71d 2c6ec2ce` 종료 0으로 운영 소스 기준에 포함됨을 확인했다.
- stdin 수정 커밋 fb3537f9는 같은 검사 종료 1로 운영 기준에는 포함되지 않는다. 운영 배포 코드와 로컬 운영 도구의 버전을 혼동하면 안 된다.
- PowerShell Parser.ParseFile 오류 0개. 추출한 원격 bash 본문 2개를 실제 전달처럼 LF로 정규화하여 로컬 `bash -n` 검사 종료 0/0. 처음 CRLF 그대로 검사한 오류는 전달 전 정규화를 적용하면 사라졌다. 실행 검증·SQL 검증은 하지 않았다.

## 실제 변경과 검사 흐름
근거 경로의 약칭 A는 `scripts/ops/activate_fd05_watchdog_stagec_prod.ps1`, W는 `web-api/src/main/java/com/cryptoautotrader/api/service/ScheduledJobWatchdogService.java`다. 아래 A/W 근거는 각각 해당 파일:줄을 의미한다.

1. A:55 시간 가드는 04:50~05:50, 08:20~09:05, 09:50~10:15, 21:50~22:15와 매시 00~05분을 차단한다. 09:10 이후라는 날짜·최소시각 자체를 강제하지 않으며 ForceWindow 우회가 있다.
2. A:102 HEAD는 선택 인자이며 미지정이면 강제하지 않는다. short HEAD 문자열과 직접 비교하므로 `-ExpectedHead 2c6ec2ce`는 서버 short 길이도 일치해야 한다. A:110 바인딩 존재, A:116 unstaged tracked diff 허용 목록, A:138 compose SHA, A:145 digest 5줄·4종 값 존재, FD03/FD06 단일 줄, 키 부재·앵커 6칸 들여쓰기를 검사한다.
3. A:198 실자금 OPEN/CLOSING, 전체 미결 주문 6상태, 실자금 정산대기 합계 0|0|0 강제. A:213 V103 성공 1건. A:223 당일 KST BRIEFING_DAILY 성공 >=1, SCHEDULED/OK >=1, WATCHDOG_ALERT 전체 0건을 강제한다. 정확히 05:00·08:30 실행인지, 하루 24시간 축적인지는 보장하지 않는다. A:246 RUNNING 실거래 목록은 출력만 한다.
4. A:269 YES 후 20초 대기, A:291 거래 가드와 SHA만 다시 검사한다. 그 사이 HEAD·이력·앵커 변경은 재검증하지 않는다.
5. A:288 백업은 서버 `docker-compose.prod.yml.stagec-56283f2b`, 기존 백업 SHA가 맞으면 재사용한다. A:343 APENFT 앵커 다음에 `      SCHEDULED_JOB_WATCHDOG_ENABLED: "true"`를 삽입한다. .env/application.yml은 수정하지 않는다. Python은 파일 전체를 다시 쓰며 diff가 정확히 +1/-0인지 검사한다(A:350, A:360).
6. A:394 compose config 통과 후 새 SHA 출력, A:405 `docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend`로 backend를 재생성한다. 빌드하지 않으며 다른 서비스를 명시 재기동하지 않는다.
7. A:407 health UP 최대 120초, A:424 PID1 출력, A:428 환경 true 강제, A:436 기동 로그는 경고만, A:440 RUNNING 목록과 전체 모의 RUNNING 수 출력 후 완료 처리한다. PID1=java·#216/#95 상태·모의 개수는 assert하지 않는다. EMERGENCY_STOPPED는 목록에서 사라져도 성공할 수 있다.

검증 실패 중 Python 삽입/diff/config 실패만 compose 파일을 자동 복구한다(A:353,390,396). backend 재생성 이후 실패는 자동 원복하지 않으며 A:462의 수동 cp/sha256sum/up 명령을 안내한다. 파일 복구만으로 컨테이너 환경은 돌아가지 않는다. .stagec-f4c40a97은 FD03/FD06도 제거하므로 사용하지 않는다.

새 SHA는 `scripts/ops/deploy_incremental_to_prod.ps1:30` 기본값과 동기화해야 한다(A:468). 현재 계획·운영 실행 기준을 검색해 새 승인 기준으로 연결하되, 과거 고정 SHA·사전등록·백업 이름을 일괄 치환해서는 안 된다. 활성화 스크립트 기본 SHA(A:48)는 활성화 전 기준이므로 새 값으로 기계적으로 치환하지 않는다. 현재 과제에서는 어느 파일도 변경하지 않았다.

## 워치독 영향과 오탐
`web-api/src/main/resources/application.yml:127`은 enabled 기본 false, startup grace 기본 10분이다. W:78은 최초 10분 이후 10분 fixedDelay, W:92는 ApplicationReady 이후 10분 유예다. 두 유예는 단순 합산 보장이 아니라 겹칠 수 있다. 25분 후 확인은 운영 여유이지 최초 판정의 엄밀한 시각은 아니다.

W:104 브리핑 당일 성공 이력을 05:45부터, W:136 SCHEDULED/OK 건전성 이력을 09:00부터 검사한다. 누락·실패 미복구·재기동 경유 누락을 구분한다(W:185). 세션/주문 서비스 참조나 정지 호출은 없으며 직접 매매 개입하지 않는다. EMERGENCY_STOPPED 자체를 감시하지 않으므로 05:50 사건의 해결책이 아니다. 08:30 결과가 비정상이면 활성화 가드가 막히며 이후 경보도 정상 동작이다. 브리핑 부족도 마찬가지다. 당일 성공 1건이 있으면 후속 실패를 가릴 수 있다.

W:170 DB 날짜별 두 키로 성공 후 재발송 억제, 실패 포함 키당 하루 3회 제한이다. 정상 로그 영속 조건에서 두 작업 합계 최대 6시도/일이며 무한 폭주는 예상하지 않는다. DB 기록 실패·다중 인스턴스 경쟁까지 이 상한을 절대 보장한다고 해석하면 안 된다.

## 재기동 영향
`web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java:2678`은 기동 시 주문·포지션 reconciliation과 WebSocket 초기화를 수행한다. 재기동이 단순 감시 설정 적용만은 아니다. 같은 파일:2693은 미제출 PENDING을 FAILED로 정리한다. 같은 파일:605~641에는 EMERGENCY_STOPPED 복구 경로가 존재하고 제한시험 자동 재시작을 거절한다(:631). 따라서 모든 비상정지 세션에 대해 자동 복귀 경로가 전혀 없다는 단정은 금물이며 실제 #216 적용 분류 확인이 필요하다.

`web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java:443`은 기동 쿨다운 복원, :1030은 RUNNING 조회 기반 처리다. `web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java:824`은 RUNNING 세션 처리, :1589는 CLOSING 복원이다. 확인한 기동 코드에는 EMERGENCY_STOPPED를 일괄 RUNNING으로 바꾸는 처리는 없지만 모든 복구 이벤트 경로의 운영 안전성을 증명한 것은 아니다.

전향 모의 #607..633과 Alpha #6 4세션은 backend 중단 중 평가·시세 처리가 지연될 수 있다. DB RUNNING 유지와 무중단 평가는 다르다. 과제 제공 H4 기준 UTC 00/04/08/12/16/20은 KST 09/13/17/21/01/05시다. 09:20~09:40은 09:00 마감과 직접 겹치지 않지만 재기동 지연·복구가 다음 경계까지 이어질 가능성 및 기존 포지션 관리는 별도다. 정시 회피만으로 영향 0을 보장하지 않는다.

## 결함·개선 제안 (수정 안 함)
- A:85는 base64를 먼저 임시파일로 완전히 받은 뒤 bash 파일 실행·삭제하므로 stdin으로 bash 본문을 실행하다 docker exec가 후속 본문을 소비하는 패턴을 피한다. fb3537f9의 임시파일 방식과 취지는 같다.
- A:121 git diff만 보므로 staged 변경을 놓친다. cached diff와 HEAD 재확인 제안.
- A:424 PID1은 출력만, A:440 상태는 RUNNING만 출력한다. 비상정지를 기대 상태로 명시하고 대상 ID별 전후 상태 assert 제안. 보호 세션 포함 전체 모의 count 대신 승인 대상 ID만 조회하도록 변경 제안.
- A:48 고정 SHA와 임의 ExpectedComposeSha, A:49 ExpectedHead 입력은 원격 셸 문자열에 삽입된다. 정규식 검증 제안.
- 적용 뒤 자동 롤백 부재, 시간 가드의 승인 대기 후 재검사 부재, 당일 성공 이력만으로 실제 예정 작업을 판정하는 한계를 명시해야 한다.

## 사용자 절차 (현재는 1~3까지만, 이후는 승인·수정 후)
1. 로컬에서 `git rev-parse HEAD`와 `Get-FileHash scripts/ops/activate_fd05_watchdog_stagec_prod.ps1 -Algorithm SHA256`을 기록한다. 기대: 검토한 버전과 일치. 다르면 중단하고 재검토한다.
2. 05:50 사건 원인·재발 방지와 #216/#95 유지할 상태를 확정한다. 미확정이면 오늘 활성화를 연기한다. 08:30 자동 점검이 OK여도 원인 해결의 증명으로 사용하지 않는다.
3. compose 무변경 예외 승인과 새 SHA 동기화 담당을 확정한다. 현재 스크립트의 전체 paper count가 보호 세션 집계를 포함할 수 있으므로 대상 제한 절차를 먼저 확정한다. 이 조건이 없으면 스크립트 자체를 시작하지 않는다.
4. 승인된 개정본의 고정 명령을 09:20~09:40에 사용한다. 현행 명령 형태는 `powershell -NoProfile -File .\scripts\ops\activate_fd05_watchdog_stagec_prod.ps1 -ExpectedHead 2c6ec2ce`이며 지금 실행하라는 지시가 아니다. ForceWindow는 사용하지 않는다. ExpectedHead는 실제 short 출력 길이와 일치하도록 사전 검토한다.
5. 첫 연결 출력에서 APP_YML_BINDING_CHECK, MODIFIED_TRACKED_CHECK, DIGEST_5_CHECK, FD03_FD06_ENV_CHECK, ANCHOR_CHECK=OK, TRADE_GUARD=0|0|0, 당일 BRIEF/HEALTH >=1·WATCHDOG=0, FD05_ACTIVATION_PREFLIGHT_OK를 확인한다. 하나라도 다르거나 비상정지 원인이 남으면 YES를 입력하지 않고 종료한다.
6. 승인 조건이 모두 유지될 때만 YES. 기대: 백업 일치, DIFF_AND_INVARIANT_CHECK=OK, COMPOSE_CONFIG_QUIET=OK, NEW_STAGE_C_COMPOSE_SHA, Backend UP, 환경 true, PID1 java, enabled=true 로그. WARN·ERROR·누락·예상 외 상태는 완료 문구와 무관하게 중단·보고한다. 자동 재시도하지 않는다.
7. 대상 ID에 한정한 승인된 별도 점검으로 #216/#95는 합의한 EMERGENCY_STOPPED 유지, 모의 대상 RUNNING 유지 여부를 확인한다. 현행 스크립트 출력만으로 판정하지 않는다. 25분 뒤 경보·감지 로그와 앱 정상 상태를 확인한다. 원인 없는 경보를 억지로 지우지 않는다.
8. 실패 시 A:462의 고정 롤백 원문과 백업 SHA를 먼저 검토하고 승인된 복구를 수행한다. 추가 재기동이 발생하므로 즉흥 반복은 금지한다. 보고: 실행 시각·코드/스크립트 해시·서버 HEAD·전후 compose SHA·백업 경로·각 가드·전후 대상 상태·재기동 시간·경보 결과·오류 및 롤백 여부. 비밀 환경값과 보호 세션 자료는 보고하지 않는다.

## 12-18 보완

수정 제출이며 운영 실행 승인이 아니다. 기준 `6d5dbefe`에서 스크립트와 로컬 정적 검증만 변경했다. SSH·운영 DB·실제 API 접속, 활성화/배포 스크립트 실행, 보호 세션 데이터 조회는 0회다. PAPER 동작·N03·Stage-C compose는 변경하지 않았다. 위 기존 검토의 A:줄은 당시 버전의 근거로 보존하며 아래 근거는 수정본 기준이다.

- `scripts/ops/activate_fd05_watchdog_stagec_prod.ps1:50`의 새 인자는 `-ExpectLiveIds`, `-ExpectLiveStatuses`, `-ExpectDynamicIds`, `-ExpectDynamicStatuses`다. 각 종류의 ID와 상태를 하나 이상 같은 개수로 반드시 명시한다. 순서대로 대응하며 기본 기대 상태는 없다. 누락·중복 ID·숫자 외 ID·허용 형식 밖 상태는 첫 SSH 전 실패한다(:63). SHA/HEAD도 셸 삽입 전에 제한하고 개행을 거부한다(:60).
- 공통 상태 검증(:124)은 지정 ID의 존재와 status 일치를 읽기 전용 SQL로 assert한다. 사전 점검(:296), 적용 직전(:352), 재기동 뒤(:491) 수행하며 하나라도 누락/불일치이면 완료하지 않는다. 다른 RUNNING 세션의 부재까지 보증하는 검사는 아니다.
- tracked 검사에 cached diff를 포함했다(:172). PID1이 java가 아니면 실패한다(:475). 기존 health UP 확인은 유지했다. YES 및 20초 대기 뒤 시간 가드를 재검사한다(:318). 보호 PAPER는 조회 결과에 넣지 않으며 모의 RUNNING 집계는 `id NOT BETWEEN 522 AND 587` 조건으로만 출력한다(:495).
- 적용 전 상태 실패는 exit 30, 재생성 명령 실패는 exit 41로 구별한다. 재기동 뒤 자동 롤백은 없다. 실패 안내(:508)는 적용 전 중단, 재기동 전 파일 복구 시도, 재기동 이후/단계 불명 오류를 구분한다. 기존 `cp -p docker-compose.prod.yml.stagec-56283f2b docker-compose.prod.yml && sha256sum docker-compose.prod.yml && docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend` 원문을 보존했다. 추가 재기동 승인과 백업 SHA 확인 후에만 사용하며 `.stagec-f4c40a97`은 사용하지 않는다. 전송 실패는 적용 단계를 단정할 수 없다.

사용 예시(형태 설명 전용, 현재 실행 금지):

```powershell
powershell -NoProfile -File .\scripts\ops\activate_fd05_watchdog_stagec_prod.ps1 -ExpectedHead 2c6ec2ce -ExpectLiveIds 216 -ExpectLiveStatuses EMERGENCY_STOPPED -ExpectDynamicIds 95 -ExpectDynamicStatuses EMERGENCY_STOPPED
```

실제 유지보수 창에서는 검토된 서버 HEAD와 새 세션 등록 순서에 맞춰 대상 ID·기대 상태를 새로 확정해야 한다. 여러 ID/상태는 PowerShell에서 `-ExpectLiveIds @('216','새ID') -ExpectLiveStatuses @('EMERGENCY_STOPPED','RUNNING')` 형태로 같은 순서로 전달한다(새ID는 숫자로 치환). 기존 §사용자 절차 4의 인자 없는 명령은 개정본에서 누락 오류로 중단한다. ExpectedHead는 여전히 서버 `git rev-parse --short HEAD`의 길이와 맞춰야 한다.

검증 명령: `powershell -NoProfile -File scripts/ops/test_fd05_activation_static.ps1`. 수정본 결과는 `Parser.ParseFile: errors=0`, 로컬 검증 **14건 통과/0건 실패**, LF 추출 원격 bash `bash -n` **2/2 통과**다. 운영 진입점 대신 AST에서 순수 입력 변환 함수와 문자열 대입만 추출하며 가짜 ssh도 실행하지 않는다. UTF-8 BOM을 두 ps1 모두 유지했다. `git diff --check` 종료 0. 해당 범위의 기존 전용 테스트는 파일 검색에서 발견하지 못했으며 새 검증을 실행했다. 실제 SQL·Docker·상태 전이·시간 경계의 실행 검증은 하지 않았다.

검증 도중 첫 테스트 파일의 BOM 누락으로 Windows PowerShell 파싱 실패, 이어 bash 문자열 연결의 개행 누락으로 `bash -n` 실패를 발견했고 각각 수정 후 위 명령을 통과했다. 이를 운영 실행 검증으로 해석하지 않는다. 당일 성공 이력만 확인하는 기존 한계와 승인 후 원격 연결/검사 중 시간 경계를 넘을 가능성은 남는다.

수정 후 대상 스크립트 SHA-256: `f098c284bd978ecee4716db16a41a89ec2053428116c248eaf974dcaf358be4b`.


## 12-18 운영 실행 중 정정

- **실행 형식:** 위 예시의 `powershell -NoProfile -File ... -ExpectLiveIds @('216','새ID')` 형식은 틀렸다. `-File` 호출은 배열 인자를 낱개 문자열로 넘겨 `SshPort`에 `CREATED`가 바인딩되는 오류가 났다(SSH 전 중단, 서버 무변경). 현재 PowerShell 창에서 `.\scripts\ops\activate_fd05_watchdog_stagec_prod.ps1 -ExpectLiveIds 216,217 -ExpectLiveStatuses EMERGENCY_STOPPED,CREATED ...`처럼 직접 부른다.
- **회귀 결함:** 12-18 보완에서 Flyway V103 확인의 bash `grep -E '^[0-9]+\z'`가 들어갔다. `\z`는 PowerShell 정규식 문법이라 grep은 일치하지 않고, `set -euo pipefail`로 메시지 없이 `exit 1` 했다(TRADE_GUARD 직후 사전 점검 중단, 서버 무변경). 원본처럼 `'^[0-9]+$'`로 고쳤다. 정적 시험은 `bash -n` 구문만 봐서 놓쳤다.
