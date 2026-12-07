"""Preserve original counterexample; create an explicitly adapted fixed-candidate suite."""
import pathlib
R=pathlib.Path(__file__).resolve().parent
original=R.parent/'claude-monday-20261207/a1/RestartBuyIntentReevalTest.java'
def once(s,a,b):
    if s.count(a)!=1:raise RuntimeError('SOURCE_MATCH_COUNT:'+a[:90])
    return s.replace(a,b)
if __name__=='__main__':
    s=original.read_text(encoding='utf-8')
    s=s.replace('RestartBuyIntentReevalTest','EvaluationAttemptRestartRegressionTest')
    s=once(s,'class EvaluationAttemptRestartRegressionTest extends IntegrationTestBase {',
        'class EvaluationAttemptRestartRegressionTest extends IntegrationTestBase {\n'
        '    @org.springframework.test.context.DynamicPropertySource\n'
        '    static void ledgerProperties(org.springframework.test.context.DynamicPropertyRegistry r) {\n'
        '        r.add("trading.evaluation-attempt.enabled",()->"true");\n'
        '        r.add("trading.evaluation-attempt.activate-after",()->"2000-01-01T00:00:00Z");\n'
        '    }\n')
    s=once(s,'    void setUp() {','    void setUp() {\n'
        '        try(var in=getClass().getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {\n'
        '            String ddl=new String(in.readAllBytes(),java.nio.charset.StandardCharsets.UTF_8);\n'
        '            jdbc.execute(ddl.replace("CREATE TABLE ","CREATE TABLE IF NOT EXISTS "));\n'
        '        } catch(java.io.IOException ex) {throw new java.io.UncheckedIOException(ex);}\n')
    s=once(s,'Instant.now().minus(61, ChronoUnit.MINUTES).truncatedTo(ChronoUnit.SECONDS)',
        'Instant.now().truncatedTo(ChronoUnit.HOURS).minus(1,ChronoUnit.HOURS)')
    # Only the previously faulty second-attempt outcomes are changed. First-attempt assertions remain.
    s=once(s,'        assertThat(c.signals()).isEqualTo(2);\n        assertThat(c.closed().get(0)).isNotNull().isEqualTo(c.closed().get(1));\n        assertThat(c.intents()).isEqualTo(1);\n        assertThat(c.submits()).isEqualTo(1);',
        '        assertThat(c.signals()).isEqualTo(1);\n        assertThat(c.closed()).hasSize(1);\n        assertThat(c.intents()).isEqualTo(0);\n        assertThat(c.submits()).isEqualTo(0);')
    s=once(s,'        assertThat(c.signals()).isEqualTo(2);\n        assertThat(c.closed().get(0)).isNotNull().isEqualTo(c.closed().get(1));\n        assertThat(c.intents()).isEqualTo(2);\n        assertThat(c.submits()).isEqualTo(2);',
        '        assertThat(c.signals()).isEqualTo(1);\n        assertThat(c.closed()).hasSize(1);\n        assertThat(c.intents()).isEqualTo(1);\n        assertThat(c.submits()).isEqualTo(1);')
    s=once(s,'        assertThat(c.signals()).isEqualTo(2);\n        assertThat(c.intents()).isEqualTo(1);\n        assertThat(c.submits()).isEqualTo(1);\n        assertThat(c.blocked()).anySatisfy(b -> assertThat(b).contains("손실 청산 쿨다운"));',
        '        assertThat(c.signals()).isEqualTo(1);\n        assertThat(c.intents()).isEqualTo(1);\n        assertThat(c.submits()).isEqualTo(1);')
    # Comments in the preserved original are historical; adaptations are documented in the root README.
    p=R/'source/EvaluationAttemptRestartRegressionTest.java'
    p.write_text(s,encoding='utf-8',newline='\n')
    print(str(p))
