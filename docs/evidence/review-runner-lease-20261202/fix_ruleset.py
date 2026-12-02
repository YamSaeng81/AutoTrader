"""Preserve v4 baselines and explicitly accept only seven GRID composition deltas."""
import json,pathlib
work=pathlib.Path('D:/tmp/supervised-ruleset5-20261202')
p=work/'core-engine/src/test/java/com/cryptoautotrader/core/StrategyBehaviourFingerprintTest.java'
s=p.read_text(encoding='utf-8')
assert 'private static final Map<String, String> EXPECTED = new TreeMap<>(Map.ofEntries(' in s
s=s.replace('private static final Map<String, String> EXPECTED = new TreeMap<>(Map.ofEntries(',
            'private static final Map<String, String> EXPECTED_V4 = new TreeMap<>(Map.ofEntries(')
a=json.loads((pathlib.Path(__file__).parent/'full-regression/behaviour-values.json').read_text())
keys=['COMPOSITE_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU','COMPOSITE_MOMENTUM_ICHIMOKU_V2',
      'COMPOSITE_MTF_CONFIRMED','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MTF_MOMENTUM_CLOSED','COMPOSITE_REGIME_ROUTER']
rows=',\n'.join('            Map.entry("'+k+'", "'+a[k]+'")' for k in keys)
insert='''    // Accepted 2026-12-02: stateless composite GRID votes. Preserve every v4 baseline above.
    private static final Map<String, String> GRID_V5 = Map.ofEntries(
'''+rows+'''
    );
    private static final Map<String, String> EXPECTED = expectedV5();

    private static Map<String, String> expectedV5() {
        Map<String, String> expected = new TreeMap<>(EXPECTED_V4);
        expected.putAll(GRID_V5);
        return expected;
    }

    @Test
    void rulesetFiveChangesOnlyTheSevenCompositeGridStrategies() {
        assertThat(ExitRuleFormula.BACKTEST_RULESET_VERSION).isEqualTo(5);
        Map<String, String> actual = computeFingerprints();
        Map<String, String> changed = new TreeMap<>();
        actual.forEach((name, hash) -> {
            if (!hash.equals(EXPECTED_V4.get(name))) changed.put(name, hash);
        });
        assertThat(changed).containsExactlyInAnyOrderEntriesOf(GRID_V5);
        assertThat(actual.get("DAILY_SMA20")).isEqualTo(EXPECTED_V4.get("DAILY_SMA20"));
        assertThat(actual.get("GRID")).isEqualTo(EXPECTED_V4.get("GRID"));
    }

'''
at=s.rfind('    @Test',0,s.index('    void behaviourFingerprintsAreStable'))
assert at>0
s=s[:at]+insert+s[at:]
line=s.index('    @DisplayName',s.index('void rulesetFiveChangesOnly'))
end=s.index('\n',line)
s=s[:line]+s[line:end].replace('v4','v5')+s[end:]
p.write_text(s,encoding='utf-8',newline='\n')
print('Seven v5 deltas pinned; old v4 values retained')
