/** @param {unknown} payload */
export function readReportConfig(payload) {
    if (!Array.isArray(payload)) throw new Error('Notion 설정 응답을 확인할 수 없습니다.');
    const values = /** @type {Record<string, string>} */ ({});
    let tokenConfigured = false;
    for (const row of payload) {
        if (typeof row?.configKey !== 'string' || (row.configValue != null && typeof row.configValue !== 'string')) {
            throw new Error('Notion 설정 항목을 확인할 수 없습니다.');
        }
        if (row.configKey === 'notion_token') {
            tokenConfigured = row.configured === true || isMasked(row.configValue);
        } else if (!isSensitiveConfigKey(row.configKey) || !isMasked(row.configValue)) {
            values[row.configKey] = row.configValue ?? '';
        }
    }
    return { values, tokenConfigured };
}

/** @param {ReturnType<typeof readReportConfig> | undefined} config
 * @param {boolean} loadFailed
 * @param {Record<string, string>} edits
 */
export function reportConfigUpdates(config, loadFailed, edits) {
    if (!config || loadFailed) return {};
    return Object.fromEntries(Object.entries(edits).filter(([key, value]) => {
        if (isSensitiveConfigKey(key) && (isMasked(value) || value.trim() === '')) return false;
        return key === 'notion_token' || config.values[key] !== value;
    }));
}
/** 민감 설정 키를 백엔드와 같은 대소문자 무시 규칙으로 식별한다.
 * @param {string} key
 */
export function isSensitiveConfigKey(key) {
    return /token|secret|key|password/i.test(key);
}

/** @param {string | null | undefined} value */
function isMasked(value) {
    return typeof value === 'string' && value.trim().startsWith('***');
}

