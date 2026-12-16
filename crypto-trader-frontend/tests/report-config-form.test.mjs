import test from 'node:test';
import assert from 'node:assert/strict';
import { readReportConfig, reportConfigUpdates } from '../src/lib/reportConfigForm.mjs';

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
