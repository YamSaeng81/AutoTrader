import pathlib,json
out=pathlib.Path('docs/evidence/weekend-auto-core-20261204/c2');root=pathlib.Path(json.loads((out/'H2_SCRATCH.json').read_text(encoding='utf-8'))['root']);p=root/'web-api/src/test/java/com/cryptoautotrader/api/service/WeekendProtectionRecoveryProbeTest.java';s=p.read_text(encoding='utf-8');s=s.replace('    private final List<Long> liveSessions', '    @Autowired private org.springframework.transaction.PlatformTransactionManager probeTxManager;\n\n    private final List<Long> liveSessions',1)
start=s.index('        Mockito.when(upbitOrderClient.createOrder',s.index('void recoveredFailedSellMustRetainRecrossProtection'))
end=s.index('        field(f,"rtCheckLastMs")',start)
setup=s[start:end]
extra='''
    @Test
    void rolledBackRecoveryMustNotResetThrottle() {
'''+setup+'''        Long marker=System.currentTimeMillis()-1000;
        field(f,"rtCheckLastMs").put(f.coin(),marker);
        new org.springframework.transaction.support.TransactionTemplate(probeTxManager).execute(status -> {
            dynamicTradingService.reconcileDynamicClosingPositions();
            status.setRollbackOnly();
            return null;
        });
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("CLOSING");
        assertThat(field(f,"rtCheckLastMs").get(f.coin())).isEqualTo(marker);
    }

    @Test
    void unknownSubmissionMustNotBecomeRetryableOpenPosition() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new RuntimeException("synthetic timeout, outcome unknown"));
        Fx f=holding("DYNAMIC", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("UNKNOWN");
        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("CLOSING");
        tick(f,"300");tick(f,"280");
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId())).hasSize(1);
    }
'''
i=s.rfind('}');s=s[:i]+extra+s[i:];p.write_text(s,encoding='utf-8');(out/p.name).write_text(s,encoding='utf-8')
