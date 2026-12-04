# Codex core 체크포인트 — 총괄 직접 개입 후

## 완료된 단계

같은 C1 실패를 반복해 총괄이 예약을 잠시 비활성화하고 idle을 확인한 뒤 직접 수정했다. 원래 실패 offline-gate-r2/r3와 이전 구현은 보존했다. 운영 호출·설정·임대·세션·주문·배포0이다.

- claim_once.strict_json이 JSON 소수를 Decimal로 보존하게 수정했다. float 변환이나 오차 허용으로 단언을 약하게 하지 않았다.
- 배치 r01/r0/r00과 달력에 없는 날짜를 생성 전에 거절한다. Claude a61a77e6의 R1/R2를 보완했다.
- HOLD/error는 전체 원문 각각의 해시를 manifest에 묶고, 두 JSON의 의미가 같아야 한다. 줄바꿈/인코딩 표현까지 같아야 한다는 잘못된 가정은 제거했다. false를0으로 바꾼 오류 파일은 별도 타입 검사로 거절한다.
- 이전 배치의 최초 임대 파일은 정확한5필드·DYNAMIC:94·TTL90정수·first_grant=true·이전boot·소비~HOLD 시각 연결을 확인한다.
- ADMITTING/OBSERVING phase는 최초 임대 근거와 PID 연결이 실제로 맞는 경우만 수용한다. 부모 phase를 고치지 않는다.
- REAL 모드를 독립 expected/관측값 양쪽에서 확인한다. PAPER/null/unknown은 거절한다.
- 기본20/20·통합10/10 통과, 외부 호출0. 테스트 및 ROOT_RESULT/ROOT_SHA256SUMS를 참조한다. 같은 입력을 이유 없이 다시 돌리지 않는다.

## 다음 작업 우선순위

1. C1은 **아직 전체 완료가 아니다.** prepare/preflight의 소비 부모 경로를 독립 고정 절대경로에 연결하고, 상대/다른 부모·정션/심볼릭링크를 거절하는 호출부 계약을 구현한다. 현재 부품만으로 임대를 부여하지 않는다.
2. Claude R4/R5: 게이트 예외와 receipt 쓰기 실패에서 소비 흔적을 보존하고, 호출자가 분류를 놓치지 않게 한다. 새 반례/대조군을 먼저 추가한다. 실패한 표지를 지우거나 재시도하지 않는다.
3. 실제 러너 연결은 별도 후보로만 한다. 사용자 직접 최초 임대·현 상한/표지 보존·무보유/미결0·첫 부여 직전 재확인·기록실패 거절 계약을 유지한다. 현재 주말 예약 작업자에게는 운영 실행 권한이 없다.
4. C1이 외부 실제 운영 자료/결정에만 의존하면 후보를 명확히 미적용으로 고정하고 C2~C4 독립 작업을 진행한다. 의미 있는 작업이 남아 있는데 회신만 하고 끝내지 않는다.

## 매 실행 종료 전에

통과 여부와 무관하게 이 체크포인트에 원인·수정 파일·실행한 시험·실패/skip·다음 명령을 남긴다. 후보/실패 근거를 구분해 자기 브랜치에 소규모 커밋·일반push한다. 커밋하지 않으면 Claude는 새 범위를 검토할 수 없다. main과 다른 작업 사본은 수정하지 않는다. 지시를 다른 에이전트에게 직접 재전송하지 않는다.

## 2026-12-04 재개 결과 (진행 중)

- 기점 e685b234·ROOT_RESULT 확인. Decimal/HOLD 의미 계약 보존. 41ce5032로 C1 고정부모·소비후실패분류·9337be91의 PID/시각 반례 수정, 일반push 완료.
- prepare/preflight는 독립 expected_parent 필수. 상대/다른/비정규 경로·조상 symlink/Windows reparse 거절. 긴 canonical 절대경로를 핀해야 한다. 적대적 FS 교체경쟁 해결 주장은 없음.
- 소비후 record/approval/post_claim_gate/receipt 실패는 ClaimFailure(stage,consumed=True,folder), 원인예외 보존. 새 검토 a93b76f7에 따라 KeyboardInterrupt도 분류, mkdir 오류는 consumed=None(불명·자동재시도금지). Q5는 독립시험에서 미확인이나 새 mkdir 거절시험을 직접 추가했다.
- r4=37 중 실패1/오류3(Windows 짧은 임시경로·CRLF), r5=37성공/실패0/skip0. r6=40 중 오류1(시험 kernel UUID 형식 불일치), r7=42성공/실패0/skip0·종료0. 실패로그 보존, 기존 socket/subprocess 차단 유지. r5 PowerShell 파이프 종료1은 stderr 포장이고 unittest 본문OK; r7은 원시 자식 종료값을 수집했다.
- 파일전용 runner_candidate는 prepare→최초부여직전 preflight를 보존 r9 Keeper 콜백에 연결했다. 성공해도 OFFLINE_ONLY 거절을 반환한다. GET은 대역1회·POST0·그후Keeper정지 확인. 실제 러너 설치/실제 최초임대·원자적서버인수는 미구현·운영사용금지.
- C2: 고정 bf2514f5a 실제 처리기/캐시 추출 대역으로 재통과공백 확인. false 반환 가설은 실제 비동기실패경로와 달라 미채택. HYPOTHETICAL-NOT-ACCEPTED.patch 적용금지. 기존 H2와 네트워크격리 확장이 있어 별도 자기소유 임시소스에서 실제 주문엔진 명시적거절→복원 시험 진행 중. c2/H2_SCRATCH.json·h2-before-build.txt 참조.
- C3: 고정 main의 v2/A2 원천해시만 연결, 새 scan 원천없어 동일집계 재생성0. C3_GAPS.md에 입력/판단/승인/제출/체결/정산·기간/세션과 미수집필드 기록.
- 다음: H2 자식프로세스 결과회수→확인된 실제반례만 최소수정후 직접영향검증→확정 후보의 C4 필요검증1회. 새 서버자료는 별도담당 영역. 운영·SSH·운영DB·거래소·임대·세션·주문·배포 호출0. 전체완료아님·WEEKEND_DONE 미생성.
- 앞 41ce5032의 추가 체크포인트 한국어가 PowerShell→Python 파이프 인코딩으로 손상돼 이 절로 바로잡았다. 기존 총괄 원문은 고정 e685b234 블롭에서 보존했다.

