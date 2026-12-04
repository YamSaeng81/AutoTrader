import io,json,pathlib,subprocess,tarfile,tempfile
out=pathlib.Path('docs/evidence/weekend-auto-core-20261204/c2')
root=pathlib.Path(tempfile.mkdtemp(prefix='catwk-core-c2-'))
paths=['build.gradle','settings.gradle','gradlew','gradlew.bat','gradle','core-engine','exchange-adapter','strategy-lib','web-api']
raw=subprocess.check_output(['git','archive','bf2514f5a',*paths])
with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
 for member in tar.getmembers():
  target=(root/member.name).resolve()
  if not target.is_relative_to(root.resolve()):raise RuntimeError('ARCHIVE_PATH_ESCAPE')
 tar.extractall(root,filter='data')
rel='web-api/src/test/java/com/cryptoautotrader/api/service/RealtimeThrottleCrossingTest.java'
src=(root/rel).read_text(encoding='utf-8').replace('class RealtimeThrottleCrossingTest','class WeekendProtectionRecoveryProbeTest')
test='''
    @Test
    void recoveredFailedSellMustRetainRecrossProtection() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new com.cryptoautotrader.exchange.upbit.UpbitApiException("synthetic reject",400,
                "{\\"error\\":{\\"name\\":\\"insufficient_funds_ask\\"}}"));
        Mockito.when(upbitOrderClient.getOrderByIdentifier(Mockito.anyString())).thenReturn(null);
        Fx f=holding("DYNAMIC", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("FAILED");
        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("OPEN");
        assertThat(dynamicRepo.findById(f.sessionId()).orElseThrow().getCurrentCoinPair()).isEqualTo(f.coin());
        field(f,"rtCheckLastMs").put(f.coin(),System.currentTimeMillis()-1000);
        assertThat(tick(f,"300")).as("recovery price inside interval").isFalse();
        assertThat(tick(f,"280")).as("new protection crossing after failed submission recovery").isTrue();
    }
'''
pos=src.rfind('}');src=src[:pos]+test+src[pos:]
(root/rel).with_name('WeekendProtectionRecoveryProbeTest.java').write_text(src,encoding='utf-8')
(out/'H2_NEW_TEST.java.fragment').write_text(test,encoding='utf-8')
(out/'H2_SCRATCH.json').write_text(json.dumps({'root':str(root),'source':'bf2514f5a','test':'WeekendProtectionRecoveryProbeTest.recoveredFailedSellMustRetainRecrossProtection','mode':'H2/test; offline; existing network isolation extension unchanged'},indent=2),encoding='utf-8')
print(str(root))
