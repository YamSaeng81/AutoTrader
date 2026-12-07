"""Check the planned parent->owner patch without touching the running test tree."""
import ast,difflib,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent
def blob(path):return subprocess.check_output(['git','show','53a2f6f8:'+path],stderr=subprocess.DEVNULL)
if __name__=='__main__':
    old=blob('web-api/src/main/java/com/cryptoautotrader/api/service/EvaluationAttemptLedger.java')
    new=(R/'source/EvaluationAttemptLedger.java').read_bytes()
    expected=b"SELECT 'REAL' AS trading_mode, started_at, status FROM live_trading_session"
    replacement=b'SELECT session_type AS trading_mode, started_at, status FROM live_trading_session'
    assert old.count(expected)==1 and old.replace(expected,replacement)==new
    before=blob('web-api/src/test/java/com/cryptoautotrader/api/service/EvaluationAttemptLedgerTest.java').decode()
    after=(R/'source/EvaluationAttemptLedgerTest.java').read_text()
    assert after.startswith(before[:before.rfind('\n}')])
    for p in R.glob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    print('Exact single SQL change; existing parent tests preserved; runner syntax checked')
