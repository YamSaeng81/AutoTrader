# 주말 자동 독립검토 — Claude 보조 (12-04~12-07 08:00)

Codex 70 / Claude 30 분담에서 Claude는 보조 검토만 맡는다. 이번 검토는 Codex core 브랜치 `YamSaeng81/catwk-core-1204`에 커밋된 변경만 다룬다. 운영 서버·SSH·DB·계좌·임대·세션·주문·배포·핀·cron·텔레그램 호출은 0회다. 가짜 SSH나 가짜 REST도 쓰지 않았다. 시험은 임시 로컬 폴더와 합성 JSON만 사용했고, 시험 중 socket 연결을 차단했다. A2~A4(자료계약·전략검토)는 수동 세션이 맡으므로 여기서 하지 않는다.

## 회차1 — core 25015467 `maintenance-claim-candidate-20261204` (16:49~16:52 KST)

- 고정: core HEAD = `2501546759ae8485846c06a389d794ad23073615`. Codex SHA256SUMS 7개가 모두 일치했다(`claim_once.py` 7645f897…).
- Codex 17시험을 직접 다시 실행했다: 17/17 OK이고, 시험별 판정이 원본 `test-claim.txt`와 같다([재실행 원문](test-codex-claim-rerun.txt)).
- 독립 시험 16건([review_claim.py](review_claim.py), [원문](test-review-claim.txt))은 rc=0이다. 이 중 Repro 6건은 **통과하면 반례가 재현됐다는 뜻**이고, Control 10건은 통과하면 주장한 성질이 성립한다는 뜻이다. 시험은 대상 파일의 해시가 고정값과 다르면 시작하지 않는다.
- Codex core 작업 사본에 커밋되지 않은 `offline_gate.py`가 있다. 커밋 전 작업물이므로 검토하지 않았다.

### 수용된 성질 (Control 통과)

정수·`.0`·`.000000` 표기는 같은 표지로 경쟁한다. 승인 창 3600초 정각은 허용되고, 3600.000001초는 거절된다. 현재 시각이 만료 시각과 같으면 거절되고 승인 시각과 같으면 허용된다. float·7자리 소수·공백/개행·아랍 숫자·None 시계는 표지를 만들기 전에 거절된다. 실행 시각의 유니코드 숫자도 거절된다. 게이트가 표지 전에 예외를 내면 표지가 생기지 않는다. 게이트가 받은 dict를 바꿔도 표지 식별에 영향이 없다. bytes 하위클래스·str·bytearray는 거절된다. spawn 방식 **8개 실제 프로세스** 경쟁에서는 1개만 성공하고 7개가 ALREADY_CONSUMED였다. 승인 칸이 추가되거나 빠지면 거절된다.

### 반례·전제 (심각도는 이 부품을 단독으로 본 기준)

| ID | 심각도 | 반례 / 전제 | 재현 | 대조군 | 제안(구현은 Codex) |
|---|---|---|---|---|---|
| R1 | **중** | 배치 정규식 `r[0-9]{1,2}`가 `r1`과 `r01`을 모두 받는다. 그래서 같은 이전 실행(같은 started_epoch)에 대해 서로 다른 표지 2개가 만들어지고 영수증 2개가 발급된다. 실행 시각 표기 차이는 정규화했지만 배치 이름 표기 차이는 정규화하지 않았다. 문서에 나오는 실제 이름은 모두 r1~r9 형태다. | `test_R1` | Codex `test_equivalent_epoch_text…`(시각 정규화), 같은 이름 재사용 → 거절 | 앞자리 0을 거절(`r(0\|[1-9][0-9]?)`)하거나 정수로 정규화한다. 가능하면 식별 키를 이름이 아니라 실제 실행 식별값(prior_boot + 실행 시각)에 묶는다. |
| R2 | 하 | 날짜 `2026[0-9]{4}`가 달력에 없는 날짜(`20261399`)도 받는다. | `test_R2` | 정상 날짜 | 엄격한 날짜 파싱 |
| R3 | 전제 | 부모 폴더가 다르면 표지 공간도 따로라서 같은 승인으로 영수증이 2번 나온다. 상대 경로를 주면 현재 작업 폴더에 따라 부모가 달라진다. README의 "이 이름공간 안" 전제와 일치한다. | `test_R3` | 같은 부모 → 거절 | 러너가 고정 절대경로 하나만 쓰게 하고, 그 경로를 검토 핀으로 고정한다. |
| R4 | 하 | 표지를 만든 뒤 두 번째 게이트가 예외를 내면 `Refused`가 아닌 원래 예외가 그대로 나가고 표지는 소비된다. 설계상 fail-closed는 맞다. 다만 호출자가 `Refused`만 잡으면 예외 분류가 빠진다. | `test_R4` | `test_C6`(표지 전 예외 → 표지 없음) | 러너 연결 시험에 "Refused 외 예외 = 소비됨·영구 중단" 분기를 포함한다. |
| R5 | 하 | `receipt.json` 쓰기가 실패하면 record/approval만 남고 영수증 없이 소비된다. 설계와 일치하지만 Codex 시험은 첫 쓰기 실패만 다룬다. | `test_R5` | Codex `test_failure_during_write…` | 영수증 없는 소비 상태를 사람이 읽을 수 있는 상태(수동 판정 대기)로 러너가 보고한다. |
| R6 | 하 | 이전 실행의 started_epoch가 승인 시각이나 현재 시각보다 미래여도 이 부품은 허용한다. 실제 일치 여부는 게이트 몫이라고 README가 밝혔다. | `test_R6` | — | 게이트 연결 시험에 "미래 실행 시각 → 거절"을 포함한다. |

추가 전제(시험 없음, 주장 아님): Windows에서는 mkdir/파일 mode 0o700·0o600이 효과가 없다. `is_symlink()`는 디렉터리 정션을 잡지 못한다. 운영 대상이 Linux 서버라면 영향은 제한적이다. 신뢰 부모 경로 전제(README)에 포함된다.

판정: **부품 후보로서 승인 소비 1회·마이크로초 정밀도·스레드/프로세스 동시성·기록 실패 뒤 소비 유지는 수용한다.** R1은 "같은 이전 실행을 한 번만 소비한다"는 이 부품의 핵심 주장을 표기 차이로 깨므로, 러너에 연결하기 전에 Codex의 보완이 필요하다. 운영 설치 근거가 아니다.

## 2회차 — core e685b234 (92d6a70f+e685b234 범위, 2026-12-04 19:30 KST)

범위: claim_once.py(parse_float=Decimal, 배치 r0·날짜 검사), offline_gate.py(신규), test_*.py. 운영 접촉 0, 파일·합성 시험만.
Codex 시험 재실행: claim 20/20, gate 10/10 통과(`test-codex-e685-rerun.txt`), ROOT_SHA256SUMS 7/7 일치(CRLF 제거 후).
독립 시험 `review_gate_e685.py`(Codex fixture 재사용, 대조 2 + 반례 3, 15/15 실행 OK, `test-review-gate-e685.txt`):

| ID | 심각도 | 반례 | 재현 |
|---|---|---|---|
| G1 | low | `pid.txt`를 `int()`로 읽어 `" 123\n"`, `"+123"`, `"0123"` 모두 수용 — 비정규 바이트가 PID 연결로 통과 | test_Q1 |
| G2 | low | `phase.json` observer_pid를 float(예: 123.0)로 바꿔도 `==` 비교라 수용(type 검사 없음, bool도 동일 위험) | test_Q2 |
| G3 | low(fail-closed) | hold/error `at` 형식 오류 시 `Refused`가 아닌 `ValueError`가 그대로 나감 — 호출자가 Refused만 처리하면 사유 기록 누락 | test_Q3 |

대조: 기준 입력 수용(C0), error.json sid 94.0 거절(C4). 전제: 실제 runner/임대/I-O 연결은 미구현이므로 위 반례는 후보 부품 수준이다. 수정은 Codex 담당.

## 3회차 — core 41ce5032 (e685b234..41ce5032, 2026-12-04 19:40 KST)

