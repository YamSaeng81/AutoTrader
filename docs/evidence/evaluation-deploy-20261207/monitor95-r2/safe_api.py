"""localhost 전용 API 어댑터 — DYNAMIC#95 의 시작/정지/비상정지와 읽기 GET 3종만 허용한다.

LIVE#203 은 읽기 대상이다. LIVE 경로(시작·정지 포함)는 어떤 메서드로도 허용하지 않는다. 생성·설정 변경·직접 주문 경로는 없다.
인증값은 서버 프로세스 메모리에만 둔다. 성공 봉투 안의 error 도 실패로 본다.

12-03 adopt-r4 — 기대 실행 식별자(expectedStartedAt) 쿼리 1개만 추가로 허용한다.
- 허용: DYNAMIC#95 의 stop·emergency-stop 두 경로에 한해, 쿼리 키 expectedStartedAt 정확히 1개, 값은 사용자 등록의
  started_at_kst 원문(YYYY-MM-DDTHH:MM:SS[.1~6자리]+09:00)을 퍼센트 인코딩한 형식(':'→%3A, '+'→%2B)뿐이다.
  다른 ID·경로·쿼리 키·값 형식·start 의 쿼리·인코딩 안 한 '+'(서버에서 공백이 된다)는 거절한다.
- 이 쿼리가 있는 요청이 HTTP 오류로 끝나면 ControlRejected(HTTP 상태, 오류 코드)로 올린다. 코드는 본문 error.code 가 대문자·밑줄
  형식일 때만 꺼내고 그 밖의 본문 원문은 버린다. 쿼리가 없는 기존 요청의 동작은 그대로다.
"""
import json
import re
import urllib.error
import urllib.request

DYNAMIC_SID = 95
_GET = re.compile(r'/api/v1/(account/summary|trading/trial-cost-cap|settings/upbit/order-chance\?market=KRW-[A-Z0-9]{1,15})')
_POST = re.compile(r'/api/v1/dynamic-sessions/%d/(start|stop|emergency-stop)' % DYNAMIC_SID)
EXPECTED_KEY = 'expectedStartedAt'
_KST_ISO = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?\+09:00')
_KST_ENC = r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}%3A[0-9]{2}%3A[0-9]{2}(\.[0-9]{1,6})?%2B09%3A00'
_POST_EXPECTED = re.compile(r'/api/v1/dynamic-sessions/%d/(stop|emergency-stop)\?%s=%s' % (DYNAMIC_SID, EXPECTED_KEY, _KST_ENC))
_CODE = re.compile(r'[A-Z][A-Z0-9_]{0,63}')


class ControlRejected(Exception):
    """기대값 있는 제어 POST 가 HTTP 오류로 끝났다 — 상태와(형식이 맞으면) 오류 코드만 담는다."""

    def __init__(self, status, code):
        super().__init__('HTTP_%d%s' % (status, ':' + code if code else ''))
        self.status, self.code = status, code


def expected_query(started_at_kst):
    """등록 원문 시각 → 쿼리 문자열. 형식이 아니면 ValueError(호출자는 POST 를 보내지 않는다). 값을 다시 계산하지 않는다."""
    if not isinstance(started_at_kst, str) or not _KST_ISO.fullmatch(started_at_kst):
        raise ValueError('EXPECTED_STARTED_AT_REJECTED')
    return '?' + EXPECTED_KEY + '=' + started_at_kst.replace(':', '%3A').replace('+', '%2B')


def allowed(method, path):
    if method == 'GET':
        return _GET.fullmatch(path) is not None
    if method == 'POST':
        return _POST.fullmatch(path) is not None or _POST_EXPECTED.fullmatch(path) is not None
    return False


def _rejected(e):
    try:
        code = json.loads(e.read(4096)).get('error', {}).get('code')
    except Exception:
        code = None
    return ControlRejected(e.code, code if isinstance(code, str) and _CODE.fullmatch(code) else None)


def request(method, path, token, opener=urllib.request.urlopen, parse_float=None):
    if not allowed(method, path):
        raise ValueError('PATH_OR_METHOD_REJECTED')
    if not token or '\n' in token or '\r' in token:
        raise ValueError('AUTH_NOT_CONFIGURED')
    req = urllib.request.Request('http://127.0.0.1:8080' + path, data=None,
                                 headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
                                 method=method)
    try:
        with opener(req, timeout=25) as response:
            if response.status < 200 or response.status >= 300:
                raise ValueError('HTTP_NON_SUCCESS')
            data = json.loads(response.read(), parse_float=parse_float)
    except urllib.error.HTTPError as e:
        if _POST_EXPECTED.fullmatch(path) is None:
            raise                                   # 기존 요청은 종전 그대로
        raise _rejected(e) from None
    if (not isinstance(data, dict) or data.get('success') is not True or not isinstance(data.get('data'), dict)
            or 'error' in data['data']):
        raise ValueError('APPLICATION_NON_SUCCESS')
    return data['data']
