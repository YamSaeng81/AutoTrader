import { isProtectedPaper } from './paperSessionProtection.mjs';

export const PROTECTED_LOG_MESSAGE = '[보호 모의 세션 로그 비공개]';

// Match mode tokens independently so DYN_PAPER cannot be mistaken for PAPER.
const SESSION_MODE = /\b(?:DYN_PAPER|DYNAMIC|LIVE|PAPER)\b|동적\s*모의투자|모의투자|모의\s+(?=매수|매도)|실전매매/gi;
const SESSION_ID = /#\s*(\d+)\b|\b(?:sessionId|sid|id)["']?\s*[:=]\s*["']?(\d+)\b/gi;

/** @param {string} message
 * @param {string} [logger]
 */
export function maskProtectedLogMessage(message, logger = '') {
    const modes = [...message.matchAll(SESSION_MODE)];
    for (const [index, mode] of modes.entries()) {
        if (!/^(PAPER|모의투자|모의\s+)$/i.test(mode[0])) continue;
        const context = message.slice(mode.index + mode[0].length, modes[index + 1]?.index);
        for (const id of context.matchAll(SESSION_ID)) {
            if (isProtectedPaper(Number(id[1] ?? id[2]))) return PROTECTED_LOG_MESSAGE;
        }
    }
    if (modes.length === 0 && /(?:^|\.)PaperTradingService$/.test(logger)) {
        for (const id of message.matchAll(SESSION_ID)) {
            if (isProtectedPaper(Number(id[1] ?? id[2]))) return PROTECTED_LOG_MESSAGE;
        }
    }
    return message;
}