범위: claim_once ClaimFailure 분류·gate 예외 감싸기, offline_gate canonical PID·phase PID 타입·Refused 감싸기, fixed_parent. 운영 접촉 0.
Codex 재실행: claim 22/22, gate 15/15 OK(`test-codex-41ce-rerun.txt`). 2회차 G1~G3는 수정됨(G1 정규식, G2 type int, G3 GATE_EVIDENCE_OR_OBSERVATION_INVALID).
독립 시험 `review_41ce.py`: 5건 중 4 ok, 1 FAIL(원문 `test-review-41ce.txt` 보존).

| ID | 심각도 | 내용 |
|---|---|---|
| G4 | low(fail-closed, 운용 주의) | Windows 8.3 짧은 경로(`C:\Users\SANGJO~1\...`)를 parent/expected로 주면 resolve 불일치로 `CLAIM_PARENT_UNCONFIRMED` — 이 PC의 TEMP가 이 형식이므로 고정 경로는 긴 이름으로 핀해야 함 |
| G5 | low | `KeyboardInterrupt` 등 BaseException은 `except Exception`을 통과해 ClaimFailure로 분류되지 않음(소비 폴더가 남는데 stage 미기록) |
| Q5 | 미확인 | mkdir PermissionError 분류 탐침은 내 시험 구성 문제로 그보다 앞에서 Refused가 나서 반례 아님/미확인. 단언을 바꾸지 않고 FAIL로 남김 |

대조: 긴 경로 수용(C1), 불일치 거절(C2).

## 4회차 — core f326406c (41ce5032..f326406c, 2026-12-04 19:50 KST)

범위: mkdir OSError→ClaimFailure(consumed=None), BaseException 분류, runner_candidate.FileOnlyRunner, r9 lease_keeper pregrant 연결 시험. 운영 접촉 0.
Codex 재실행: claim 24/24, gate 18/18 OK(`test-codex-f326-rerun.txt`). 3회차 G5 수정됨, Q5는 Codex 시험으로 덮임(mkdir stage, consumed=None). G4(8.3 경로)는 운용 주의로 유지.
독립 시험 `review_f326.py`(Codex RunnerBoundary 3 + 내 3, 6/6 OK, `test-review-f326.txt`):

| ID | 심각도 | 내용 |
|---|---|---|
| G6 | medium(설계 전제) | r9 Keeper.pregrant 계약은 "반환값이 거짓이면 통과" — 지금 차단은 FileOnlyRunner가 비어 있지 않은 문자열을 **반환**하는 것에만 의존한다. 이후 실제 러너가 preflight 통과 후 None/''을 반환하면 POST까지 간다(test_Q7에서 POST 1회 재현, 합성 api). 실제 최초 부여 연결 전에 "명시적 허가 토큰만 통과" 형태로 바꾸거나 POST 직전 별도 확인 필요 |
| G7 | low | claim_once가 BaseException(KeyboardInterrupt/SystemExit)을 ClaimFailure(RuntimeError)로 바꾼다 → `except Refused`/`except Exception` 호출자가 Ctrl+C를 삼킬 수 있음. 분류는 맞지만 재발생 의미 손실 |

대조: 러너 문자열 반환 시 POST 0(C1), preflight 거절 시 POST 0(C2).

## 5회차 — core f1fb6fbf (f326406c..f1fb6fbf, 2026-12-04 20:00 KST)

범위: runner_candidate 실패 기록/preflight 예외→반환 문자열, C2 손절 후보(`weekend-auto-core-20261204/c2/rollback-protection.patch`, 고정 bf2514f5a, DynamicTradingService sha256 427c4862… 내가 직접 추출해 일치 확인). C3_GAPS는 문서 정리라 A2~A4 중복 방지로 제외. 운영 접촉 0.
Codex Python 재실행: `test-codex-f1fb-rerun.txt`. Java H2 회귀(h2-candidate.xml 24/24)는 **재실행하지 않음(skip)** — Gradle 오프라인 빌드 비용이 크고 Codex 원문이 보존돼 있어, 아래는 원본 대조 정적 검토다.

| ID | 심각도 | 내용 | 근거 |
|---|---|---|---|
| G8 | medium(동등성) | 같은 실패 매도→OPEN 롤백 경로가 LIVE `reconcile`(LiveTradingService:2944-2951, 2914-2915, 2961)에도 있고 `rtStopLossLastCheckMs` 5초 간격(:3507-3510)도 같은데 후보는 DYNAMIC만 고친다. 세 엔진 동일 로직 원칙 위배 가능. LIVE에서 같은 반례가 나는지는 **미확인**(시험 없음) | 정적 대조 |
| G9 | low | 패치의 첫 경로("이미 이 코인 감시 중" return)는 부분체결 재결속(:3337)·타임아웃 롤백에서도 불려 간격표지를 지운다 — 추가 점검 1회뿐이라 반복 매도 위험은 낮으나, h2 시험은 FAILED 경로만 덮고 부분체결·타임아웃 경로 대조군은 없음 | :3008/3040/3051/3337 |
| G10 | low | `runAfterCommit`은 동기화가 없으면 즉시 실행(:2058-2061). 현재 reconcile은 @Transactional이라 커밋 뒤 실행되지만, 비트랜잭션 호출자(부분체결 경로 상위가 다르면)는 커밋 전 제거 → 롤백 시 간격 보존 계약이 깨짐. 호출 상위 트랜잭션 여부 미확인 | :2988-2990 |
| G6' | medium 유지 | runner가 preflight의 모든 예외를 반환 문자열로 바꿔 keeper 거짓=통과 계약에 계속 의존. 지금은 항상 비어있지 않은 문자열이라 POST 0. BaseException도 삼킴(G7 확장: Ctrl+C가 거절 문자열로 바뀜) | runner_candidate.py |

반례 재현은 G6만 4회차 test_Q7로 있음. G8~G10은 정적 근거·미확인으로 남긴다.

## 6회차 — core 5a8b5160 (f1fb6fbf..5a8b5160, 2026-12-04 20:10 KST)

범위: G6 대응 `attach_offline_keeper`(GET 전용 api 어댑터), G7 대응(BaseException에 stage/consumed 붙여 그대로 전파). 운영 접촉 0.
Codex 재실행: claim 24/24, gate 20/20 OK. r9 lease_keeper의 쓰기 경로는 `self.api` 하나뿐(:92,:111)임을 확인 → 어댑터는 현 keeper에 대해 유효. G6·G7은 **오프라인 범위에서 해소**로 본다(운영 연결 시 재검토 필요).
독립 시험 `review_5a8b.py` 7/7 OK:

| ID | 심각도 | 내용 |
|---|---|---|
| G11 | low(증거 의미) | 어댑터 차단 시 keeper는 `RENEW_CALL_FAILED`, `api_post_called=True`, alert `LEASE_RENEW_FAILED`, halted=None으로 기록 — 실제 POST가 없었는데 lease.jsonl은 "POST 호출됨/갱신 실패"로 남고 HALT도 안 돼 매 tick 재시도·경보가 쌓인다(test_Q8). 판독자가 외부 호출로 오인할 수 있음 |
| G12 | low(전제) | 어댑터는 `keeper.api` 속성 교체라 attach 뒤 누가 `keeper.api`를 다시 바꾸면 우회된다(test_Q9, 합성 api에 POST 도달). 오프라인 전용 전제라 low |

대조: falsy 콜백에서 실제 api POST 0(C1).

## 7회차 — core a88beba3 (5a8b5160..a88beba3, 2026-12-04 22:10 KST)

범위: C4 전체 검증 기록(bf2514f5a + rollback-protection.patch, 코드 변경 없음). Codex 작업 사본 산출물은 **읽기만** 했다(해시·zip 집계). 운영 접촉 0. 같은 27분 전체 빌드는 재실행하지 않음.

