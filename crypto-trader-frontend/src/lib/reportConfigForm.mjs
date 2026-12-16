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
            tokenConfigured = row.configured === true;
        } else {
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
    return Object.fromEntries(Object.entries(edits).filter(([key, value]) =>
        key === 'notion_token' ? value.trim() !== '' : config.values[key] !== value,
    ));
}
