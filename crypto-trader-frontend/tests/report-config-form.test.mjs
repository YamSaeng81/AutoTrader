import test from 'node:test';
import assert from 'node:assert/strict';
import { isSensitiveConfigKey, readReportConfig, reportConfigUpdates } from '../src/lib/reportConfigForm.mjs';

test('short masked tokens remain configured without entering form values', () => {
    const config = readReportConfig([{ configKey: 'notion_token', configValue: '****' }]);
    assert.equal(config.tokenConfigured, true);
    assert.equal(config.values.notion_token, undefined);
    assert.deepEqual(reportConfigUpdates(config, false, { notion_token: '****' }), {});
});

for (const key of ['webhook_secret', 'api_key', 'smtp_password', 'ACCESS_TOKEN', 'Api_Key']) {
    test(`${key} never round trips masked values but accepts a replacement`, () => {
        assert.equal(isSensitiveConfigKey(key), true);
        for (const mask of ['***abcd', '****', '  ****  ']) {
            const config = readReportConfig([{ configKey: key, configValue: mask }]);
            assert.equal(config.values[key], undefined);
            assert.deepEqual(reportConfigUpdates(config, false, { [key]: mask }), {});
            assert.deepEqual(reportConfigUpdates(config, false, { [key]: 'replacement' }), { [key]: 'replacement' });
        }
    });
}

const rows = [
    { configKey: 'notion_token', configValue: '***abcd', configured: true },
    { configKey: 'database_id', configValue: 'current-database' },
    { configKey: 'report_enabled', configValue: 'false' },
    { configKey: 'report_title_prefix', configValue: null },
];

test('reads the Notion config rows without copying the masked token into the form values', () => {
    assert.deepEqual(readReportConfig(rows), {
        tokenConfigured: true,
        values: { database_id: 'current-database', report_enabled: 'false', report_title_prefix: '' },
    });
});

test('rejects missing and malformed config responses; a loaded empty row list is valid', () => {
    for (const payload of [null, {}, [{ configValue: 'missing key' }], [{ configKey: 'database_id', configValue: 123 }]]) {
        assert.throws(() => readReportConfig(payload));
    }
    assert.deepEqual(readReportConfig([]), { tokenConfigured: false, values: {} });
});

test('a pending load or a failed refresh blocks saves even when edits or cached config exist', () => {
    const edits = { database_id: 'new-database', notion_token: 'replacement-token' };
    assert.deepEqual(reportConfigUpdates(undefined, false, edits), {});
    assert.deepEqual(reportConfigUpdates(readReportConfig(rows), true, edits), {});
});

test('sends changed values only and leaves a configured token intact when the token field is blank', () => {
    assert.deepEqual(reportConfigUpdates(readReportConfig(rows), false, {
        database_id: 'current-database',
        report_enabled: 'true',
        notion_token: '  ',
    }), { report_enabled: 'true' });
});

test('includes an explicitly entered replacement token and an intentionally cleared non-token setting', () => {
    assert.deepEqual(reportConfigUpdates(readReportConfig(rows), false, {
        database_id: '',
        notion_token: 'replacement-token',
    }), { database_id: '', notion_token: 'replacement-token' });
});
test('report page exposes health navigation and masking protection guidance without damaged text', async () => {
    const { readFile } = await import('node:fs/promises');
    const source = await readFile(new URL('../src/app/admin/reports/page.tsx', import.meta.url), 'utf8');
    assert.equal(source.split('href="/admin/health-check"').length - 1, 1);
    assert.ok(source.includes('운영 건전성·데이터 품질'));
    assert.ok(source.includes('민감 설정은 마스킹(***) 보호되며, 비워 두거나 마스킹 값이 전송되어도 기존 값이 유지됩니다.'));
    assert.ok(!source.includes('sessionApi'));
    assert.ok(!source.includes('\uFFFD'));
    assert.ok(!source.includes('\u003f\u003f\u003f'));
    assert.ok(!/[가-힣]\?\?/.test(source));
});
