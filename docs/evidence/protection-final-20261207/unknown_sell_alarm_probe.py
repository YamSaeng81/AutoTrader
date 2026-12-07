"""Reproduce missing alarm, then validate an observability-only correction.
UNKNOWN remains blocking: CLOSED ledger status does not prove no exchange fill.
No operational changes; tests use mocked exchange and notification clients.
"""
import hashlib,json,os,pathlib,shutil,subprocess,tempfile,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent/'unknown-sell-alarm'
BASE=R.parent.parent/'claude-protection-final-20261207'
PRIOR=R.parent.parent/'protection-integration-preview-20261207'
SERVICE='web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java'
TEST='web-api/src/test/java/com/cryptoautotrader/api/service/UnknownSellProtectionAlarmTest.java'
def run(dst,label):
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on');env.pop('EVAL_LEDGER_PG_URL',None)
    with (R/(label+'.txt')).open('xb') as f:
        p=subprocess.run([str(dst/'gradlew.bat'),'--offline',':web-api:test','--tests','com.cryptoautotrader.api.service.UnknownSellProtectionAlarmTest','--no-daemon'],cwd=dst,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=300)
    raw=(dst/'web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.UnknownSellProtectionAlarmTest.xml').read_bytes()
    (R/(label+'.xml')).write_bytes(raw); x=ET.fromstring(raw)
    result=dict(rc=p.returncode,**{k:int(x.get(k,'0')) for k in ('tests','failures','errors','skipped')})
    (R/(label+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8');return result
def main():
    R.mkdir(exist_ok=True)
    with (R/'run-once').open('x') as f:f.write(str(os.getpid()))
    receipt=json.loads((PRIOR/'queue-overlay-state.json').read_bytes())
    src=pathlib.Path(receipt['scratch']);dst=pathlib.Path(tempfile.mkdtemp(prefix='unknown-sell-alarm-'))
    for name in ('web-api','core-engine','strategy-lib','exchange-adapter','gradle'):
        shutil.copytree(src/name,dst/name,ignore=shutil.ignore_patterns('build','.gradle'))
    for name in ('build.gradle','settings.gradle','gradle.properties','gradlew','gradlew.bat'):
        if (src/name).exists():shutil.copyfile(src/name,dst/name)
    test=(BASE/'ClaudeProtectionFinalTest-5ba31072.java.txt').read_text(encoding='utf-8')
    assert hashlib.sha256((BASE/'ClaudeProtectionFinalTest-5ba31072.java.txt').read_bytes()).hexdigest()=='f2ad16f142390a81e1a7d9d7d7c6a74160c305687324fac34846a44fda2f6388'
    test=test.replace('class ClaudeProtectionFinalTest extends','@org.junit.jupiter.api.extension.ExtendWith(org.springframework.boot.test.system.OutputCaptureExtension.class)\nclass UnknownSellProtectionAlarmTest extends')
    test=test.replace('@Autowired private org.springframework.context.ApplicationEventPublisher eventPublisher;', '@MockBean private TelegramNotificationService telegramProbe;\n    @Autowired private org.springframework.context.ApplicationEventPublisher eventPublisher;')
    test=test.replace('void staleUnknownSellOfClosedPositionMustNotBlockNewPositionRealtimeStop() {','void unknownSellBlocksResubmissionButRaisesOneExplicitAlarm(org.springframework.boot.test.system.CapturedOutput output) {')
    before='assertThat(status(fresh)).as("new OPEN position at 280 < stop 285 must enter CLOSING").isEqualTo("CLOSING");'
    after='''assertThat(status(fresh)).isEqualTo("OPEN");
        assertThat(sells(fresh)).isEqualTo(before);
        assertThat(output.getOut()).contains("보호 매도 보류", "ACTIVE_SELL_UNRESOLVED");
        Mockito.verify(telegramProbe, Mockito.times(1)).sendCustomNotification(Mockito.contains("보호 매도 보류"));
        elapsed(fresh, LIVE_NORMAL, 6_000);
        tick(fresh, "279");
        assertThat(status(fresh)).isEqualTo("OPEN");
        assertThat(sells(fresh)).isEqualTo(before);
        Mockito.verify(telegramProbe, Mockito.times(1)).sendCustomNotification(Mockito.contains("보호 매도 보류"));'''
    assert test.count(before)==1;test=test.replace(before,after)
    (dst/TEST).write_text(test,encoding='utf-8',newline='\n');(R/'UnknownSellProtectionAlarmTest.java.txt').write_text(test,encoding='utf-8',newline='\n')
    red=run(dst,'red');assert red==dict(rc=1,tests=3,failures=1,errors=0,skipped=0),red
    service=(dst/SERVICE).read_text(encoding='utf-8')
    anchor='    private final Map<Long, Instant> lastSlCheckAt = new ConcurrentHashMap<>();'
    helper='''
    // A checked price is not proof that a protective SELL was submitted.
    private final Map<Long, Long> protectionSellBlockedAlertAt = new ConcurrentHashMap<>();

    private void warnProtectionSellBlocked(Long sessionId, Long positionId, String coinCode) {
        runAfterCommit(() -> {
            long now = System.currentTimeMillis();
            java.util.concurrent.atomic.AtomicBoolean report = new java.util.concurrent.atomic.AtomicBoolean();
            protectionSellBlockedAlertAt.compute(positionId, (id, last) -> {
                if (last == null || now < last || now - last >= 60_000L) {
                    report.set(true);
                    return now;
                }
                return last;
            });
            if (!report.get()) return;
            log.warn("보호 매도 보류: sessionId={} posId={} coin={} reason=ACTIVE_SELL_UNRESOLVED — 손절 조건 충족, 기존 매도 대조 필요; 신규 매도 미제출",
                    sessionId, positionId, coinCode);
            try {
                telegramService.sendCustomNotification(String.format(
                        "⚠️ 보호 매도 보류: LIVE#%d %s (포지션 %d). 손절 조건은 충족됐지만 기존 미확정/진행 중 매도 때문에 추가 제출하지 않았습니다. 주문·잔고를 대조하세요.",
                        sessionId, coinCode, positionId));
            } catch (RuntimeException failure) {
                log.warn("보호 매도 보류 알림 전달 실패: sessionId={} posId={}; 주문 대조 필요", sessionId, positionId);
            }
        });
    }
'''
    assert service.count(anchor)==1;service=service.replace(anchor,anchor+'\n'+helper)
    before='''                if (sellIntentPending) {
                    // Keep sibling exposure OPEN and protected while another LIVE SELL intent is unresolved.'''
    after='''                if (sellIntentPending) {
                    warnProtectionSellBlocked(session.getId(), pos.getId(), coinCode);
                    // Keep sibling exposure OPEN and protected while another LIVE SELL intent is unresolved.'''
    assert service.count(before)==1;service=service.replace(before,after)
    (dst/SERVICE).write_text(service,encoding='utf-8',newline='\n');(R/'LiveTradingService.java.txt').write_text(service,encoding='utf-8',newline='\n')
    green=run(dst,'green');assert green==dict(rc=0,tests=3,failures=0,errors=0,skipped=0),green
    (R/'result.json').write_text(json.dumps(dict(scratch=str(dst),red=red,green=green,production_calls=0,automatic_unblock=False),indent=2),encoding='utf-8')
    print(json.dumps(green))
if __name__=='__main__':main()
