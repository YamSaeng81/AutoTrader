[정기 점검] 🔴 이상 1건
실행 2026-12-07 10:00 KST · 구간 12-06 22:00 ~ (12시간) · 운영 bf2514f5 · 점검 스크립트 c669ccdc6e24
🔴 미분류 ERROR 11건
🟡 캔들 판정 불가 ERROR 3건
🟡 외부 통신 실패 ERROR 10건
🟡 66세션 경보: 적재 뒤처짐 12회 — 전부 거래지원 종료 확인 마켓(KRW-BLAST), 다른 코인 이상 없음
—
앱: running · 재시작 0 · 기동 2026-12-04T05:16:51.421692006Z · 이미지 f6ef5ba9e1c9
로그 범위: 요청 12-06 22:00 ~ 실행 시각 · 현재 컨테이너 생성 12-04 14:16:50(구간 시작 전·같음 — 재생성 공백 없음)
DB: Flyway 96 · SID 203 밖 실자금 보유 0 · 미결 0 · 정리 대기 0 · 격리 대상 0 · 66세션: 원래 66 중 RUNNING 63 · 지정 종료 STOPPED 3/3(576 577 578) · 구간 SID 203 밖 실자금 매수 0
SID 203: RUNNING · 잔액 20200.00 · 보유 0 · 미결 0 · 구간 주문 매수 0 매도 0 · 정산 확인 불가 0 · 보고값≠반영값 0 · 미해결 정산 불일치(전체) 0
BTC H1 입력(관측 12-07 10:00:01 KST): B1 true · 최신 완료 봉 12-07 09:00 · 필요 12-07 08:00(2분 유예) · B3 최근 20일 마감 봉 20/20
텔레그램(구간): 성공 2 · 큐 진입 실패 0 · 마지막 성공 2026-12-07 04:19
ERROR(구간): 전체 24 · 공유 풀 미등록 0 · 캔들 판정 불가 3 · 상장 폐지 404 0 · 통신 실패 10 · 미분류 11
ERROR(원인 미확인 🟡): 보조 뉴스 수집 실패 0 · KRW-BLAST 보충 수집 실패 0
캔들 판정(구간, 로그 시각 UTC): 대상 3 · 마지막 관측 재개 0 · 재개 미관측 3
  · KRW-XCN:H1 불가 15:02:38 · 마지막 관측: 판정 불가 — 재개 미관측(현재 미회복 확정 아님)
  · KRW-EUL:H1 불가 18:30:36 · 마지막 관측: 판정 불가 — 재개 미관측(현재 미회복 확정 아님)
  · KRW-AZTEC:H1 불가 23:31:00 · 마지막 관측: 판정 불가 — 재개 미관측(현재 미회복 확정 아님)
  · 15:00:57.692 [scheduler-2] ERROR c.c.api.service.LiveTradingService - [§9] REST ticker fallback 실패: request timed out
  · 15:01:17.694 [scheduler-3] ERROR c.c.api.service.LiveTradingService - [§9] REST ticker fallback 실패: request timed out
  · 15:01:46.588 [HttpClient-60-Worker-2] ERROR c.c.e.upbit.UpbitWebSocketClient - Upbit WebSocket 오류: Connection reset
  · 15:23:40.079 [scheduler-4] ERROR c.c.a.news.source.UpbitNoticeSource - [UpbitNoticeSource] 수집 실패: Connection reset
  · 15:23:40.280 [scheduler-4] ERROR c.c.a.news.source.CryptoPanicSource - [CryptoPanicSource] 수집 실패: Connection reset
66세션: 🔴 적재 뒤처짐 12회