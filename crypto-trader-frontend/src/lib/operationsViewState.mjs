/** @param {{isLoading: boolean, isError: boolean}} query
 * @param {readonly unknown[]} rows
 */
export function collectionViewState(query, rows) {
    if (query.isError) return 'error';
    if (query.isLoading) return 'loading';
    return rows.length === 0 ? 'empty' : 'ready';
}

/** @param {{isError: boolean, data?: {gateEnabled: boolean} | null}} query */
export function walkForwardGateState(query) {
    if (query.isError) return 'error';
    if (typeof query.data?.gateEnabled !== 'boolean') return 'loading';
    return query.data.gateEnabled ? 'on' : 'off';
}
