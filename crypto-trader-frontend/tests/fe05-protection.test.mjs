import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { AxiosError } from 'axios';
import {
  canStopPaperSession,
  isProtectedPaper,
  runningUnprotectedPaperSessions,
  stopSelectedPaperSessions,
} from '../src/lib/paperSessionProtection.mjs';
import { apiErrorMessage, requireApiSuccess } from '../src/lib/apiFeedback.ts';
import { maskProtectedTelegramLog } from '../src/lib/telegramNotificationTypes.ts';

const source = path => readFileSync(new URL(path, import.meta.url), 'utf8');

test('protects all 66 IDs and keeps both adjacent PAPER sessions actionable', () => {
  for (let id = 522; id <= 587; id++) {
    assert.equal(isProtectedPaper(id), true);
    assert.equal(canStopPaperSession(id), false);
  }
  for (const id of [521, 588]) {
    assert.equal(isProtectedPaper(id), false);
    assert.equal(canStopPaperSession(id), true);
  }
  for (const id of [null, '522', 522.5, NaN, -1]) assert.equal(canStopPaperSession(id), false);
});

test('excludes protected sessions and stopped sessions from the running view and bulk selection', () => {
  const rows = [521, 522, 550, 587, 588].map(id => ({ id, status: 'RUNNING' }));
  rows.push({ id: 589, status: 'STOPPED' });
  assert.deepEqual(runningUnprotectedPaperSessions(rows).map(row => row.id), [521, 588]);
});

test('blocks the whole batch before making requests if any ID is protected', async () => {
  const calls = [];
  const stop = async id => calls.push(id);
  for (const ids of [[521, 522], [587, 588], []]) {
    await assert.rejects(stopSelectedPaperSessions(ids, stop));
  }
  assert.deepEqual(calls, []);
});

test('bulk stop sends each allowed ID once and reports partial failure', async () => {
  const calls = [];
  const results = await stopSelectedPaperSessions([521, 588, 588], async id => {
    calls.push(id);
    if (id === 588) throw new Error('stop failed');
    return id;
  });
  assert.deepEqual(calls, [521, 588]);
  assert.deepEqual(results.map(result => result.status), ['fulfilled', 'rejected']);
});

test('all five PAPER detail queries share the protected route guard', () => {
  const detail = source('../src/app/paper-trading/[sessionId]/page.tsx');
  assert.match(detail, /const enabled = .*canStopPaperSession\(id\)/);
  assert.equal([...detail.matchAll(/useQuery\(\{\s+enabled,/g)].length, 5);
  assert.match(detail, /if \(isProtectedPaper\(id\)\)/);
});

test('masks Telegram log content when either field refers to a protected PAPER session', () => {
  for (const [sessionLabel, messageText] of [
    ['PAPER #522', '상세 내역'],
    ['일반', '체결된 **모의 세션 #587**'],
    ['모의투자 #550', '상세 내역'],
    ['[모의투자] 세션#522', '상세 내역'],
    ['', '[모의투자] 세션 시작\n\n• 세션 ID: 587'],
    ['PAPER SESSION ＃５５０', '상세 내역'],
    ['LIVE #550', '관련 PAPER #587'],
  ]) {
    const masked = maskProtectedTelegramLog({ sessionLabel, messageText, id: 1 });
    assert.equal(masked.sessionLabel, '보호 세션');
    assert.equal(masked.messageText, '비열람 정책에 따라 내용을 숨겼습니다.');
    assert.equal(masked.id, 1);
  }
});

test('keeps other session kinds, adjacent IDs and unrelated numbers visible', () => {
  for (const label of ['LIVE #550', 'DYNAMIC #550', 'DYN_PAPER #550', 'DYN-PAPER #550',
    '[동적 모의투자] 세션#550', 'PAPER #521', 'PAPER #588', 'PAPER #5500', '가격 #550']) {
    const log = { sessionLabel: label, messageText: label };
    assert.strictEqual(maskProtectedTelegramLog(log), log);
  }
});

test('distinguishes a successful empty result from an API rejection', () => {
  const empty = { success: true, data: [], error: null };
  assert.strictEqual(requireApiSuccess(empty, '조회 실패'), empty);
  assert.throws(
    () => requireApiSuccess({ success: false, data: [], error: { message: '접근 거절' } }, '조회 실패'),
    /접근 거절/,
  );
  assert.throws(() => requireApiSuccess({ success: false, error: null }, '조회 실패'), /조회 실패/);
});

test('uses the server reason for both reset conflict and forbidden responses', () => {
  for (const status of [403, 409]) {
    const error = new AxiosError('request error');
    error.response = { status, data: { error: { message: '서버 거절 사유' } } };
    assert.equal(apiErrorMessage(error, '초기화 실패'), '서버 거절 사유');
  }
  assert.equal(apiErrorMessage(new AxiosError('Network Error'), '초기화 실패'), '초기화 실패');
});

test('list and settings errors render before empty results and provide retries', () => {
  const paper = source('../src/app/paper-trading/page.tsx');
  const telegram = source('../src/app/settings/telegram/page.tsx');
  const reset = source('../src/app/settings/db-reset/page.tsx');
  assert.match(paper, /sessionsError \? \([\s\S]+?재시도[\s\S]+?실행 중인 세션이 없습니다/);
  assert.match(telegram, /logsError \? \([\s\S]+?재시도[\s\S]+?전송 이력이 없습니다/);
  assert.match(reset, /\{error && \([\s\S]+?재시도/);
  assert.match(reset, /!loading && catStats && <>총/);
});