## C2 직접반례·후보와 C4 실행 중 (2026-12-04 19:35 KST)

- c2/h2-before.xml: 실제 H2/주문엔진 명시적거절→FAILED→OPEN복원 뒤 보호선재통과 점검누락1실패·skip0·외부차단시도0을 확인했다.
- c2/rollback-protection.patch: 고정 bf2514f5a의 재결속 성공/기존감시코인2경로에 runAfterCommit(rtCheckLastMs.remove)2줄만 추가. false-return 가설패치는 계속 미채택이다.
- h2-candidate.xml=24성공/실패0/skip0·외부차단시도0. 새3건(커밋후점검·복원롤백보존·UNKNOWN중복방지)+기존21대조군. 최종전체시험에서는 복사된21개를 제거해 원래클래스와 중복시키지 않았다.
- C1 runner 보고보완: preflight 실패사유가 Keeper의 generic 예외로 사라지지 않게 거절문자열과 last_failure에 보존. prepare receipt 실패 stage/consumed도 보존. 변경된 직접영향4건 r8 성공·실패0·skip0(기존전체42를 반복하지 않음).
- C4 고정운영소스+패치의 web-api 전체검증/bootJar1회가 실행중이다. run_c4.py 자식 session55718, 자기소유 test JVM14544/Gradle4744(다른 Java PID 건드리지 않음). 19:34 Thread.print1회에서 Test worker가 BigDecimal/백테스트를 실제계산중임을 확인. c4-full-build.txt·C4_EXIT.json 생성여부를 먼저 확인하고 같은 전체검증을 재시작하지 않는다. collect_c4.py는 종료뒤1회 실행.
- Docker 로컬이미지목록 읽기만 수행. 운영Dockerfile의 Java17런타임베이스가 없어 이미지생성0,다른이미지/컨테이너조작0. 이미지핀·실제인수/최초임대는 별도결정. REVIEW_CANDIDATE.md 참조.

## 독립검토 e2ce5949 반영 (C1 후속)

- G6: r9 Keeper는 pregrant의 거짓값을 통과로 해석한다. 원본 r9는 보존하고, FileOnlyRunner.attach_offline_keeper에 GET전용 API 어댑터를 추가했다. 정상콜백과 실수로None인콜백 모두 실제 API POST0. None 대조군은 Keeper 내부 POST시도1이 어댑터에서 차단돼 RENEW_CALL_FAILED이며 외부연결시도와 구분한다. 운영연결금지 유지.
- G7: 소비후 KeyboardInterrupt/SystemExit는 원래 BaseException에 stage/consumed/folder·중단메모를 붙여 그대로 전파한다. Refused/Exception 처리기가 Ctrl+C를 삼키지 않는다. 일반기록/게이트예외는 ClaimFailure 분류 그대로다. prepare의 last_failure에도 같은메타데이터가 남는다.
- 변경직접영향4건 runner-guard-r9.txt 성공/실패0/skip0. 기존r7·r8 결과를 대체하지 않고 추가범위로 연결했다. C2 고정후전체검증은 재시작하지 않고 계속 회수중.


## C4 ?? ?? ??

- C4? 1? ?? ??, `c2/C4_EXIT.json`, `C4_RESULT.json`, `c4-full-build.txt`, `c4-net-guard.txt`? ????. `bf2514f5a + rollback-protection.patch`, `:web-api:test :web-api:bootJar --offline --no-daemon`, ??1.
- XML?? 1,633 tests: ??1491, ??2, ??0, skip140. ? ??? `CapitalPoolRegistrationTest`, `SupervisionLeaseConfigTest`? ?? ????? ?? `docker-compose.prod.yml`? ??? ??/??? ?? ???. ?? ??? ??? ??? ?? ??? ????? ???. 248 XML ??.
- ?? ???? ??, ?? ????0. ?? ???/JNDI ??? NET-GUARD ?? ?? ??. ??/??? ??0.
- bootJar ???? ?? ??? ???? ??? ???? ?? ?? ??? ???: SHA `7adadf37513ff6929456176ab00e55ae8b2c5775aa66d36fabd0a234ce241fe1`, 90,951,610 bytes. ?? Runtime base ??? ??? ?? ???0. ???? ?? ? C1 ????? ?????? ????.
- ?? ???? ? ?? e2ce5949?? G6/G7 ????? ??. ??? 5a8b5160? ??? Claude ?? ??? ?? ?? ???. C1? ????/???? ???? ??, ????????? ? ?????? ?? ??? ???.
- C2 ????? 24/24 ??? ?? H2 ??+?? ??. C2 ?? ??? ?? ??? ? ???? ? ??? ????? ???? ???.
- C3? ???? ???? ??. ? ?? ?? ??????? ?? ?? ?? ??.
- ?? ?? ????? ?? ??? ?? ???. WEEKEND_DONE ???. ??? C1 ?? ?? ? ??? ?? ??? ??, C2 ?? ??/?? ?? ??, C3 ?? ???? ???. ???23?/???07:30 ?? ??? ?? ? ??.