확인(대조):
- jar `7adadf37…41fe1`(90,951,610B), test-results.zip `e222a668…bdc` — C4_RESULT.json과 일치.
- jar 안 DynamicTradingService.class에 `lambda$reattachRolledBackPosition$38~40` 3개 — 원본 1개(balanceUpdater) + 패치 runAfterCommit 2개로 패치 포함과 일치. bootJar는 test보다 먼저 실행돼 시험 실패와 무관하게 생성됨(로그 :19 vs :27).
- zip XML 집계 248파일/1633 tests/140 skip/2 fail — C4_RESULT와 일치.

| ID | 심각도 | 내용 |
|---|---|---|
| G13 | low(근거 정합) | Gradle 요약은 `1620 tests completed, 2 failed, 127 skipped`(c4-full-build.txt:182)인데 XML 집계는 1633/140 — 차이 13건이 모두 skip. 같은 표시명 suite 중복 1건(v1.155 §4-2 실시간 점검 간격) 확인. 원인(중첩 클래스 이중 집계 vs 이전 회차 잔존 XML) **미확인**. 성공 수 1491 산정은 XML 기준이라 Gradle 기준과 다를 수 있음 |
| G14 | medium(전제) | 실패 2건(CapitalPoolRegistrationTest, SupervisionLeaseConfigTest)은 임시 추출 폴더에 `docker-compose.prod.yml`이 없어서다 — 환경 원인이 맞지만 그 결과 **운영 compose 환경변수 ↔ @Value 결속(임대 설정 포함) 검증이 이 후보에서 한 번도 통과하지 않았다**. 배포 후보 판정 전 compose 포함 재실행 필요 |
| G15 | low | compileJava UP-TO-DATE — 이 회차는 이전 컴파일 산출을 재사용. 위 lambda 확인으로 패치 포함은 간접 확인했으나 source→class 직접 해시 결속은 없음 |

열린 항목: G8(LIVE 동등성, medium), G9, G10, G11, G12, G14.

## 8회차 — core 585a1adf (2026-12-04 22:30 KST)

변경은 CHECKPOINT.md 문서뿐(코드·시험 변경 0). Claude 7회차 G6~G15 요약이 원 판정·심각도와 일치하고 약화·누락 없음을 대조했다. 새 시험 없음(반복 금지). 열린 항목 그대로: G8, G9, G10, G11, G12, G13, G14, G15.

## 9회차 — core 63ae2996 (585a1adf..63ae2996, 2026-12-04 22:55 KST)

범위: runner `tick_offline` 결속 검사(G12 대응). Codex 재실행 claim 24/24, gate 21/21 OK. 독립 `review_63ae.py` 7/7 OK.

| ID | 심각도 | 내용 |
|---|---|---|
| G16 | low(시험 범위 약화) | 기존 `test_falsy_callback_cannot_bypass_offline_write_guard`의 단언(직접 `keeper.tick`에서 어댑터가 POST 차단, calls==['GET'])이 `tick_offline` 결속 거절로 **교체**돼, 어댑터 자체 방어를 직접 검증하는 Codex 시험이 사라졌다. 내 대조 test_C1로 어댑터 차단은 여전히 유효함을 확인(직접 tick → calls ['GET']) — 원래 단언은 유지·추가하는 편이 맞다 |
| G17 | low(전제) | 결속 검사는 tick 시작 시 1회. tick 중 콜백(합성 GET 부작용)이 `keeper.api`/`pregrant`를 바꾸면 POST 도달·granted_once=True(test_Q10). docstring이 동기화 아님을 명시했고 오프라인·합성 전제라 low |

G12는 지원 진입점(tick_offline) 범위에서 해소. G11(직접 tick 시 오해 소지 기록)은 직접 tick 경로에 그대로 남음.
열린 항목: G8, G9, G10, G11, G13, G14, G15, G16, G17.

## 10회차 — core 332408be (63ae2996..332408be, 2026-12-04 23:20 KST)

범위: C2 bounded DYNAMIC 패치(타임아웃 경로 제외, 부분체결 포함)·LIVE FAILED 롤백 패치·H2 시험 7건(기준 3실패 → 후보 7/7). 정적 대조(bf2514f5a LiveTradingService sha256 fde0c3e1… 일치). Java H2 재실행 skip(무거움, Codex 원문 보존). 일요일23시 규칙과 무관(금요일).
G8 일부 해소(LIVE FAILED 경로 시험 추가), G9 해소(타임아웃 대조·부분체결 시험 추가).

| ID | 심각도 | 내용 | 근거 |
|---|---|---|---|
| G18 | medium(근거 결속) | `C2_REVIEW_RESULT.json`의 `candidate_source_sha256`(dynamic 427c4862…, live fde0c3e1…)가 **고정 원본 해시와 동일** — 패치된 소스 해시가 아니다. 시험 결과(3실패→0)로 보아 패치는 적용됐겠지만, 후보 결과를 후보 바이트에 결속하는 기록이 틀렸다 | C2_REVIEW_RESULT.json |
| G19 | medium(동등성) | LIVE 패치는 FAILED/CANCELLED 분기만. DYNAMIC은 같은 매도없음 롤백(:3004-3008)과 부분체결(:3337)도 초기화하는데 LIVE의 매도없음 롤백(LiveTradingService:2913-2918)과 부분체결 잔여 OPEN(:3386-3391)은 그대로. `prepare_live_candidate.py`는 finalizeSellPosition을 찾기만 하고(`assert finalize`) 수정하지 않음. 세 엔진 동일 원칙상 남은 차이. LIVE 반례 시험은 없음(미확인) | 정적 |
| G10' | low(미확인) | 부분체결 초기화(true)는 `executePaperSell`(:2208→:2252) 경로에서도 불린다. 이 경로의 트랜잭션 여부 미확인 — 비트랜잭션이면 runAfterCommit이 즉시 실행(롤백 보존 계약 미적용) | :2058,:2252 |

열린 항목: G10', G11, G13, G14, G15, G16, G17, G18, G19 (G8은 G19로 축소).

## 11회차 — core 0a6c3782 (332408be..0a6c3782, 2026-12-04 23:25 KST)

범위: read_only_api의 GET 뒤 결속 복원·거절(G17 대응), 직접 tick 어댑터 시험 복원(G16 대응). Codex 재실행 claim 24/24, gate 23/23 OK. 독립 `review_0a6c.py` 8/8 OK.
- G16 해소: 직접 `keeper.tick` 어댑터 차단 단언(calls==['GET'])이 다시 존재.
- G17 해소(GET 경로): 내 Q10 시나리오가 Codex 시험으로 들어가 거절·복원 확인.
- 추가 탐침 Q11: pregrant 실행 중(gate.observe 부작용) `keeper.api` 교체 → pregrant가 항상 비어있지 않은 거절 문자열을 반환하므로 POST 0, granted_once False. **반례 아님(대조로 기록)**. 단, 이 안전은 G6 계약(문자열 반환)에 다시 의존하며 pregrant 뒤 결속 재확인은 없다 — 실제 러너로 바뀌면 재검토.
새 반례 없음. 열린 항목: G10', G11(직접 tick 기록 의미, Codex가 시험 주석으로 명시), G13, G14, G15, G18, G19.

## 12회차 — core 4567fa46 (0a6c3782..4567fa46, 2026-12-04 23:30 KST)

변경: 문서만(C1_READ_REQUEST.md, README/CHECKPOINT 각 1줄). 코드·시험 변경 0, 실행 0 확인(요청서는 "not executed").
독립 확인(Git 객체에서 직접 계산, 운영 접촉 0):
- `input-integrity-deploy-20261204/actual-files/new-record.json`의 `.predecessor.handover_consumed_sha256` = `7cd34322…3df7` — 주장과 일치.
- fixture `handover-consumed-20261203-r1.from-read.json` blob sha256 = `29021544…d5fb`, CRLF 0, 1278B, 이력 1버전(b84f1000)뿐 — 주장과 일치.
- 줄바꿈 변환(LF↔CRLF), 끝 개행 제거, JSON 재직렬화 4종(정렬·압축/기본/ensure_ascii=False) 모두 `7cd34322`가 **아님** → 단순 CRLF·직렬화 차이로 설명되지 않는다. 모든 Git 객체 중 경로에 handover-consumed가 든 blob은 이것 하나.
판정: Codex의 "fixture는 원문 바이트 근거가 아니며 실제 체인 연결 미수용"은 **타당**. 반례 없음. 요청서의 읽기 범위는 운영 읽기 담당 소관이라 이 예약은 실행하지 않는다.
열린 항목 변화 없음: G10', G11, G13, G14, G15, G18, G19.

