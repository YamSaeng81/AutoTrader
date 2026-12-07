"""Exact once-only edits in the root-owned candidate; never touches main/runtime."""
import pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
BASE=W/'web-api/src/main/java/com/cryptoautotrader/api/service'
def once(s,old,new):
    if s.count(old)!=1:raise RuntimeError('SOURCE_MATCH_COUNT:'+old[:80])
    return s.replace(old,new)
def helper(entity,engine,mode):
    return '''
    private EvaluationAttemptGate.Decision evaluationDecision('''+entity+''' session, String coin, Instant closed) {
        if (evaluationAttemptGate == null) return EvaluationAttemptGate.Decision.LEGACY;
        EvaluationAttemptGate.Decision decision=evaluationAttemptGate.decide(()->new EvaluationAttemptLedger.Key(
                EvaluationAttemptLedger.Engine.'''+engine+''', '''+mode+''', session.getId(), session.getStartedAt(),
                rulesetRegistry.hashFor(session),coin,session.getTimeframe(),closed));
        if (!decision.permits()) log.warn("Evaluation attempt blocked: engine='''+engine+''' sid={} coin={} decision={}",session.getId(),coin,decision);
        return decision;
    }
'''
if __name__=='__main__':
    head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=W,text=True).strip()
    if not head.startswith('a409c32d'):raise SystemExit('CANDIDATE_HEAD_CHANGED')
    if subprocess.run(['git','diff','--quiet'],cwd=W).returncode:raise SystemExit('TRACKED_SOURCE_DIRTY')
    edits={}
    field='    @org.springframework.beans.factory.annotation.Autowired\n    private EvaluationAttemptGate evaluationAttemptGate;\n\n'
    for name in ('DynamicTradingService','LiveTradingService','PaperTradingService'):
        p=BASE/(name+'.java');s=p.read_text(encoding='utf-8')
        s=once(s,'    private final RulesetRegistry rulesetRegistry;',field+'    private final RulesetRegistry rulesetRegistry;')
        if name=='DynamicTradingService':
            s=once(s,'        int staleCandle = 0;','        int staleCandle = 0;\n        int attemptBlocked = 0;')
            s=once(s,'            lastEvaluatedClosedCandle.put(candleKey, closedTime);',
                '            if (!evaluationDecision(session,coinPair,closedTime).permits()) { attemptBlocked++; continue; }\n            lastEvaluatedClosedCandle.put(candleKey, closedTime);')
            s=once(s,'\n        lastEvaluatedClosedCandle.put(candleKey, closedTime);',
                '\n        if (!evaluationDecision(session,coinPair,closedTime).permits()) return;\n        lastEvaluatedClosedCandle.put(candleKey, closedTime);')
            s=once(s,'캔들미갱신={}",','캔들미갱신={} 평가원장차단={}",')
            s=once(s,'walkForwardBlocked, insufficientCandles, staleCandle);','walkForwardBlocked, insufficientCandles, staleCandle, attemptBlocked);')
            body=helper('DynamicSessionEntity','DYNAMIC','EvaluationAttemptLedger.Mode.valueOf(session.getTradingMode())')
        else:
            s=once(s,'        } else {\n            lastEvaluatedClosedCandle.put(sessionId, closedCandleTime);',
                '        } else if (!evaluationDecision(session,coinPair,closedCandleTime).permits()) {\n            signal = StrategySignal.hold("Evaluation attempt blocked — strategy skipped; protection continues");\n        } else {\n            lastEvaluatedClosedCandle.put(sessionId, closedCandleTime);')
            body=helper('LiveTradingSessionEntity' if name=='LiveTradingService' else 'com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity',
                        'LIVE' if name=='LiveTradingService' else 'PAPER',
                        'EvaluationAttemptLedger.Mode.REAL' if name=='LiveTradingService' else 'EvaluationAttemptLedger.Mode.PAPER')
        at=s.rfind('\n}')
        if at<0:raise RuntimeError('CLASS_END_MISSING')
        s=s[:at]+body+s[at:];edits[p]=s
    p=BASE/'RulesetRegistry.java';s=p.read_text(encoding='utf-8')
    s=once(s,'    private final RulesetSnapshotRepository snapshotRepo;',field+'    private final RulesetSnapshotRepository snapshotRepo;')
    s=once(s,'        return b;','        if (evaluationAttemptGate != null && evaluationAttemptGate.fingerprintRule() != null)\n            b.put("engine.evaluationAttempt",evaluationAttemptGate.fingerprintRule());\n        return b;')
    edits[p]=s
    # All source-match checks happen before any existing file is written.
    for p,s in edits.items():p.write_text(s,encoding='utf-8',newline='\n')
    for name in ('EvaluationAttemptGate.java','EvaluationAttemptGateTest.java'):
        dest=BASE/name if name=='EvaluationAttemptGate.java' else W/'web-api/src/test/java/com/cryptoautotrader/api/service'/name
        if dest.exists():raise RuntimeError('NEW_SOURCE_ALREADY_EXISTS')
        dest.write_bytes((R/'source'/name).read_bytes())
    print('Connected three engines and fingerprint; default remains disabled')
