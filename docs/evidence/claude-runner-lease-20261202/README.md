# Claude 제출 — 실제 발사 경로의 임대 연결, 인수 실패 보류, 최종 출처 고정 (12-02)

지시: [review-lease-integration-20261202/CLAUDE.md](../review-lease-integration-20261202/CLAUDE.md). 판정 근거: 같은 폴더의 [REVIEW](../review-lease-integration-20261202/REVIEW.md).

**운영 접근 0.** SSH·DB·계좌·배포·세션 제어를 하지 않았다. `.env`·토큰·서버 파일은 읽지도 커밋하지도 않았다. 전체 회귀·jar·FE 최종 build는 하지 않았다(Codex 묶음).

## 요약

| 항목 | 결과 |
|---|---|
| **단일 통합 SHA** | **`434aba54e0812b4b64d541a8a2359539cc0cbccb`** (`integration/supervised-dynamic-r2-db064fbd`, 부모 `db064fbd`, 1커밋 3파일) |
| **review-pin** | **`c6ae0074d56887fc641539ee872a54960af068336756196f950edbdc295b7ef8`** = [policy/policy-manifest.json](policy/policy-manifest.json) 파일 바이트(1,267B)의 SHA-256 |
| 감시 사본 | [monitor/](monitor/) — h1 원천 대비 실행 파일 3개(`cont_runner`·`cont_monitor`·`lease_keeper`)만 바뀌었다. `pair_monitor.py`는 검토본 `f08ce224…` 그대로다 |
| 감시 시험 | 반례 `test_admission` 25/25. 수정 전 사본에서는 23 실패·1 오류였다. 기존 `test_cont` 34/34, `test_lease_keeper` 13/13, `test_r1_quiescent` 7/7 |
| 제품 시험 | `SupervisionLeaseConfigTest` 4/4. 수정 전에는 `NumberFormatException`으로 실패했다. 같은 묶음 Api 4/4·Fingerprint 1/1 |
| 출처 대조 | [check.py](check.py) → [source-check.json](source-check.json): AST·manifest·템플릿·원격 SHA 모두 참 |

## 1. 러너 lease 전달과 인수 실패 정책

**반례를 먼저 고정했다.** [runs/admission-r1-before-fix.txt](runs/admission-r1-before-fix.txt)는 h1 사본 그대로에서 돌린 결과다. 시험 원문은 [runs/test_admission-r1.py](runs/test_admission-r1.py)다. 이 원문에서 실패한 이유는 지시서가 짚은 결함과 같다.

- 러너가 `lease` 키를 거절했다(`CONFIG_KEYS_REJECTED`). 자식 설정에도 `lease`가 없었다.
- 임대를 거절당해도, 기동 ID가 바뀌어도 시작 POST가 나갔다.
- 인수 실패(미결 주문·조용함 미확정·장부 불일치·보조 감시 미준비)와 정상 운용 중 재기동(PIN_CHANGED·CAP_READ_STALE·읽기 예외)이 모두 **정지 POST**(보유 청산)로 갔다. 보조 감시도 핀이 바뀐 상태에서 정지를 보냈다(`FIRED`).

r1 시험기 자체에도 결함이 둘 있었다.

1. 유지 정책 클래스가 상속 때문에 기동 변경 시험을 중복으로 돌렸다.
2. 인수 마감 시험이 거절된 갱신 요청까지 '부여'로 셌다.

원문을 보존한 뒤 고쳤다([r1→현재 차이는 파일 비교로 확인](runs/test_admission-r1.py)).

**실제 발사 경로 시험.** `cont_runner.run`을 그대로 실행하고, 감시기(`cont_monitor.main`)·보조 감시(`cont_monitor.watchdog`)·keeper를 대역 프로세스로 띄웠다. 세 프로세스는 가상 시계 하나를 공유하며 결정적으로 돈다. 제품 임대 API·DB·계좌·시작/정지는 대역이다.

