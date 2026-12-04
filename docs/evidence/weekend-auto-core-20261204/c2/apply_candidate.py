import pathlib,json,shutil,difflib,subprocess
out=pathlib.Path('docs/evidence/weekend-auto-core-20261204/c2');root=pathlib.Path(json.loads((out/'H2_SCRATCH.json').read_text(encoding='utf-8'))['root'])
results=root/'web-api/build/test-results/test'
shutil.copyfile(results/'TEST-com.cryptoautotrader.api.service.WeekendProtectionRecoveryProbeTest.xml',out/'h2-before.xml')
shutil.copyfile(results/'NET-GUARD-summary.txt',out/'h2-before-net-guard.txt')
rel='web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java'
src=(root/rel).read_text(encoding='utf-8');patched=src.replace('''        if (pos.getCoinPair().equals(session.getCurrentCoinPair())) {
            return; //''','''        if (pos.getCoinPair().equals(session.getCurrentCoinPair())) {
            runAfterCommit(() -> rtCheckLastMs.remove(pos.getCoinPair()));
            return; //''',1)
needle='''            refreshWsSubscription();
            log.warn("[Dynamic]'''
start=patched.index('    private void reattachRolledBackPosition(')
a,b=patched[:start],patched[start:]
assert b.count(needle)==1
b=b.replace(needle,'''            runAfterCommit(() -> rtCheckLastMs.remove(pos.getCoinPair()));
'''+needle,1);patched=a+b
assert patched.count('runAfterCommit(() -> rtCheckLastMs.remove(pos.getCoinPair()))')==2
(root/rel).write_text(patched,encoding='utf-8')
(out/'rollback-protection.patch').write_text(''.join(difflib.unified_diff(src.splitlines(True),patched.splitlines(True),fromfile='a/'+rel,tofile='b/'+rel)),encoding='utf-8')
testpath=root/'web-api/src/test/java/com/cryptoautotrader/api/service/WeekendProtectionRecoveryProbeTest.java'
test=testpath.read_text(encoding='utf-8').replace('''        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId())''','''        field(f,"rtCheckLastMs").put(f.coin(),System.currentTimeMillis()-1000);
        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId())''',1).replace('''        field(f,"rtCheckLastMs").put(f.coin(),System.currentTimeMillis()-1000);
        assertThat(tick(f,"300")).as("recovery price inside interval").isFalse();''','''        assertThat(tick(f,"300")).as("first fresh price after committed recovery must recheck").isTrue();''')
testpath.write_text(test,encoding='utf-8')
(out/'WeekendProtectionRecoveryProbeTest.java').write_text(test,encoding='utf-8')
