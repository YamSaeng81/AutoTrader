"""localhost 전용 API 어댑터 — DYNAMIC#94 의 시작/정지/비상정지와 읽기 GET 3종만 허용한다.

LIVE#203 은 읽기 대상이다. LIVE 경로(시작·정지 포함)는 어떤 메서드로도 허용하지 않는다. 생성·설정 변경·직접 주문 경로는 없다.
인증값은 서버 프로세스 메모리에만 둔다. 성공 봉투 안의 error 도 실패로 본다.
"""
import json
import re
import urllib.request

DYNAMIC_SID = 94
_GET = re.compile(r'/api/v1/(account/summary|trading/trial-cost-cap|settings/upbit/order-chance\?market=KRW-[A-Z0-9]{1,15})')
_POST = re.compile(r'/api/v1/dynamic-sessions/%d/(start|stop|emergency-stop)' % DYNAMIC_SID)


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
