# 기동 후 ERROR 인수 보완

11:12:29 제품 반영은 완료됐으나 첫 추가 인수는 STARTUP_ERROR_REQUIRES_REVIEW로 거절됐다(전송 stderr SHA와 고정 사유 해시 대조로 식별). 자동 재기동/재시도는 하지 않았다.

서버에서 로거·시각·공개 마켓 코드·404/Code not found 표지만 읽었다. 세 건은 모두 UpbitRestClient의 KRW-BLAST/BONK/STORJ 각1건이다. 12-01 22시 보존 보고에도 이 세 마켓/404가 기록돼 있고, 이번 제품 차분에 UpbitRestClient는 없다. underlying 상장 상태/원인은 확정하지 않는다. 건강UP/정산·보유·미결0/새 임대 설정 유효를 별도로 확인했다.

따라서 새 인수 원문은 **정확히 이 로거+각3마켓1회+404+Code not found** 조합만 기존 경고로 남긴다. 개수/마켓/로거/코드가 다르거나 다른 ERROR가 하나라도 있으면 계속 거절한다. 원문 N03 🔴는 바꾸지 않는다. 경고 포함 인수와 무오류 인수를 구분한다. 94 시작·임대 부여·주문은 이번 인수에 없다.

원래 accept_rollout.py/첫 실패 전송 기록은 보존한다. 새 원문은 accept_rollout_v2.py, 관측/준비 연계도 별도 v2 사본이다.