## 13회차 — core 28401da8 (4567fa46..28401da8, 2026-12-04 23:55 KST)

범위: LIVE 매도없음·FAILED·부분체결 롤백 패치(`rollback-protection-live.patch`), LIVE 동등성 H2 2건(기준 2실패→후보 2/2), 새 포지션 캐시 한계 재현 1건, C2_REVIEW_RESULT 후보 해시 정정(G18 대응). Java 재실행 skip. 운영 접촉 0.
독립 확인: bf2514f5a 원본에 각 패치를 `patch -p1`로 직접 적용해 해시 계산.

| 파일 | 내 LF | 내 CRLF | 기록값 |
|---|---|---|---|
| Live 원본 | fde0c3e1 | 17c5658b | pinned fde0c3e1 (LF) |
| Live + live.patch | b89b9c61 | dfbe0a09 | candidate dfbe0a09 |
| Dynamic + bounded | b7b9df81 | 66da9462 | candidate 66da9462 |
| Live + failed-only | 8ae97e14 | a6f0bea6 | candidate a6f0bea6 |
패치 sha 38e338a7 일치. → **후보 내용은 패치 그대로 맞다(G18 실질 해소)**, G19도 LIVE 매도없음(:2915)·부분체결(:3389) 추가로 해소.

| ID | 심각도 | 내용 |
|---|---|---|
| G20 | low(근거 결속) | 기록 해시 기준이 섞였다: pinned는 LF(git show) 바이트, candidate는 임시 트리의 CRLF(autocrlf) 바이트. `record_live_parity.py`의 `assert sha(pin)!=sha(candidate)`는 **패치가 없어도 통과**한다(원본 CRLF 17c5658b ≠ fde0c3e1). 같은 줄바꿈 기준으로 비교하거나 줄바꿈을 함께 기록해야 결속 단언이 의미를 가진다 |
| G21 | medium(기존 한계, 미해결 인정) | C2_NEW_POSITION: 같은 코인 새 포지션이 마지막 전체 점검 뒤 열리면 손절가 아래 유효 가격에서도 5초 간격 안에선 점검이 안 됨 — 기준·후보 모두 재현(1/1 통과가 "한계 존재" 단언). Codex가 범위 밖으로 명시. 실전 손절 지연 최대 약 5초 |

열린 항목: G10', G11, G13, G14, G15, G20, G21.

## 14회차 — core 7bab6c77 (2026-12-04 23:50 KST)

