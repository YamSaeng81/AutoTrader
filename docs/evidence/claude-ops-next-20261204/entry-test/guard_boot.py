"""진입점 시험용 부트스트랩 — 외부 명령·네트워크를 막은 채 실제 파일을 __main__ 으로 실행한다.

python -I -B guard_boot.py [--broken-stdout] <기록 JSON> <대상 .py> [인자...]

- -I 이므로 sys.path 에 대상 폴더·이 폴더가 들어가지 않는다(python -I 대상.py 와 같은 조건, 3.11+ safe_path).
- 감사 훅으로 subprocess.Popen·os.system·os.exec*·os.spawn*·os.posix_spawn·socket.connect/getaddrinfo 를 막고 기록한다.
  훅은 모듈이 함수를 먼저 붙잡아 둔 경우에도 걸린다. 막힌 호출은 BlockedExternal 로 끝난다.
- 결과(종료 코드·예외·막힌 호출·control 모듈 경로)를 기록 JSON 에 쓴다. 대상 파일은 바꾸지 않는다.
"""
import json
import runpy
import sys

BROKEN_STDOUT = sys.argv[1:2] == ['--broken-stdout']   # 출력 실패 대역: 터미널 종료(EIO)처럼 stdout 쓰기가 실패한다
if BROKEN_STDOUT:
    del sys.argv[1]
RECORD, TARGET, ARGS = sys.argv[1], sys.argv[2], sys.argv[3:]


class _BrokenOut:
    def write(self, *a):
        raise OSError(5, 'Input/output error (test double)')

    def flush(self):
        raise OSError(5, 'Input/output error (test double)')
BLOCK = ('subprocess.Popen', 'os.system', 'os.exec', 'os.spawn', 'os.posix_spawn', 'os.startfile',
         'socket.connect', 'socket.getaddrinfo', 'socket.bind', 'webbrowser.open')
blocked = []


class BlockedExternal(BaseException):
    """except Exception 으로 삼켜지지 않도록 BaseException."""


def hook(event, args):
    if event.startswith(BLOCK):
        try:
            cmd = args[1] if event == 'subprocess.Popen' else args
            shown = [str(cmd)[:4000]] if isinstance(cmd, (str, bytes)) else [str(a)[:4000] for a in cmd][:20]   # Windows 는 한 줄 명령 문자열
        except Exception:   # noqa: BLE001 — 기록 실패도 차단은 한다
            shown = ['?']
        blocked.append({'event': event, 'args': shown})
        raise BlockedExternal(event)


def write(out):
    ctl = sys.modules.get('control')
    out['blocked'] = blocked
    out['control_file'] = getattr(ctl, '__file__', None)
    out['control_root'] = str(getattr(ctl, 'ROOT', '')) or None
    with open(RECORD, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)


sys.addaudithook(hook)
if BROKEN_STDOUT:
    sys.stdout = _BrokenOut()
sys.argv = [TARGET] + ARGS
try:
    runpy.run_path(TARGET, run_name='__main__')
    write({'outcome': 'RETURNED', 'exit': 0})
except SystemExit as e:
    write({'outcome': 'SYSTEM_EXIT', 'exit': e.code if isinstance(e.code, int) or e.code is None else str(e.code)})
except BlockedExternal as e:
    write({'outcome': 'BLOCKED', 'exc': str(e)})
except Exception as e:   # noqa: BLE001
    write({'outcome': 'EXCEPTION', 'exc_type': type(e).__name__, 'exc': str(e)})
