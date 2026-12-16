import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  filterTelegramNotificationLogs,
  getTelegramNotificationTypeInfo,
  TELEGRAM_NOTIFICATION_FILTERS,
} from '../src/lib/telegramNotificationTypes.ts';

test('registers the live emergency filter and keeps emergency badges distinct', () => {
  assert.deepEqual(TELEGRAM_NOTIFICATION_FILTERS, [
    'ALL', 'TRADE_SUMMARY', 'SESSION_START', 'SESSION_STOP', 'STOP_LOSS',
    'EXCHANGE_DOWN', 'RISK_LIMIT', 'DYN_EMERGENCY', 'LIVE_EMERGENCY',
    'TEST', 'CANDLE_REFRESH_REPORT',
  ]);
  assert.deepEqual(getTelegramNotificationTypeInfo('LIVE_EMERGENCY'), {
    label: '실거래 비상',
    color: 'bg-rose-100 text-rose-900 dark:bg-rose-950 dark:text-rose-200',
  });
  assert.deepEqual(getTelegramNotificationTypeInfo('DYN_EMERGENCY'), {
    label: '동적 비상',
    color: 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200',
  });
  assert.deepEqual(getTelegramNotificationTypeInfo('STOP_LOSS'), {
    label: '손절',
    color: 'bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200',
  });
});

test('falls back to the original value for unregistered notification types', () => {
  for (const type of ['NEW_BACKEND_TYPE', 'constructor', 'ALL']) {
    assert.deepEqual(getTelegramNotificationTypeInfo(type), {
      label: type,
      color: 'bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-200',
    });
  }
});

test('keeps all rows in order or filters by an exact type on the current page', () => {
  const live = { id: 1, type: 'LIVE_EMERGENCY' };
  const dynamic = { id: 2, type: 'DYN_EMERGENCY' };
  const unknown = { id: 3, type: 'live_emergency' };
  const otherLive = { id: 4, type: 'LIVE_EMERGENCY' };
  const logs = [live, dynamic, unknown, otherLive];

  assert.strictEqual(filterTelegramNotificationLogs(logs, 'ALL'), logs);
  assert.deepEqual(filterTelegramNotificationLogs(logs, 'LIVE_EMERGENCY'), [live, otherLive]);
  assert.deepEqual(filterTelegramNotificationLogs(logs, 'DYN_EMERGENCY'), [dynamic]);
  assert.deepEqual(filterTelegramNotificationLogs(logs, 'STOP_LOSS'), []);
  assert.deepEqual(filterTelegramNotificationLogs([], 'ALL'), []);
  assert.deepEqual(filterTelegramNotificationLogs([], 'LIVE_EMERGENCY'), []);
});