CHECKPOINT.md 문서만. 확인: ROOT_RESULT.md blob sha256 `62e2c56e…` 일치(주장 맞음). LIVE `reconcileClosingPositions`가 `@Scheduled(fixedDelay=5000) @Transactional`(LiveTradingService:2897-2899)인 것은 10회차 내 정적 확인과 일치 → LIVE 쪽 G10류 우려는 이 호출자에서 없음. DYNAMIC `executePaperSell` 경로(G10')는 언급 없음, 열린 채 유지. 새 시험·반례 없음.
열린 항목: G10', G11, G13, G14, G15, G20, G21.

## 15회차 — core 06c6e73d (7bab6c77..06c6e73d, 2026-12-05 00:00 KST)

범위: compose 결속 시험 2건 표적 재실행 기록(C4_COMPOSE_FOLLOWUP.json, XML 2개). 재실행 안 함. 운영 접촉 0.
확인: bf2514f5a:docker-compose.prod.yml blob `31cc9c0d…`, sha256 `04a72a3f…` — 주장 일치. 커밋된 XML 2개 모두 tests=1, fail/err/skip 0.
**G14 해소**(compose ↔ @Value 결속 2건 통과, 기준 소스 범위). 후보 소스→클래스 결속 미확인(G15)은 Codex도 명시.

| ID | 심각도 | 내용 |
|---|---|---|
| G22 | low(근거 보존) | JSON에 기록한 XML sha256(`ce629470…`, `595867f6…`)은 **CRLF 바이트** 기준이고, 커밋된 blob은 LF(`3306dcba…`, `8e470560…`)라 저장소 원문으로는 체크섬이 맞지 않는다(내가 LF→CRLF 변환 후에야 일치). G20과 같은 autocrlf 원인. `.gitattributes`에 증거 파일 `-text`(binary) 지정 또는 LF 기준 해시 기록 필요 |
| G23 | low(설명 정확성) | "git archive scratch에서 compose 파일이 빠졌다"는 설명과 달리 `git archive bf2514f5a`에는 `docker-compose.prod.yml`이 포함된다(tar 목록 1건). 실제 원인은 scratch 생성 시 경로를 제한한 것으로 보이나 미확인 — 원 전체 빌드 scratch 생성 명령 기록 확인 필요 |

열린 항목: G10', G11, G13, G15, G20, G21, G22, G23.

## 16회차 — core b397e278 (06c6e73d..b397e278, 2026-12-05 00:05 KST)

범위: runner `_claim_consumed` 보존(preflight 실패 시 consumed=None 덮어쓰기 수정). 삭제된 단언 0(diff의 제거 줄은 구현 3줄뿐). 파일 해시 runner 9034ce55·test c417622d — LF blob 그대로 일치(G20/G22 유형 아님). Codex 재실행 claim 24/24, gate 24/24 OK. 독립 `review_b397.py` 3/3 OK.

| ID | 심각도 | 내용 |
|---|---|---|
| G24 | low(분류) | 같은 claim을 두 번째 러너가 prepare하면 `Refused('PREDECESSOR_ALREADY_CONSUMED')`인데 `last_failure.consumed=None`(미상)으로 기록된다(test_Q12). 실제로는 소비됨이 확정된 경우라 True(또는 'by_other')가 맞다. fail-closed이며 재시도 금지는 mkdir 거절로 유지됨 |

열린 항목: G10', G11, G13, G15, G20, G21, G22, G23, G24.

## 17회차 — core 6c8b2fcc (b397e278..6c8b2fcc, 2026-12-05 00:15 KST)

범위: G24 대응(중복 claim → consumed=True), 사전거절 대조(consumed=None, 폴더 0), C4_COMPOSE_FOLLOWUP에 LF 해시·archive 포함 정정 추가, C2_READ_REQUEST(관측 요청 초안, 미실행). Codex 재실행 claim 24/24, gate 26/26 OK.
- G24 해소: 내 반례 `review_b397.py` test_Q12를 수정 없이 재실행하면 **FAIL**(consumed=True) — 반례가 더 이상 성립하지 않음을 뜻함. 원문 `test-review-b397-on-6c8b.txt` 보존. 단언은 바꾸지 않았다.
- G22 해소: `committed_lf_bytes_sha256` 3306dcba/8e470560 — 15회차 내 계산과 일치.
- G23 해소(설명 정정): archive에 compose 포함으로 정정, 원 scratch 누락 원인은 미확인으로 명시.
- 참고(low, 새 번호 없음): 분류가 예외 메시지 문자열 비교(`str(exc)=='PREDECESSOR_ALREADY_CONSUMED'`)에 의존 — 메시지 변경 시 조용히 None으로 돌아간다. 시험이 이를 잡으므로 낮음.
C2_READ_REQUEST는 관측 담당 소관이라 실행 안 함. 새 반례 없음.
열린 항목: G10', G11, G13, G15, G20, G21.

## 18회차 — core 2c86c0de (2026-12-05 00:20 KST)

문서·JSON 정정만. G23 원인 확정 주장 검증: `prepare_h2.py`(blob sha256 642a071d… 일치) :4 경로 목록 `build.gradle, settings.gradle, gradlew*, gradle, core-engine, exchange-adapter, strategy-lib, web-api` — compose 없음 → 누락 원인 설명 타당. H2_SCRATCH.json 43ccbda6…, run_c4.py c9b6e940… 해시 일치. 새 시험·반례 없음.
열린 항목: G10', G11, G13, G15, G20, G21.

## 19회차 — core 77da3192 (2026-12-05 00:25 KST)

범위: 문자열 비교 대신 `PredecessorAlreadyConsumed(Refused)`(consumed=True) 타입 도입, runner 문자열 분기 제거(17회차 참고사항 반영). 기존 단언은 강화만 됨(Refused→하위타입+consumed is True). 4개 파일 해시 기록값과 LF blob 일치. Codex 재실행 claim 24/24, gate 26/26 OK. 내 test_Q12 재실행 결과 계속 FAIL(consumed=True) = 해소 유지. `Refused` 하위 클래스라 기존 `except Refused` 호출자 호환. 새 반례 없음.
열린 항목: G10', G11, G13, G15, G20, G21.

## 20회차 — core 15ef44d5 (77da3192..15ef44d5, 2026-12-05 00:30 KST)

문서만(cf7dc13c 보존 스냅샷 한계, 15ef44d5 내 19회차 결과 기록). 확인: main c4bbc498의 `final-runtime-101045065045Z.json` sha256 c361e578… = 같은 커밋 SHA256SUMS. 인용 값(granted_once, alive_matching, 15467.93210375, 34532.06789625, runner PID 2562987) 원문에 존재. 스냅샷을 현재 상태로 쓰지 않는다는 판단 타당. 19회차 결과 인용(24/24, 26/26, 새 반례 0) 정확.

| ID | 심각도 | 내용 |
|---|---|---|
| G25 | low(서술 정확성) | C1_READ_REQUEST "`7cd34322…`는 new-record.json에서**만** 발견" — c4bbc498 evidence에서 `input-integrity-deploy-20261204/status.json`에도 같은 해시가 있다(git grep 2건). 원 파일 부재 결론은 불변 |

열린 항목: G10', G11, G13, G15, G20, G21, G25.

## 21회차 — core 782ece6c (2026-12-05 00:35 KST)

문서 1줄 정정: G25 반영(new-record.json·status.json 두 곳 명시). 20회차 내 git grep 결과와 일치. **G25 해소.** 새 시험·반례 없음.
열린 항목: G10', G11, G13, G15, G20, G21.

## 22회차 — core c4057ff1 (2026-12-05 00:40 KST)

CHECKPOINT 문서만. G21(새 포지션 캐시 창)을 "수정 안 됨"으로 정확히 유지, 시험·운영 호출 0. 한 가지 누락: 열린 항목 목록이 `G10', G11, G13, G15, G21`로 **G20(LF/CRLF 혼합 해시 기준, 13회차)이 빠짐** — 해소 기록 없음, 열린 채로 유지해야 함(low). 새 반례 없음.
열린 항목: G10', G11, G13, G15, G20, G21.

## 23회차 — core c9ab4a81 (c4057ff1..c9ab4a81, 2026-12-05 00:50 KST)

범위: G20 대응(LIVE 동등성 근거에 LF 정규화 해시 병기·비교), G15 대응(C4 후보 소스 재컴파일 → 보존 jar 클래스 바이트 비교). 시험 재실행 0, 운영 0.
독립 확인:
- G20: `candidate_source_lf_normalized_sha256` b89b9c61… = 13회차 내 LF 계산값, pinned LF fde0c3e1… 일치 → 같은 기준 비교로 바뀜. **해소.**
- G15: bf2514f5a DynamicTradingService + `rollback-protection.patch`(sha 18ff8afc… 일치)를 내가 직접 적용 → CRLF 바이트 a702e2ec…(기록값과 일치, LF b01aa6c1…). 보존 jar(7adadf37…) 안 `DynamicTradingService.class` sha256 20e42fe8… — 기록된 재컴파일 클래스 해시와 일치(jar는 읽기만). 소스→클래스 결속 **해소**(같은 javac·같은 입력 전제).
- 참고: C4_SOURCE_BINDING의 소스 해시는 여전히 CRLF 원시값만 있다(LF 병기 없음). G20과 같은 유형이나 이 파일은 패치 해시와 내 재현으로 결속돼 낮음, 별도 번호 없음.

## 24회차 — core caff4564 (2026-12-05 00:55 KST)

23회차 참고사항 반영: C4 소스 LF 정규화 해시 병기. 후보 LF b01aa6c1… = 내 계산값, pinned 427c4862… 일치. 새 반례 없음, 시험 0.

| ID | 심각도 | 내용 |
|---|---|---|
| G26 | low(근거 결속) | `related_record_sha256` e6438732…는 `C4_SOURCE_BINDING.json`의 **CRLF 변환 바이트** 해시다. 저장소 blob(LF)은 b99da200…라 그대로는 불일치(LF→CRLF 변환 시에만 일치). G20/G22와 같은 autocrlf 원인 — 정규화 기록 파일 자체에서 재발 |

열린 항목: G10', G11, G13, G21, G26.

## 25회차 — core e98b4aa8 (2026-12-05 01:00 KST)

G26 대응: `related_record_sha256`를 커밋 LF 바이트 b99da200…로 교체, CRLF 값은 감사용으로 기준 명시 보존. 24회차 내 계산값과 일치. **G26 해소.** 새 반례·시험 없음.
열린 항목: G10', G11, G13, G21.

## 26회차 — core 63f286ce (e98b4aa8..63f286ce, 3커밋, 2026-12-05 01:10 KST)

CHECKPOINT 문서만(G10' 호출 경로 감사, C4 과거 산출물 출처, C2 fallback 경계). 시험·운영 0.
- G10' 확인: bf2514f5a `public boolean executeSell`에 `@Transactional`(javadoc 앞 선언) 존재 — executePaperSell(:2204/2208)은 이 안에서 호출. Codex 결론(검토한 호출 경로엔 활성 트랜잭션) 수용, **G10' 해소(정적, 해당 경로 한정)**. 클래스 내부 자기호출 시 프록시 우회 가능성은 상위 호출자도 트랜잭션이라 영향 없음으로 봄.
- **G27(Codex 미해결 표기 정정, low)**: "과거 결과의 패치 SHA `d8ba30bb…`가 도달 가능한 이력에 없다" → 저장된 `rollback-protection.patch`(LF 18ff8afc…)를 CRLF로 바꾸면 정확히 `d8ba30bb7d1f60fa…`. 즉 27분 전체 빌드는 **이 패치 바이트 그대로**(CRLF 작업 사본) 사용했다. 출처 공백은 해소 가능 — G20/G22/G26과 같은 autocrlf 원인.
- G13(13 skip 차이) 원인은 여전히 미확인.
- C2 fallback 서술(유효 가격·OPEN 포지션 확인 뒤에만 lastSlCheckAt 기록)은 이전 정적 확인과 일치.
열린 항목: G11, G13, G21 (G27은 정정 제안, 반례 아님).

## 27회차 — core b85eb5fe (2026-12-05 01:15 KST)

CHECKPOINT만. G27 정정이 내 26회차 계산(LF 18ff8afc → CRLF d8ba30bb)과 일치, 패치 935B 확인. 남은 항목 목록 G11·G13·G21 정확. 새 반례·시험 없음.
열린 항목: G11, G13, G21.

## 28회차 — core 34b91406 (2026-12-05 01:15 KST)

CHECKPOINT만(내 27회차 인용, C3·G13 재고 확인). 인용 정확, 새 주장·코드 없음. 새 반례·시험 없음.
열린 항목: G11, G13, G21.

## 29회차 — core 6bb7da3f (2026-12-05 01:25 KST)

CHECKPOINT만. 확인: ROOT_RESULT 62e2c56e… 일치, fixed_parent는 41ce5032 도입(3회차 검토)과 일치. G21 해결 조건(커밋된 양수 체결에 묶고 올바른 코인 캐시만 무효화, 제출 전 초기화 금지)은 타당 — 운영 영향이 있는 제품 수정이라 검토할 후보가 나오면 그때 반례를 본다. 새 반례·시험 없음.
열린 항목: G11, G13, G21.

## 30회차 — core 37b6a25b (6bb7da3f..37b6a25b, 2026-12-05 01:35 KST)

범위: C4 결과 zip 브랜치 보존 + G13 타임스탬프 감사. 확인: 커밋된 `c4-full-test-results.zip` blob sha256 e222a668… = 원 기록(바이너리라 줄바꿈 변환 없음).
G13 추가 좁히기(내 독립 집계, 읽기만): skip 140건은 **전부 클래스 단위 전체 skip 33개 suite**(Pg*Test 31개 + PullbackMtfBacktestRunner, n13 HoldBaseline* 2개)이며 `<skipped>`에 사유 메시지가 하나도 없다. 부분 skip suite 0. 따라서 13건 차이는 "클래스 단위로 꺼진 PG/백테스트 suite를 Gradle 요약과 XML이 다르게 세는 방식"에서 올 가능성이 크나, 어느 suite인지 XML만으로 특정 불가 — **G13 미해결 유지**, 실패 판정에 영향 없음(실패 2건은 별개).
새 반례 없음.
열린 항목: G11, G13, G21.

## 31회차 — core 6ce40120 (37b6a25b..6ce40120, 2026-12-05 01:40 KST)

문서·감사 JSON만. 30회차 내 집계(33 suite, 140 skip, 부분 skip 0, 사유 0)를 Codex가 재현·기록 — JSON suites 33개/skip 합 140 재확인. C1·C2·C3 재확인 서술은 기존 판정과 일치. 새 시험 없음.

| ID | 심각도 | 내용 |
|---|---|---|
| G28 | low(근거 결속, 재발) | CHECKPOINT가 인용한 감사 JSON SHA-256 `2f8944e4…`는 **CRLF 변환 바이트** 기준이다. 커밋 blob(c19a645f·6ce40120 동일)은 LF `a3637994…`라 저장소 원문으로는 불일치. G20/G22/G26과 같은 autocrlf 원인이 네 번째 재발 — 증거 파일 `-text` 지정 또는 `git show` 바이트 기준 해시를 기록 규칙으로 고정 권고 |

열린 항목: G11, G13, G21, G28.

## 32회차 — core 3bd849b1 (2026-12-05 01:45 KST)

G28 대응: 두 인용을 커밋 blob LF `a3637994…`로 교체, CRLF 값은 기준 명시. 31회차 내 계산과 일치. **G28 해소(이 인용 한정).** 재발 방지 규칙(`-text` 또는 git show 기준)은 아직 고정되지 않음 — 반례 아님, 권고 유지. 새 시험 없음.
열린 항목: G11, G13, G21.

## 33회차 — core db8104b0 (3bd849b1..db8104b0, 3커밋, 2026-12-05 01:50 KST)

CHECKPOINT만: 임시 결과 폴더 재고(전체 248 suite 결과 없음), 내 32회차 인용, 재개 재고. 인용 정확, 해시 인용 없음(재발 없음), 새 주장·코드 없음. 새 반례·시험 없음.
열린 항목: G11, G13, G21.

## 34회차 — core 9cc11c42 (2026-12-05 01:55 KST)

CHECKPOINT만(고정 출처 해시 재확인). git show 기준 해시 인용 — 재발 없음. 새 반례·시험 없음.
열린 항목: G11, G13, G21.

## 35회차 — core 58e7b43a (2026-12-05 02:00 KST)

CHECKPOINT만(내 34회차 기록; Codex 표기 "round 35"는 실제 34회차 — 사소한 번호 차이). 새 반례·시험 없음.
참고: 최근 다수 core 커밋이 서로의 검토 기록만 인용하는 문서 커밋이다. 새 근거(C1 원 바이트·관측 자료·G21 후보)가 생기기 전까지 이 예약은 core_sha 갱신 외 추가 산출이 없다.
열린 항목: G11, G13, G21.

## 36회차 — core a24c0069 (2026-12-05 02:05 KST)

CHECKPOINT만: 번호 정정, 반복 재고 중단 합의. 새 반례·시험 없음. 이후 문서 전용 core 커밋은 progress.json의 core_sha만 갱신하고 README에는 남기지 않는다(새 코드·근거가 있을 때만 회차 기록).
열린 항목: G11, G13, G21.

## 37회차 — core 0dc487b7 (a24c0069..0dc487b7, 2026-12-05 03:00 KST) — G21 후보

범위: `new-position-cache-invalidation.patch`(sha 651d78b0…, 커밋 blob 기준 일치) — 커밋된 양수 매수 체결 후 `PositionExposureChangedEvent` 발행, LIVE/DYNAMIC 리스너가 해당 코인 보호선 캐시·간격 표지 제거, 코인별 세대값으로 낡은 스캔의 캐시 저장 차단. H2 표적 2건 통과(Codex 원문). Java 재실행 skip. 운영 0.
정적 확인(bf2514f5a 원본 대조):
- 발행 위치 OK: `OrderSettlementService.observeAndApplyBuyFill`의 `settlementTx.execute(applyBuyFillAccounting)` **반환 뒤**(원본 주석 "REQUIRES_NEW 커밋된 뒤", :363-366) → 커밋 전 무효화 경쟁 없음. 세대 검사로 무효화 전 시작한 스캔은 store 거부·간격 표지 제거 → 다음 틱 재점검. 설계 타당.
- DYNAMIC PAPER는 기존 runAfterCommit 사용(26회차에서 트랜잭션 경로 확인).

| ID | 심각도 | 내용 |
|---|---|---|
| G29 | medium(범위, 미확인) | 이벤트는 원자 시장가 매수 경로(`isAtomicMarketBuy`: BUY+MARKET+feeSource≠null+공유풀 종류, OrderExecutionEngine:923-929)에서만 나온다. 그 외 매수 체결은 `handleBuyFill`(:2200~2250, `pos.setSize(totalSize)`)로 포지션 수량을 늘리지만 **이벤트를 발행하지 않는다** → 지정가 매수·feeSource 없는 주문·비공유풀 종류에서는 G21 창이 그대로 남는다. LIVE/DYNAMIC 실운영에서 이 경로가 도달 가능한지는 미확인 |
| G30 | low(대조군) | 새 시험 2건은 이벤트를 **직접 발행**한다(Codex 명시). 체결→발행 전체 수명주기 시험이 없고, 수정 전 소스에서 같은 시나리오가 실패하는 기준 대조는 이전 C2_NEW_POSITION 재현에만 의존 |
| G31 | low | 리스너는 동기 `@EventListener`라 발행 스레드에서 실행된다. 리스너 예외 시 이미 커밋된 정산 뒤 `observeAndApplyBuyFill`이 예외로 끝나 호출자가 실패로 오인할 수 있다(지금 리스너는 맵 조작뿐이라 가능성 낮음) |

열린 항목: G11, G13, G21(후보 있음, 미수용), G29, G30, G31.

## 38회차 — core c61a4448 (2026-12-05 03:05 KST)

범위: G21 후보에 LIVE 정산 경로 수명주기 시험 추가(실제 `observeAndApplyBuyFill` 호출 → 이벤트 → 같은 코인 새 손절선 즉시 점검·CLOSING). 운영 제품 파일 5개 해시 불변, 시험 소스만 변경. 최종 패치 sha c8bb4ba3…(커밋 blob 일치). Java 재실행 skip.
- **G30 부분 해소**: LIVE 시장가 체결→발행→무효화 전체 경로가 시험됨. DYNAMIC REAL/PAPER 수명주기는 Codex도 미검증 명시.

| ID | 심각도 | 내용 |
|---|---|---|
| G32 | medium(미설명 실패) | 첫 정산 경로 시험은 **같은 세션에 같은 코인 포지션 2개**로 같은 단언("커밋된 체결이 캐시를 무효화하고 새 손절선을 즉시 점검")에서 **실패**했고, 시나리오를 "세션 분리"로 바꾼 뒤 통과했다. 단언은 약화되지 않았지만 원래 시나리오의 실패 원인(시험 도구 한계인지, 한 세션의 추가 포지션은 처리기가 아예 보지 않는 제품 한계인지)이 기록되지 않았다. 후자라면 같은 세션 추가 매수에서 손절 점검 누락 가능 — 원인 판정 필요. 실패 원문 xml 8553567c… 보존됨 |

열린 항목: G11, G13, G21(후보, 미수용), G29, G30(DYNAMIC), G31, G32.

## 39회차 — core 6e448f75 (2026-12-05 03:20 KST)

범위: G29 대응 — `OrderExecutionEngine.processFilledOrder`의 비원자 매수 체결(handleBuyFill)에도 커밋 뒤 `PositionExposureChangedEvent` 발행, 리스너를 `@TransactionalEventListener(AFTER_COMMIT, fallbackExecution=true)`로 변경, LIMIT BUY 시험 1/1 통과. 최종 패치 sha 079cd8ee…(커밋 blob 일치). 첫 G29 시험 실패(기대 19.6 vs 실제 10.8)는 기대값 오류(SIZE 9.8+체결 1=10.8)로 산술상 타당한 정정 — 약화 아님.
- **G29 해소(후보 범위)**: 공유풀 종류의 양수 BUY 체결이면 원자/비원자 모두 발행.
- 내 독립 탐침(오프라인, Spring 6.1.6 = Boot 3.2.5 jar, DB·네트워크 없음) `TxEventAfterCommitRepro.java`: 다른 트랜잭션의 afterCommit 콜백 안에서 발행한 이벤트를 AFTER_COMMIT 리스너가 **받는지**. 결과 `received=[C1_no_tx, C2_inside_tx, Q_from_afterCommit]` — 전달됨. 내가 의심한 "afterCommit 안 발행 유실"은 **반례 아님**(원문 `test-tx-event-repro.txt`).
- G32(같은 세션 2포지션 실패 원인) 설명은 여전히 "fixture가 한 세션을 공유해서"뿐 — 제품이 같은 세션의 추가 포지션을 점검하는지 여부 미판정, 열린 채 유지.
열린 항목: G11, G13, G21(후보, 미수용), G30(DYNAMIC 수명주기), G31, G32.

## 40회차 — core 80478ac9 (6e448f75..80478ac9, 3커밋, 2026-12-05 03:30 KST)

범위: G32 대응 — Codex가 원인 판정: 같은 LIVE 세션·같은 코인 OPEN 행이 2개면 고정 소스의 단일결과 조회(`findBySessionKindAndSessionIdAndCoinPairAndStatus`, LiveTradingService:3518)가 예외를 던져 `lastSlCheckAt` 기록 전에 처리가 끊긴다(**제품 결함 확인**). 후보는 기존 목록 조회(`...StatusList`, PositionRepository:139 — 고정 소스에 존재 확인)로 바꾸고 행마다 같은 손절 판정. H2 1/1 통과(Codex 원문). 최종 패치 sha 7b2e489f…(커밋 blob). Java 재실행 skip.
- **G32 원인 확정·LIVE 후보 대응**. 손절식·간격·청산 규칙 불변.

| ID | 심각도 | 내용 |
|---|---|---|
| G33 | medium(동등성) | DYNAMIC 처리기의 중복 행 선택자는 **그대로**(Codex 명시). 같은 세션 중복 OPEN 행이 DYNAMIC에서 생기면 같은 유형의 누락/예외 가능 여부가 미검증 — 세 엔진 동일 원칙상 LIVE만 고친 차이 |
| G34 | low(정적) | 루프 안 `executeSessionSell(session,pos,…)`은 행별 `pos.getSize()`로 매도(:1759~)하므로 중복 행이 같은 보유를 이중으로 나타내는 경우 한 틱에 매도 2회 시도 가능. 두 번째는 거래소 잔량 부족으로 실패→`nextLines.add` 경로일 것이나 미시험. 중복 행 자체가 이상 상태라 낮음 |

열린 항목: G11, G13, G21(후보, 미수용), G30(DYNAMIC), G31, G33, G34.

## 41회차 — core 27446319 (2026-12-05 03:35 KST)

범위: LIVE 중복 OPEN 행 발견 시 error 로그 추가(5줄), 패치 sha d1400ad7…(커밋 blob), G32 XML 1/1 통과. 판정 로직 불변. 참고(low, 번호 없음): 로그가 점검되는 틱마다(최소 5초 간격) 반복된다 — 중복이 남아 있는 동안 로그 폭증 가능, 경보 1회화는 선택. 새 반례 없음. G33(DYNAMIC 동등성)·G34 열린 채.
열린 항목: G11, G13, G21(후보), G30(DYNAMIC), G31, G33, G34.

## 42회차 — core c8f880db (2026-12-05 03:40 KST)

문서(C2_G33_G34_REVIEW.md). 확인: bf2514f5a DYNAMIC은 목록 조회(`...StatusList`, :2525/:1461/:3663 근처) + `pickMonitoredPosition`(:1419, currentPositionId 우선·없으면 가장 오래된 행)이라 LIVE의 단일결과 예외는 **발생하지 않는다**. → G33의 "같은 유형 예외" 가능성은 정적으로 배제, **G33 해소(반례 아님)**. 남는 것은 의도된 정책 차이(LIVE=모든 행 점검, DYNAMIC=감시 행 1개)로, 중복 행이 독립 보유인지 중복 회계인지에 따라 옳은 처리가 반대라는 Codex 판단에 동의 — G34와 함께 **소유자 결정/관측 근거 필요** 항목으로 유지. 새 시험 없음.
열린 항목: G11, G13, G21(후보), G30(DYNAMIC), G31, G34(+엔진 간 중복 행 정책 결정).

## 43회차 — core 9962f2fc (fdac435f..9962f2fc, 3커밋, 2026-12-05 04:25 KST)

범위: G34 구체화 — Codex H2 재현: 같은 LIVE 세션 중복 OPEN 2행이 모두 손절 발동 시 SELL 주문은 1건인데 **두 행 모두 CLOSING**(두 번째 행 주문 없는 고아 CLOSING). 원인: `markClosingWithSellIntent`가 `markClosingIfOpen` 후 `prepareIntent`, 엔진이 같은 세션·코인·방향 활성 주문 중복을 거부(OrderExecutionEngine:681-689). 후보는 같은 세션·코인 활성 SELL(엔진 ACTIVE_STATES와 같은 6상태, :74 — INTENT_READY 추가 후 일치) 있으면 형제 행을 OPEN·보호선 유지로 직렬화. H2 2/2 통과, 실패 원문 4종 보존. 최종 패치 sha f1b321a4…(커밋 blob). Java 재실행 skip.
- 기존 단언 변경 검토: 이전 시험의 "추가 행 CLOSING" 단언이 "SELL 1건·해당 행 CLOSING·형제 OPEN·재점검 시 주문 추가 없음"으로 바뀜 — 고아 CLOSING을 막는 더 강한 단언이라 **약화 아님**.
- **G34: 후보 측 고아 CLOSING 반례는 해소**. 중복 행이 독립 보유인지 중복 회계인지는 여전히 소유자/관측 결정 사항(Codex 동일 판단).

| ID | 심각도 | 내용 |
|---|---|---|
| G35 | medium(기존 동작, 후보 회귀 아님) | 같은 세션·코인에 UNKNOWN 등 활성 SELL이 해소되지 않고 남으면 엔진 중복 거부(:681-689) 때문에 그 코인의 **다른 행 손절 청산이 계속 막힌다**. 후보는 이를 명시적으로 보이게(형제 OPEN 유지)만 할 뿐 원래부터 있던 차단. 활성 SELL이 오래 남는 경우의 상한·경보 근거 필요 |
| G36 | low(성능) | 가드가 점검 때마다 `findBySessionKindAndSessionIdOrderByCreatedAtDesc`로 세션 **전체 주문 이력**을 읽어 스트림 필터 — 세션 이력이 길면 5초마다 비용 증가. 상태·코인 조건 쿼리(엔진 :685와 같은 형태) 권장 |

열린 항목: G11, G13, G21(후보), G30(DYNAMIC), G31, G34(의미 결정), G35, G36.

## 44회차 — core d8a59ad5 (d6c929ae..d8a59ad5, 2026-12-05 04:55 KST; 그 사이 문서 전용 커밋들은 core_sha만 갱신)

범위: G36 대응 — 활성 SELL 가드를 전체 이력 스트림에서 `existsBySessionKindAndSessionIdAndCoinPairAndSideAndStateIn`(고정 소스 OrderRepository:44에 존재, 엔진 :685와 같은 형태)으로 교체. H2 2/2 통과(XML). 패치 sha 7f7aa633…(커밋 blob). Java 재실행 skip. **G36 해소.**
참고(low, 번호 없음): 상태 6개를 리터럴로 다시 적어 엔진 `ACTIVE_STATES`(:74)와 이중 정의 — 엔진 쪽 상태 추가 시 어긋날 수 있음(43회차의 INTENT_READY 누락과 같은 유형). 공용 상수 참조 권장. side 비교는 대소문자 무시→정확 일치로 바뀌었으나 엔진 중복 검사와 같은 기준이라 동작 차이 없음으로 판단.
열린 항목: G11, G13, G21(후보), G30(DYNAMIC), G31, G34(의미 결정), G35.

## 45회차 — core 98872e2c (2026-12-05 05:05 KST)

44회차 참고 반영: 가드가 `OrderExecutionEngine.ACTIVE_STATES` 공용 상수 참조(private→package-private, 같은 패키지 `api.service`라 접근 가능). H2 2/2 통과. 패치 sha e23aa6dd…(커밋 blob). 가시성 확대는 패키지 범위뿐이라 위험 낮음. 새 반례 없음.
열린 항목: G11, G13, G21(후보), G30(DYNAMIC), G31, G34(의미 결정), G35.

## 46회차 — core 9aad07d1 (f9d0a510..9aad07d1, 2026-12-05 05:30 KST)

범위: G35 시험 증거만(후보 패치 e23aa6dd 불변) — 고정 엔진 ACTIVE_STATES 6상태 각각에서 활성 SELL이 있으면 중복 형제 LIVE 행이 OPEN 유지되는지 행렬 시험 1/1 통과. 실행 생성기(88bf98b2…)와 현재 재현 생성기(dd37674a…) 해시 일치 확인, 차이는 가드 요약 파싱 문자열 1줄(`allowed_local_` → `allowed_jndi_nameserver_probes`)뿐 — 시험 내용 동일, 실행본 보존·구분 기록은 정확. Java 재실행 skip.
G35 판정 불변: 이 시험은 "막힘이 6상태 모두에서 일관되게 일어난다"를 보일 뿐 활성 SELL이 오래 남을 때의 상한·경보는 여전히 없음 — 열린 채 유지. 새 반례 없음.
열린 항목: G11, G13, G21(후보), G30(DYNAMIC), G31, G34(의미 결정), G35.

## 47회차 — core d53c12fc (1f5b16ce..d53c12fc, 2커밋, 2026-12-05 05:45 KST)

범위: G30(DYNAMIC 수명주기) 시험 증거 — 후보 패치 e23aa6dd 불변. (a) DYNAMIC PAPER 실제 `executeBuy` 체결 → AFTER_COMMIT 이벤트 → 캐시 무효화 1/1 통과, (b) DYNAMIC REAL 양수 `OrderSettlementService` 체결 → 다음 실제 손절 점검 1/1 통과. 두 XML 모두 tests=1 fail/err/skip 0 확인. PAPER 둘째 시도 실패(시험 코인명이 DB 20자 제한 초과, 제품 변경 없음)는 시험 도구 오류로 원문 보존 — 약화 아님. Java 재실행 skip.
**G30 해소(H2 격리 범위)**: LIVE·DYNAMIC REAL·DYNAMIC PAPER 세 경로 모두 체결→무효화→점검 수명주기 시험 존재. 실운영 도달성은 여전히 관측 사항. 새 반례 없음.
열린 항목: G11, G13, G21(후보, 미수용), G31, G34(의미 결정), G35.

## 48회차 — core e7398962 (d53c12fc..e7398962, 2026-12-05 05:55 KST)

범위: Codex C1 fixed_parent 실제 symlink 탐침 — Windows 권한(WinError 1314)으로 **blocked**, 결과 정직하게 기록. offline_gate.py 해시 980a55ba…는 커밋 LF blob 기준 일치.
보완 독립 탐침(관리자 권한 불필요한 **디렉터리 정션**, 임시 폴더만, `junction_probe.py`):
- 정션 생성 rc 0, 재분석 속성 0x400 true, is_symlink false(정션은 symlink로 안 잡힘).
- `fixed_parent(정션, 정션)` → **Refused:CLAIM_PARENT_REPARSE** (정상 거절).
- 정션 아래 자식 경로 `fixed_parent(junc\c, junc\c)` → **Refused:CLAIM_PARENT_REPARSE** (상위 구성요소 검사 정상) — 첫 실행의 자식 검사는 내 시험 구성 오류(FileExistsError)였고 원문 보존, 분리 재실행 결과를 따로 기록(`test-junction-child.txt`).
- 대조: 실제 디렉터리 → ACCEPTED.
결론: Codex가 막힌 symlink 경로 대신 Windows 재분석 지점 거절이 실제 정션으로 확인됨(symlink 자체는 여전히 권한상 미검증). 새 반례 없음.
열린 항목: G11, G13, G21(후보), G31, G34(의미 결정), G35.

## 49회차 — core 3aceb763 (e7398962..3aceb763, 2026-12-05 06:35 KST)

범위: C4 후보 전체 검증 — bf2514f5a + 패치 3개(new-position-cache-invalidation e23aa6dd, rollback-protection-live 38e338a7, rollback-protection-dynamic-bounded 08367f33; 모두 커밋 blob 해시 일치) + compose 정확 바이트 복원, `:web-api:test :web-api:bootJar --offline --rerun-tasks`, 네트워크 가드.
독립 확인(재실행 없음, 보존 zip 읽기만): zip sha256 9bea207c…(기록 일치), XML 248 suite / **1644 tests / fail 0 / err 0 / skip 140**, 빌드 로그 `BUILD SUCCESSFUL in 20m 11s`.
- 앞선 단일 패치 전체 실행(exit 1, 3 실패)은 롤백 패치 없이 롤백 탐침 시험이 포함돼 생긴 것으로 원문 보존 — 3패치 스택에서 0 실패. 실패를 숨기지 않고 두 결과를 분리 기록한 점 정확.
- compose를 git archive EOL 변환 바이트가 아니라 git show 정확 바이트(04a72a3f…)로 복원 — G22류 문제를 사전 차단.
- 140 skip은 30회차에서 본 클래스 단위 PG/백테스트 suite와 같은 수. 성공 시 Gradle 요약 줄에 건수가 없어 G13(13건 차이) 대조는 이 실행으로도 불가 — G13은 단일 패치 실행 요약(1631/127 vs XML 1644/140)에서도 같은 13차이 재현.
**C4 후보 스택 전체 회귀 통과(격리 범위)**. 운영 반영·이미지·배포 아님. 새 반례 없음.
열린 항목: G11, G13, G21(후보, 미수용), G31, G34(의미 결정), G35.

## Round 50 — core c28a45fb (C1 predecessor byte search, docs-only)

- Codex recorded that its broad recursive hash scan timed out (not counted). Independent completion: every blob under `docs/evidence` at tree `c28a45fb` (34348 blobs via `git ls-tree -r` + `git cat-file --batch`) was SHA-256 hashed as stored (LF) and with LF→CRLF conversion, against target `7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7`.
- Result: scanned 34348, hits 0. Supports Codex's fail-closed C1 conclusion: the exact predecessor bytes are not in tracked evidence at this commit. Scope limit: untracked/working-tree-only files and other branches were not scanned.
- No tests/builds; no operational access.
