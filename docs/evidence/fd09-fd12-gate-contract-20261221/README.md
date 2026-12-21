# Wave 3A FD09·FD12 로컬 검증

2026-12-21, 독립 워크트리 `w3-fd09-fd12-1221`, 기준 SHA `cccf1e8611a6c8fdbaae8f2f6b42f94981441d56`. 운영 SSH·배포·push 없음. 운영 Java·Flyway·FE·공용 인계/PROGRESS 변경 없음.

## 변경

- `scripts/ops/verify_release_gate.ps1`: UTF-8 BOM 유지. 기본 G1~G7B 보존, G7A에 신규 계약 테스트 연결. `-OnlyOpsGate`로 G8/G9만 실행하며 기존 SkipGradle/SkipPython/SkipFrontend 유지.
- G8: Windows PowerShell 5.1 강제, `scripts/ops` 하위 PS1 전체(라이브러리 포함) 엄격 UTF-8·BOM·파서 및 금지 OutputEncoding 대입 검사, 별도 프로세스에서 실행 경계/롤백 자가시험 실행.
- G9: 변경 유무와 무관하게 Git 추적 파일 전체의 금지 파일·개인키/토큰·거래소 키 대입을 검사. 출력에는 파일명과 분류만 기록. 기존 `SHA256SUMS.bundle`은 이름과 전 행 체크섬 형식을 모두 만족할 때만 증적 목록으로 인정. 기존 리허설의 rt/ob 가짜 키는 정확한 네 값만 예외 처리. 경계 시험의 `OTHER` 값과 기존 보안 검사기의 정규식 리터럴은 해당 고정 파일/값 조합에서만 예외 처리하며 일반 경로에는 적용하지 않음.
- [계약 명세](../../ENGINE_CONTRACT_SPEC_FD12.md): 엔진별 판단·체결·원가·위험 및 H4/무거래 예외 매트릭스. 신규 `Fd12EngineContractParityTest`는 기존 두 스위트가 다루지 않은 정산·분류·시간/공식 경계 5건 보강.

## 실행 및 결과

Windows PowerShell `5.1.26100.10248`에서 실행:

```powershell
powershell -NoProfile -File scripts/ops/test_ops_exec_guard.ps1
powershell -NoProfile -File scripts/ops/test_fd07_rollback_compat.ps1
powershell -NoProfile -File scripts/ops/verify_release_gate.ps1 -OnlyOpsGate
.\gradlew.bat :web-api:test --tests '*EngineBehaviorParityTest*' --tests '*EngineParityTest*' --tests '*Fd12EngineContractParityTest*' --offline
```

| 검사 | 결과 |
|---|---|
| 실행 경계 자가시험 | 23 PASS, 0 FAIL, 실제 SSH 0회 |
| FD07 롤백 자가시험 | BOM/parser/SQL/DryRun/host guard/report PASS, SSH calls=0 |
| G8 | PS1 49개, BOM 누락 0·UTF-8 오류 0·PS5.1 파서 오류 0·금지 대입 0, 두 자가시험 PASS |
| G9 | 추적 36,543개 파일 검사, 위반 0, 인덱스 셸 LF, 체크아웃 CR 5개 별도 표시, PASS (37.3초) |
| EngineBehaviorParityTest | 5개, 실패/오류 0 |
| EngineParityTest | 29개, 실패/오류 0 |
| Fd12EngineContractParityTest | 5개, 실패/오류 0 |
| Gradle | BUILD SUCCESSFUL, 39개 전체 통과. 기존 SecurityManager 제거 예정 경고만 관측 |

별도 임시 Git 저장소의 음성 시험에서 BOM 없는 PS1+금지 OutputEncoding 대입+파서 오류 1건+자가시험 비정상 종료를 G8이, `.env`+합성 거래소 키+인덱스 CRLF 셸을 G9가 모두 거절했고 프로세스 종료코드는 1이었다. 첫 임시 저장소 실행은 HEAD 없는 상태로 본 검사 전에 실패하여 근거에서 제외하고, fixture HEAD 생성 뒤 재실행 결과만 사용했다.

## 판정 범위·남은 한계

G9 셸 줄바꿈은 기존 G3처럼 **Git 인덱스의 고정 입력**을 판정한다. 현재 운영 셸 5개는 `i/lf w/crlf`인 Windows 체크아웃이며, G9가 개수를 별도로 표시한다. 작업트리 셸의 CR을 통과로 오해하지 않도록 구분하고, 허용 범위 밖 셸은 변경하지 않았다.

민감정보 검사는 알려진 패턴 기반이며 전체 Git 과거 이력이나 NUL 포함 바이너리 내용의 비밀을 보증하지 않는다. G8/G9 단독 실행으로 G1~G7B 전체 빌드 통과를 주장하지 않는다. FD12의 실체결·모의체결 차이와 미확정 범위는 계약 명세 §4에 기록했다. 운영 설정/성과는 읽거나 판정하지 않았다.

## 최종 판정

지정 PowerShell 시험, G8/G9 양성·음성 시험, Java 패리티 39개 모두 기대 결과를 만족했다. `git diff --cached --check` 통과. 최종 게이트 실행 후 스크립트 변경은 설명 주석의 기존 게이트 개수 표현 정정뿐이다. 제출 커밋은 이 문서를 포함한 단일 로컬 커밋이며 SHA는 총괄 보고로 전달한다.
