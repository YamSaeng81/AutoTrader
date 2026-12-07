# Claude 독립 검토 — history_bytes.py (maintenance-history-read-20261207)

대상: `../maintenance-history-read-20261207/history_bytes.py` (커밋 5a18f9c8 기준). 운영 호출0, 원본 raw·제품·감시·체크섬 변경0. 임시 사본만 변조.

## 결론
기존 5시험은 그대로 통과한다(재실행 확인). 그러나 **매니페스트를 함께 갱신한 자기 일관적 변조** 반례 4건이 통과한다(`test_history_counterexamples.txt`, 4/4 ok = 반례 재현).
고정 해시로 묶인 것은 `transition-record`, 이전 `handover-consumed`, record가 가리키는 6개 참조, 차단 표지 8개뿐이다. 그 밖의 현재 배치 파일은 호출자가 주는 매니페스트로만 묶인다.

| # | 반례 | 결과 |
|---|---|---|
| A | 현재 `transition-approval.used.json`을 바꾸고 consumed.spec·observer.transition의 approval_sha256만 새 해시로 맞춤 | 통과. 표지 이름 `TRANSITION-APPROVAL-fad3…`의 해시와 approval_sha256을 대조하지 않음 |
| B | 현재 run-config 임대·observer 임대·lease-granted의 product_boot_id를 같은 가짜 값으로 바꿈 | 통과, `first_grant_evidence: true` |
| C | 원점 배치 `hold.json` 내용 변조 + 매니페스트 갱신 | 통과, `files_checked: 34` 그대로 |
| D | 무관한 파일 추가 | 통과, `files_checked: 35` |

## 의미
- "최초 부여 기록 연결"은 고정 참조가 아니라 매니페스트 신뢰에 의존한다(A·B). 매니페스트 자체가 고정 SHA로 묶이지 않으면 승인·임대 연결은 검증된 것이 아니다.
- `files_checked`는 "해시가 매니페스트와 일치"한 파일 수이며 의미 연결 수가 아니다(C·D). 결과에 "연결 확인 8+8 / 해시만 일치 N"을 분리하는 편이 오해를 줄인다.
- 제안(제품 수정은 Codex 몫): 매니페스트 SHA 고정, 표지 이름의 승인 해시 = approval_sha256 대조, 표지 이름의 배치 = PREVIOUS 대조, 매니페스트 키 집합 고정.
- `admission_authorized: false`와 NOT_CHECKED 4항목은 유지되므로 현재 승인 판정으로 섞이는 경로는 보지 못했다.
- 미검증 유지: 전체 과거 고리 의미, 현재 DB·/proc·임대·HOLD.

## r7 지시 §1·§2
이번 세션에서는 수행하지 않았다(500ms 예산·보호 청산 연결 검토, 수집기 12번째 칸). 이전 Claude 결과 커밋에서도 해당 항목은 찾지 못했다. 다음 독립 항목으로 남긴다.
