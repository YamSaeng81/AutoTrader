# v1.265 운영 API 실제 거절 경계

사용자의 실운영 시험 계속 지시에 따라11-29 실제 운영1b719645/이미지66c4eba8을 확인하고 네 가지 서로 다른 잘못된 생성 요청만 보냈다. 세션 시작·거래소 호출0이다.

| 요청 | 실제 결과 | 검사 기록 |
|---|---|---|
| initialCapital=9999 | HTTP400 | 첫 검사기가 errorCode를 읽어 FAIL로 기록. 실제 ApiResponse는error.code이며 오류 코드 원문은 보존되지 않았으므로 이 행을 사후 PASS로 바꾸지 않음 |
| maxInvestment=4999 | HTTP400 / VALIDATION_ERROR | PASS |
| maxEntries 숫자2 | HTTP400 / BAD_REQUEST | PASS |
| maxEntries 문자열1 | HTTP400 / BAD_REQUEST | PASS |

첫 요청을 다시 보내지 않고 서버에 남은 결과만 읽었다. 잘못된 검사/원문·전송 종료값·stderr길이/해시는 그대로 보존했다. 나머지3건은 새 실행 원문으로 각각1회만 보냈다.3건 전후 최신 LIVE ID213·REAL LIVE주문163건·REAL 실행0이 같았다. 실제 생성·실주문 증가가 없다.

새 제품/PG/회귀/jar/설정 변경0이다. 위험/소유/정산의 모든 실패를 검증했다고 쓰지 않고, 이4요청의 실제 API 거절만 확인한 범위다.
