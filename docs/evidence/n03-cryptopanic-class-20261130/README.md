# N03 뉴스 오류 분류 — CryptoPanicSource null 독립 후보 (Claude 제출, 운영0)

2026-11-30 KST. [작업 지시](../dec-readiness-20261130/CLAUDE_TASK.md) §3. 운영 점검본 설치·cron·보고 재생성/재전송은 하지 않았다(0).

## 원문과 설치판 대조

- 11-30 10:00 원문([report](../dec-readiness-20261130/server-records/dec-observe-20261130-r1/report-20261130-1000/20261130-1000.txt))은 **🔴 미분류 ERROR 1**이다. 해당 줄은 `15:01:07.075 [scheduler-3] ERROR c.c.a.news.source.CryptoPanicSource - [CryptoPanicSource] 수집 실패: null`이다. 원문은 고치지 않았고 🟢로도 바꾸지 않는다.
- 설치판 `c669ccdc` `scripts/ops/daily_check.sh`의 `P_NEWS`는 `RssNewsSource(tokenpost_rss|coindesk_rss)`와 `CoinGeckoTrendingSource`의 `수집 실패: null`만 원인 미확인 🟡로 받는다(10-31 리뷰 기준: 보고된 원문 그대로만, 경계 밖은 🔴). **CryptoPanicSource는 빠져 있다.** 같은 판의 `test_daily_check.py`는 이 줄 형식(`다른 뉴스 출처(CryptoPanic)`)을 경계 밖 🔴 반례로 고정해 두었다. 당시 운영에서 관측되지 않은 형식이었기 때문이다. 설치판의 결함이라기보다 설계 범위 밖에 있던 것이다.
- 제품 7afb5df5/12af16c0의 `CryptoPanicSource.java:113`은 `log.error("[CryptoPanicSource] 수집 실패: {}", e.getMessage())`이다. 예외 메시지가 null이면 정확히 이 줄이 된다. 형식은 CoinGecko와 같다(sourceId 없음). **실제 실패 원인은 이 한 줄로 확정하지 않는다**(null 메시지 예외의 종류·통신 여부 미상).

## 후보

- 가지 `candidate/n03-cryptopanic-null-c669ccd` = **`225f2b75593caa6f3af266299aace3a198dba2bb`**(부모 c669ccdc)이다. 2파일, +15/−3이다.
- `daily_check.sh`: `P_NEWS` 묶음에 `CryptoPanicSource - \[CryptoPanicSource\] 수집 실패` 하나를 더했다. 앞은 기존과 같은 `\.` 고정이고 끝은 `: null$`이다. 출처별 집계에도 `CryptoPanicSource - `를 더했다. 날짜 주석에 "이날 뒤 보고부터, 그 전 보고의 🔴는 그대로"를 적었다. 넓은 정규식(로거 전체·임의 메시지)은 쓰지 않았다. 후보 파일 sha256은 `e5f7f740…`(이 폴더 `daily_check.candidate.sh`와 같음)이다.
- `test_daily_check.py`: 원문 CryptoPanic 1줄 → 🟡 `출처별: CryptoPanicSource 1`·미분류 0을 양성 사례로 넣었다. 기존 반례 하나를 다음 다섯 반례로 바꿨다: null 아님(Connection reset)·덧붙임·XCryptoPanicSource·다른 로거의 같은 문구·sourceId 붙은 형식. **이 PG 기반 시험기(cat-rt-pg 컨테이너 필요)는 이번에 실행하지 않았다.** 컨테이너가 없었고, 시험 DB를 새로 세우는 일은 범위 밖이다. 파이썬 구문 검사만 통과했다.

## 파일 입력 시험 — `test-r1` 13/13

`test_news_class.py`는 원본·후보 `daily_check.sh`에서 실제 `P_*` 6줄과 `by_src` 줄을 그대로 꺼내 ERROR 분류 파이프라인만 Git Bash로 돌린다. 같은 입력 파일을 양쪽에 넣는다.

| 사례 | c669ccdc | 후보 |
|---|---|---|
| 원문 CryptoPanic null(로그 접두 포함 / 보고 원문 줄) | 미분류 1 | 🟡 뉴스 1, 미분류 0, `CryptoPanicSource 1` |
| 기존 3종 + CryptoPanic | 뉴스 3 · 미분류 1 | 뉴스 4 · 미분류 0, 출처 4종 각 1 |
| 기존 3종만 | 뉴스 3 | 뉴스 3(불변) |
| Connection reset·null 뒤 덧붙임·XCryptoPanicSource·매매 로거가 같은 문구·저장 실패 문구·sourceId 붙은 형식·DB 오류 문구 안의 CryptoPanicSource·UNKNOWN 주문 오류 | 미분류 1 | **미분류 1(그대로)** |
| CryptoPanic WARN HTTP | 0 | 0 |

## 경계와 남은 판단

- 이 후보를 설치하면 정기 점검 설치판 SHA가 c669ccdc에서 바뀐다. 그러면 [F1 초안](../f1-source-44ab73de-20261130/README.md)의 `INSX` 대조(`INSTALLED_SHA c669ccdc…`·셸 `ff0a5d7d…`)가 멈춘다. **12-01 시작 전에는 설치하지 않는 것이 안전하다.** 설치 여부와 시점, F1 핀 갱신은 Codex가 정한다.
- 수용·설치돼도 11-30 10:00 원문의 🔴는 소급해 바꾸지 않는다. 최종 S의 경보 판단에는 원문 🔴와 당일 현재 확인을 따로 남긴다.
- 기존 `P_NEWS`와 마찬가지로 줄 시작에 고정하지 않는다. `.CryptoPanicSource - [CryptoPanicSource] 수집 실패: null`이 다른 로거 메시지의 **끝에 그대로** 붙은 비현실적인 줄은 🟡로 셀 수 있다. 기존 RSS/CoinGecko 규칙과 같은 성질이며 이번에 넓히지 않았다.
- 다른 뉴스 문제 개선·재시도 정책·LLM 호출 범위는 다루지 않았다.
