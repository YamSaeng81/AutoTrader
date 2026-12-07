import pathlib
R=pathlib.Path(__file__).resolve().parent
E=R.parent;W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
S=R/'source';S.mkdir(exist_ok=True)
for name in ('EvaluationAttemptLedger.java','EvaluationAttemptLedgerTest.java'):
    (S/name).write_bytes((E/'evaluation-owner-r6-20261207/source'/name).read_bytes())
p=W/'web-api/src/test/java/com/cryptoautotrader/api/service/EvaluationAttemptRestartRegressionTest.java'
s=p.read_text(encoding='utf-8')
old='.filter(l -> COIN.equals(l.getCoinPair()) && "BUY".equals(l.getSignal())).toList();'
new='.filter(l -> "DYNAMIC".equals(l.getSessionType()) && id.equals(l.getSessionId())\n                        && COIN.equals(l.getCoinPair()) && "BUY".equals(l.getSignal())).toList();'
assert s.count(old)==1
s=s.replace(old,new)
# Cleanup must obey the same ownership boundary; never delete another fixture's logs.
old='strategyLogRepository.findAll().stream().filter(l -> COIN.equals(l.getCoinPair())).forEach(strategyLogRepository::delete);'
new='strategyLogRepository.findAll().stream().filter(l -> "DYNAMIC".equals(l.getSessionType())\n                    && id.equals(l.getSessionId()) && COIN.equals(l.getCoinPair())).forEach(strategyLogRepository::delete);'
assert s.count(old)==1
(S/p.name).write_text(s.replace(old,new),encoding='utf-8',newline='\n')
p=W/'web-api/src/main/resources/db/migration/V97__evaluation_attempt.sql'
s=p.read_text(encoding='utf-8');assert s.count('TIMESTAMP(6) WITH TIME ZONE')==5
(S/p.name).write_text(s.replace('TIMESTAMP(6) WITH TIME ZONE','TIMESTAMP WITH TIME ZONE'),encoding='utf-8',newline='\n')
print('Prepared exact LIVE owner fix, scoped fixture, equivalent timezone-aware DDL')