| 경우 | 결과(수정 뒤) |
|---|---|
| 정상 시작 | 자식 설정의 `lease`가 run-config와 같다. 최초 부여 POST가 **시작보다 먼저** 나가고, 시작은 1회, 정지는 0이다. 300초 동안 30초 간격 갱신이 8회 이상이다 |
| 보조 감시 준비 안 됨 | 임대 0, 시작 0, `cancel-start`. 수정 전에도 통과했다 |
| 갱신 거절 + GET은 유효 임대 표시 | 시작 0. GET만으로는 부여로 보지 않는다 |
| 기동 ID가 수용값과 다름 | 부여 0, 시작 0, 차단 표지 |
| 인수 정상 | 러너의 요청 0. 최초 부여를 확인한 뒤 `OBSERVING`으로 간다 |
| 인수 중 보조 감시 준비 안 됨 | 러너 `WATCHDOG_NOT_READY`, 감시기 보류(`TAKEOVER_NOT_ADMITTED`), 정지 0, OPEN 보유 유지 |

**바꾼 점**([runner diff](runs/diff-h1-to-r2-cont_runner.py.diff), [monitor diff](runs/diff-h1-to-r2-cont_monitor.py.diff), [keeper diff](runs/diff-h1-to-r2-lease_keeper.py.diff)):

- **러너**
  - `lease`·`backend_image`·`frontend_image`가 필수 키다. `lease_keeper.validate`와 정책 holder 검사를 시작 POST·잠금보다 먼저 한다. 세 키를 자식 설정에 그대로 넘긴다.
  - 시작 순서: armed → 보조 감시 준비 → 감시기가 POST 성공 뒤에만 쓰는 `lease-granted.json` → 주/보조 heartbeat가 30초 안인지 확인 → armed 뒤 45초 안이면 start 1회. 감시기의 시작 대기는 60초다.
  - 인수에서는 아무 요청도 보내지 않고 부여만 기다린다.
  - 직전 배치에 `hold.json`·`error.json`이 있으면 인수 대상이 아니다.
- **보류(HOLD)**
  - 정지·청산 POST 0, 임대 갱신 중단(감시기 종료).
  - 남기는 기록: `hold.json`(보조 감시가 먼저 본다) → `BLOCKED-*` → 경보 → `error.json`.
  - 제품은 임대가 없으면 #94 신규 매수만 거절하고, 매도·보호 청산은 허용한다.
- **보류로 가는 경우**
  - 인수 arm 실패
  - 최초 부여 전의 모든 정지 사유·예외
  - armed 뒤 300초 안에 부여 없음
  - PIN_CHANGED
  - keeper의 기동·설정 불일치(halted)
  - 다른 정지 사유·예외·보조 감시 발동 **직전에 핀을 다시 읽어 불일치**인 경우. 재기동 중 API·DB 공백이 CAP_READ_STALE·OBSERVATION_STALE·예외로 먼저 보이는 우회 경로를 막는다.
- **keeper**
  - 아래 코드는 일시 실패가 아니라 halted로 처리하고, 그 감시기에서는 다시 부르지 않는다. 새 값은 자동 수용하지 않는다.
    - 커널/제품 boot 불수용, 제품 임대 비활성
    - BOOT/PIN/HOLDER/HELD_BY_OTHER/NOT_MEMBER/TARGET/CONFIG/DISABLED/BAD_REQUEST/TTL 거절
  - 최초 부여 전 API를 부르지 않은 실패(감시 건강 미확인)는 다음 반복에 다시 본다. 이 덕분에 보조 감시가 준비된 직후 5초 안에 부여된다.

**유지한 정책**([KeptPolicies](monitor/test_admission.py)):

- 명시 중단(`OPERATOR_CANCEL`)은 인수 승인 전·핀 불일치여도 정지 1회다.
- 정상 운용 중 확정된 외부 활동(`FOREIGN_ACTIVITY`)은 정지 1회다.
- 임대 갱신 실패 자체로는 정지 0·차단 0이다(60반복).
- 승인 뒤 보조 감시 상실(`WATCHDOG_LOST`)은 정지 1회다.
- SETTLEMENT·RECONCILE·한도·시계 정지는 코드 경로가 그대로다. 기존 `test_cont`가 확인한다.

