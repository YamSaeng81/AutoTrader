# 12-04 Claude 독립 검토 — Codex 집계 보완(segments_checked.py) 반례 검토

지시: [CLAUDE_NEXT](../review-ops-next-20261204/CLAUDE_NEXT.md). 운영 조회·설정·배포·임대·세션·주문·텔레그램 0, Java 회귀·jar·FE 빌드 0. 원본·현재 운영·감시 핀 수정 0. 기존 전체 시험 반복 0.

## 결론 — 범위 안 추가 반례 없음

원문 r9 대비 두 조건 변경(`metric_defects` 키·사유 검증, `unknown_tokens` 형식·존재 검증)에서 해석 못한 자료가 확정 0이나 정상 평가로 바뀌는 반례는 찾지 못했다. 수정 제안은 없다.

| 입력 | 고정 해시(각 폴더 SHA256SUMS와 일치) |
|---|---|
| `review-ops-next-20261204/segments_checked.py` | `f8ce0174…ebac0` |
| `claude-r7-followup-20261204/scan-read11/scan11.py`(실제 파서 scan11/1) | `373fc882…17e3e` |
| `claude-ops-next-20261204/cause-r9/segments.py`(원문 r9) | `95d56650…aefd4` |

## 시험 — [test_review.py](test_review.py), [결과](test_review.txt) 5/5

`python -I -B -X utf8 test_review.py` (subprocess·소켓 차단)

- **A. 실제 파서 출력:** scan11/1의 `scan11_parse_line`으로 만든 11개 줄 모양(정상, 캔들부족만, null, 음수, 모르는 `k=v`, `=` 없는 토큰, 중복, 중간 누락, 끝 잘림, 감시 null, 머리 잘림)을 수정본에 넣었다. 새 거절 `METRIC_DEFECTS_INVALID`·`UNKNOWN_TOKENS_INVALID`는 실제 출력에 한 번도 걸리지 않았다. 정상 행 2개는 원문 r9와 같은 사건으로 나왔다. 결함 행은 모두 결측이었고 잔여(칸 없는 BUY)도 미확정이었다. `unknown_tokens`가 있는 행은 `{*: UNKNOWN_TOKENS}`이고 평가는 판정 불가였다.
  - 실제 파서는 `metric_defects`를 비어 있지 않은 경우에만 쓰고, 키는 11칸 이름, 사유는 5종 문자열만 쓴다. `unknown_tokens`도 비어 있지 않은 문자열 목록일 때만 쓴다. 그래서 `{}`·`[]`는 파서가 만들지 않는 모양이며 '없음'과 같은 뜻이다.
- **B. 손상 입력 조합 363개:** `metric_defects` 11종(없음, `{}`, null, 목록, 문자열, 정상 칸결함, 모르는 키, 모르는 사유, 소문자 사유, 숫자·목록 사유) × `unknown_tokens` 11종(없음, `[]`, null, 0, false, 문자열, `''`, 객체, 비문자 원소, `['x']`, `['']`) × 줄 상태 3종.
  - 확정 행(결함 없음 + 잔여 확정)은 'metric_defects 없음/`{}`' + 'unknown_tokens 없음/`[]`' + COMPLETE 조합뿐이었다.
  - 정상 칸결함 `{HOLD:NULL}`만 있으면 HOLD만 결측이고, 잔여는 미확정, 평가는 SELL=1에 따라 참이다. 이것은 의도한 칸 단위 결측이다. 줄 상태가 DEFECT여도 PARTIAL_LINE이어도 같다. PARTIAL_LINE에 TRUNCATED 아닌 결함만 있는 모양은 파서가 만들지 않지만, 결과는 DEFECT와 같으며 확정 값이 새지 않는다.
  - 그 밖의 조합은 모두 행 전체 결측이었고 평가·잔여 모두 미확정이었다.
- **B2. 모두 0인 행:** 감시 0, 11칸 0인 행에 해석 못한 자료(모르는 토큰, 형식 불명 토큰, 모르는 결함 키·사유)가 있으면 '평가 없음(False)'이나 잔여 0으로 확정되지 않는다.

## 범위 밖 관찰(수정 요청 아님, 판단은 Codex)

- `watched_defect` 키가 있는데 값이 거짓 값(null, `''`, 0, false, `[]`, `{}`)이면 무시된다. 감시 수가 정상이고 줄 상태가 COMPLETE이면 정상 행이 되고 잔여가 확정된다(시험 C에 현재 동작으로 고정). 원문 r9부터 같은 동작이며 이번 두 조건 변경과는 관계없다. 실제 파서는 이 모양을 만들지 않는다(`watched_defect`가 있으면 감시 수는 None). 모르는 참 값(예: `'WHAT'`)은 이미 미확정으로 처리된다.
- 같은 원칙을 적용하려면 최소안은 두 군데(`s.get('watched_defect')` 판정과 줄 상태 대조)를 `'watched_defect' in s` 기준으로 바꾸는 것이다. 지시 범위 밖이므로 구현하지 않았다.

## 파일

`test_review.py`, `test_review.txt`, `README.md` — 체크섬은 [SHA256SUMS](SHA256SUMS).
