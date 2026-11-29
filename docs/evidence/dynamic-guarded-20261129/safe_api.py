"""localhost 전용 API 어댑터 — 등록된 두 세션의 시작/정지와 읽기만 허용한다. 생성·설정 변경·직접 주문 경로는 없다.

인증값은 서버 프로세스 메모리에만 둔다. 앱이 성공 봉투 안에 error 를 넣어 돌려주는 경우(계좌 요약 실패)도 실패로 본다.
"""
import json
import re
import urllib.request

LIVE_SID = 215
DYNAMIC_SID = 94
_GET = re.compile(r'/api/v1/(account/summary|settings/upbit/order-chance\?market=KRW-[A-Z0-9]{1,15})')
_POST = re.compile(r'/api/v1/(trading/sessions/%d/(start|stop)|dynamic-sessions/%d/(start|stop|emergency-stop))'
                   % (LIVE_SID, DYNAMIC_SID))


def allowed(method, path):
    if method == 'GET':
        return _GET.fullmatch(path) is not None
    if method == 'POST':
        return _POST.fullmatch(path) is not None
    return False


def request(method, path, token, opener=urllib.request.urlopen, parse_float=None):
    if not allowed(method, path):
        raise ValueError('PATH_OR_METHOD_REJECTED')
    if not token or '\n' in token or '\r' in token:
        raise ValueError('AUTH_NOT_CONFIGURED')
    req = urllib.request.Request('http://127.0.0.1:8080' + path, data=None,
                                 headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
                                 method=method)
    with opener(req, timeout=25) as response:
        if response.status < 200 or response.status >= 300:
            raise ValueError('HTTP_NON_SUCCESS')
        data = json.loads(response.read(), parse_float=parse_float)
    if (not isinstance(data, dict) or data.get('success') is not True or not isinstance(data.get('data'), dict)
            or 'error' in data['data']):
        raise ValueError('APPLICATION_NON_SUCCESS')
    return data['data']
