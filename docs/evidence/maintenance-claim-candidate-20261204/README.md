# 주말 C1 — Codex 승계 중복 방지 핵심 부품 후보

Codex가 직접 설계·구현한 C1의 첫 부품이다. **전체 승계 프로토콜 완료나 운영 실행 승인이 아니다.** 이전 transition 상한2·실제 감시 c9cf1cfe·운영 코드·기존 표지는 변경하지 않는다. 서버·DB·임대·세션·주문·배포 호출0이다.

## 구현한 것

`claim_once.py`는 신뢰할 수 있는 전용 로컬 폴더 안에서 이전 배치+실행 시각에 대한 소비 표지를 한 번만 만들고, 승인 원문·전환 원문·영수증을 보존한다. 별도 폴더의 mkdir을 경쟁 지점으로 사용하므로 여러 승인·다른 후속 배치가 동일 이전 실행을 동시에 소비할 수 없다. 기존 표지는 읽거나 지우지 않는다. 최초 생성 뒤 실패하면 그 표지는 소비된 채 남고 자동 복구·재시도·정리는 없다.

- 승인 전체 원문 해시를 전환 기록 바이트에 묶는다. 중복JSON키·NaN/Infinity·모르는 스키마/칸·형식 오류는 거절한다.
- 승인 창은 최대60분, 정확한 Decimal 마이크로초 시각으로 판정한다. 확인 함수 전후 및 기록 뒤 확인에서도 만료를 다시 본다.
- `1796182967.1`과 `1796182967.100000`은 같은 실행으로 정규화해 같은 표지를 경쟁한다. 표기 차이로 승인 소비가 두 번 되지 않는다.
- 전환 대상에는 이전/다음boot·제품/이미지/검토핀·이전근거해시를 묶는다. 해당 값의 실제 일치 여부는 앞으로 연결할 전체 상태/원문 검증 함수의 몫이다. 형식이 맞는 문자열만으로 실제 검증됐다고 보지 않는다.
- 확인 함수가 정확히True가 아니거나 예외가 나면 허용하지 않는다. 반환 영수증은 명시적으로 CLAIM_RECORDED_NOT_A_LEASE이며 임대 부여 API·제어 호출이 없다.

## 직접 시험17/17

정상1회, 같은 승인 재사용, 다른 승인/후속배치, 실제12스레드 동시경쟁(1성공/11거절), 확인불명·상태변경, 기록 중 만료, 확인 함수 대기 중 만료, 시각 표기 차이 재사용, 원문 변조, 마이크로초 경계,60분 초과, 손상JSON, 같은boot, 실제 파일쓰기 실패 후 재사용, 없는부모폴더 거절, 실행시각 변경을 확인했다. 가짜 REST/SSH도 사용하지 않았고 임시 로컬 파일만 만들었다. 기존 OLD-MARKER 바이트는 그대로다.

초기 구현의 검사후 시각 재확인·실행시각 정규화 두 부분을 제외한 비교 사본에 최종17시험을 적용하면3건이 실패한다. 정지 회차가 아니라 차이의 효과를 확인하는 의도된 비교이며 early-implementation-comparison.txt에 보존했다. 최종본은17/17이다. 모든 운영 환경·다중 프로세스·파일시스템 장애를 실증했다는 뜻은 아니다.

## 미구현과 실제 적용 금지

- 이전 r9 전환 기록/승인/소비/전체 파일 목록의 의미 연결과 실제 `/proc`·DB·유효임대 검증을 아직 연결하지 않았다. 테스트의 gate는 대역이며 운영 인수 근거가 아니다.
- 12-04 보존 `actual-files/new-record.json`은 선행 handover 소비 파일 해시 `7cd34322…`를 참조한다. 저장소의 `handover-consumed-20261203-r1.from-read.json` 원문 SHA-256은 `29021544…`라 일치하지 않는다. 이 fixture를 실제 원문 대체물로 쓰지 않았고, 선행 파일의 정확한 바이트가 별도 읽기 보존자료로 확인되기 전에는 실제 체인 연결을 수용하지 않는다. 요청 필드와 고정 실행 식별자는 `docs/evidence/weekend-auto-core-20261204/C1_READ_REQUEST.md`에 있다.
- 이전 감시의 정상 계획HOLD·실제 프로세스 종료·보유/미결/정산0을 확인해야 한다. 현재 감시를 멈춰 그 상태를 만들지 않는다.
- 전용 부모 폴더는 신뢰할 수 있는 로컬 경로라는 전제다. 적대적인 부모 경로 바꿔치기·공유파일시스템·전원단절 내구성은 해결했다고 주장하지 않는다.
- 최종 확인과 실제 미래 임대 요청 사이 경합은 남는다. 이 부품만으로 원자적 인수나 새 실행 보호를 보장하지 않는다.
- 기존 사용자 직접 최초 임대 계약을 유지한다. 원문/승인 준비와 실행은 별개다.