**기존 시험에서 바꾼 기대값**([test_cont diff](runs/diff-h1-to-r2-test_cont.py.diff), [test_lease_keeper diff](runs/diff-h1-to-r2-test_lease_keeper.py.diff)):

- 대역 설정에 새 필수 키를 넣고, 부여하는 임대 대역을 붙였다.
- 정책이 바뀐 4건:
  1. 인수 미결 → 정지 대신 보류
  2. 실행 중 핀 변경 → 보류
  3. lease 없는 설정 → 거절
  4. 제품 재기동 boot → halted·보류
- 기동 시각 접두 검사를 형식 검사로 바꿨다. 이미지·시각은 소스 상수가 아니라 배포 인수 기록에서 받는다.
- 수정 전 기대값으로 돌린 원문: [runs/existing-*-unmodified-tests.txt](runs/existing-test_cont-r1-unmodified-tests.txt). 깨진 것은 모두 설정 키였다.
- `test_lease_keeper.py`는 h1에서 CRLF였다. 사본은 다른 파일과 같은 LF로 두었고, diff는 줄바꿈을 무시하고 만들었다.

**보장하지 않는 것**:

- 보류는 #94 보유를 청산하지 않는다. 보유 중 보류되면 제품의 보호 청산·전략 매도에 맡기고, 사람이 확인한다.
- 감시가 동시에 소실되면 마지막 갱신부터 최대 90초 동안 잔여 승인이 가능하다(기존 계약 그대로).
- 핀 읽기 자체가 실패하면 '불일치'로 보고 보류한다. docker 조회 장애가 확정된 외부 활동 정지까지 보류로 바꿀 수 있다.

## 2. 제품·배포 설정 (`434aba54`, [patch](product-db064fbd..434aba54.patch))

