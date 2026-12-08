"""localhost 전용 감시 임대 API 어댑터 — 임대 상태 GET 1개와 갱신 POST 1개만 허용한다(12-02).

기존 safe_api.py 는 바이트 그대로 두고(시작/정지/비상정지·읽기 GET 3종), 임대 경로는 이 파일에만 둔다. 정지·청산·생성·설정 경로는 없다.
갱신 본문은 고정 키 5개만 보내며 TTL 은 정수(bool 제외) 1~90. 제품이 2xx 가 아닌 응답을 주면 오류 코드만 꺼내 LeaseRejected 로 올린다.
"""
import json
import urllib.error
import urllib.request

GET_PATH = '/api/v1/trading/supervision-lease'
POST_PATH = '/api/v1/trading/supervision-lease/renew'
TARGET = 'DYNAMIC:95'
TTL_MAX = 90
BODY_KEYS = {'target', 'holder', 'productBootId', 'pin', 'ttlSeconds'}


class LeaseRejected(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def valid_body(body):
    return (isinstance(body, dict) and set(body) == BODY_KEYS and body['target'] == TARGET
            and all(isinstance(body[k], str) and body[k] and '\n' not in body[k] for k in ('holder', 'productBootId', 'pin'))
            and type(body['ttlSeconds']) is int and 1 <= body['ttlSeconds'] <= TTL_MAX)


def allowed(method, path, body):
    if method == 'GET':
        return path == GET_PATH and body is None
    if method == 'POST':
        return path == POST_PATH and valid_body(body)
    return False


def request(method, path, token, body=None, opener=urllib.request.urlopen, parse_float=None):
    if not allowed(method, path, body):
        raise ValueError('PATH_METHOD_OR_BODY_REJECTED')
    if not token or '\n' in token or '\r' in token:
        raise ValueError('AUTH_NOT_CONFIGURED')
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request('http://127.0.0.1:8080' + path, data=data,
                                 headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}, method=method)
    try:
        with opener(req, timeout=10) as response:
            if response.status < 200 or response.status >= 300:
                raise ValueError('HTTP_NON_SUCCESS')
            doc = json.loads(response.read(), parse_float=parse_float)
    except urllib.error.HTTPError as e:
        try:
            code = json.loads(e.read()).get('error', {}).get('code')
        except Exception:
            code = None
        raise LeaseRejected(code if isinstance(code, str) and code.startswith('SUPERVISION_LEASE_') else 'HTTP_%d' % e.code)
    if not isinstance(doc, dict) or doc.get('success') is not True or not isinstance(doc.get('data'), dict):
        raise ValueError('APPLICATION_NON_SUCCESS')
    return doc['data']