## 다음 Codex 작업

이전 전환의 원문 검증·실행/boot/표지 바이트·프로세스/임대/DB 상태 확인을 이 부품 앞뒤에 연결한다. 그다음 새 러너에 연결해 승인 복제·상태 변경·기록 실패·최초부여 직전 경계 시험을 수행한다. 연결 전에는 운영에 설치하지 않는다. Claude는 기존 주말 A2~A4를 진행하며 이 핵심 구현은 Codex 담당이다.

## 주말 오프라인 러너 경계 보강

`runner_candidate.FileOnlyRunner.tick_offline()`을 오프라인 하네스의 지원 진입점으로 추가했다. 이 진입점은 attach 시 고정한 Keeper/API/pregrant 객체를 비교하고, API 또는 pregrant가 재할당됐으면 Keeper를 실행하기 전에 거절한다. 따라서 지원 진입점에서 falsy pregrant가 POST 분기로 이어져 Keeper가 `api_post_called=true`를 남기는 G11 재현과 G12의 API 교체 우회는 차단된다. 무변경 정상 preflight도 기존처럼 명시적 offline-only 거절로 끝난다.

이것은 r9 Keeper 자체를 봉인하지 않는다. 직접 `keeper.tick()`을 호출하거나 검사와 실행 사이에 동시 변경을 가하는 코드는 이 후보 계약 밖이며, 이 메서드는 원자성/운영 인수/실제 임대 안전성을 제공하지 않는다. 단일 스레드 파일 전용 시험 경로의 방어만 확인했다. r9 원문과 일반적인 Keeper 로그 의미는 바꾸지 않았다.

## Claude G16/G17 후속 (2026-12-04)

독립 검토 `0f8a903b`의 G16에 따라 adapter가 backing API로 POST 메서드를 전달하지 않는 기존 직접 단언을 복원하고, 러너의 falsy `pregrant` 사전 재할당 시험을 별도 assertion으로 유지했다. G17에 따라 read-only GET adapter는 callback 반환 직후 `keeper.api`가 여전히 adapter인지 검사한다. callback 중 재할당되면 안전한 offline callback을 복원한 뒤 거절하여 Keeper가 POST 단계로 진행하지 못한다.

관련 경계 시험 `python -m unittest -v test_offline_gate.RunnerBoundary`: 7/7 통과, skip0. 직접 `keeper.tick()`은 지원 runner seam을 우회할 수 있고, adapter가 POST callback을 거절하면 Keeper 내부에서 `api_post_called=true`로 기록될 수 있다. 이것은 실제 backing API POST가 발생했다는 뜻이 아니다. 이 후보는 동시 thread mutation, 원자적 handoff, 실제 임대를 해결하지 않는다.

## 오프라인 러너 후속 — preflight 실패 시 소비 표지 분류 보존 (2026-12-04)

`prepare()`가 소비 claim을 만든 뒤 게이트 또는 receipt 문제로 첫 preflight가 거절되면 러너가 `consumed=None`으로 덮던 경계를 수정했다. 이제 성공한 prepare 또는 `ClaimFailure(consumed=True)`를 내부 상태에 기록하고, 후속 preflight 예외에서도 그 소비 상태를 유지한다. 기록된 claim 폴더는 지우거나 재시도하지 않는다.

- 오프라인 회귀 4/4, 실패0·오류0·skip0: post-claim gate 거절, receipt 기록 실패 후 preflight, 최초 부여 직전 상태변경, claim 폴더 reparse point 거절.
- 실행 결과 해시/범위는 `docs/evidence/weekend-auto-core-20261204/C1_RUNNER_FAILURE_FOLLOWUP.json`에 기록했다. 처음 호출은 unittest class selector가 잘못되어 2개 유효 사례 통과 + 2개 loader error였으며, 올바른 `RunnerBoundary` selector로 4/4를 확인했다.
- 범위는 Python 파일/로컬 fixture 뿐이다. r9·운영·실제 임대·동시성·원자적 handoff에는 적용하지 않았다. 전체 C1 test suite 및 Gradle full build는 반복하지 않았다.