- **`SupervisionLease.parse`**: 정규식이 19자리를 허용하므로 Long 범위를 넘으면 `NumberFormatException`이 났다. 이제는 `CONFIG_INVALID("회원 ID 범위 초과(Long)")`를 돌려준다. 그 결과 회원 밖(#203 포함) 실자금 신규 매수를 거절하고 지문은 `CONFIG_INVALID`다. LIVE 지원은 넓히지 않았다.
- **직접 시험**:
  - 범위 초과 3형태
  - `9223372036854775807` 정상
  - `DYNAMIC:94` 정상
  - 부분 설정(범위 초과 ID + 빈 값)은 '부분 설정'으로 무효
  - 무효 설정 인스턴스에서 `check(LIVE,203)`=`CONFIG_INVALID`
- **compose 4줄**: `TRADING_SUPERVISIONLEASE_{MEMBERS,HOLDER,REVIEWPIN,SETTLEGRACESECONDS}: ${SUPERVISION_LEASE_*:-}`. 비면 비활성, 부분 설정은 거절(기존 파서 그대로).
  - 같은 시험에서 compose에 4줄이 정확히 있는지 확인하고, Spring 실제 환경변수 출처 이름(`systemEnvironment`)으로 넣었을 때 `@Value` 키 4개에 묶이는지 확인했다.
  - 처음 시험(r2)은 대역 출처 이름이 달라 환경변수 매퍼가 적용되지 않았다. 시험기 결함이며 원문을 보존했다.
- **배포 값 제안**(`.env`, Codex 결정):
  - `SUPERVISION_LEASE_MEMBERS=DYNAMIC:94`
  - `SUPERVISION_LEASE_HOLDER=pair94-cont`
  - `SUPERVISION_LEASE_REVIEW_PIN=c6ae0074…7ef8`
  - `SUPERVISION_LEASE_SETTLE_GRACE_SECONDS=900`
- **줄바꿈**: 바뀐 3파일은 기존 블롭과 같이 CRLF로 저장돼 있다(db064fbd 블롭도 CRLF).

| 회차 | 결과 | 원문 |
|---|---|---|
| r1(수정 전) | 3건 중 1 실패, `NumberFormatException` | [product-runs/config-r1-red](product-runs/config-r1-red/) |
| r2 | 4건 중 1 실패, 대역 출처 이름(시험기) | [config-r2-harness](product-runs/config-r2-harness/) |
| r3 | 4/4 | [config-r3.txt](product-runs/config-r3.txt) |
| lease 3클래스 | Config 4/4·Api 4/4·Fingerprint 1/1 | [lease3-r1](product-runs/lease3-r1/) |

## 3. review-pin과 템플릿

- [policy-manifest.json](policy/policy-manifest.json)에 담은 것:
  - schema
  - 제품 SHA `434aba54…`
  - lease 정책(대상·회원 `DYNAMIC:94`·holder·유예 900·TTL 90·갱신 30)
  - 감시 정책(정산 유예 900·인수 승인 300·시작 창 45·유지 정지 사유)
  - 실행 파일 9개의 SHA-256
- 자기 해시와 배포 뒤 값(이미지·기동 시각·boot)은 넣지 않았다(source-check `no_self_reference`·`no_post_deploy_values`).
- [make_policy_manifest.py](make_policy_manifest.py)는 같은 입력이면 같은 바이트를 만든다. 두 번 생성해 같은 핀을 확인했다.
- 러너 `check_manifest` 확인 순서(시작·잠금 전):
  1. `review_pin` = 파일 해시
  2. 제품 SHA = `cont_monitor.PRODUCT`
  3. 정책 재구성 일치
  4. 9개 실행 파일 해시
- 반례: 핀 다름 → `REVIEW_PIN_NOT_MANIFEST_HASH`, 제품 다름 → `MANIFEST_PRODUCT_MISMATCH`, 파일 변조 → `SOURCE_HASH_MISMATCH`.
- 배포 뒤 값은 빈 템플릿으로 분리했다.
  - [deploy-acceptance-template.json](policy/deploy-acceptance-template.json): 서버 HEAD·이미지·나노초 StartedAt·재시작 수·backend 1개·기동 로그 줄·기동 직후 GET(enabled/configValid/members/holder/productBootId/무임대)·커널 boot_id
  - [run-config-template.json](policy/run-config-template.json): 핀은 채웠고 나머지는 `FILL`이라 러너가 `CONFIG_PLACEHOLDER_UNFILLED`로 거절한다.
- 핀은 인증 토큰이 아니다. 기존 Bearer 인증을 대신하지 않는다.

**복구 한계**:

- 이전 jar로 되돌리면 임대 관문이 사라진다. 그 구간은 감시 없이 신규 매수가 가능하다. 지문의 `entry.supervisionLease` 키 유무로 구간을 구분할 수 있다.
- 감시 사본은 `PRODUCT` 상수가 `434aba54`이므로 다른 제품 SHA에서는 시작 전에 `RUNTIME_PIN_MISMATCH`로 멈춘다(제어 0).
- 서버 Git HEAD가 `434aba54`가 아니면 실행되지 않는다.

## 4. Codex에게 남기는 것

1. 전체 회귀·jar·FE build(이번 제품 차분은 web-api 1클래스·시험 1개·compose뿐이다). PG lease 12건은 parse 경로만 바뀌어 다시 돌리지 않았다.
2. 배포 인수: 템플릿을 채운다. 1인스턴스, 기동 직후 무임대 GET, 활성 로그를 확인한다. 그다음 run-config에 이미지·StartedAt·boot 2개를 옮긴다.
3. 서버 실행 폴더에 `monitor/`의 9개 실행 파일과 `policy-manifest.json`을 바이트 그대로 둔다. 이 폴더는 `.gitattributes * -text`라 Git 블롭과 작업 파일이 LF 바이트로 같다.
4. 보류가 생기면 사람이 `hold.json`·차단 표지를 확인한 뒤에만 다음 가동을 한다(자동 해제 없음).

`strategy_profitability_proven=false`. 체크섬: [SHA256SUMS](SHA256SUMS).
