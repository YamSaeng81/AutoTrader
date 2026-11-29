'use client';

/**
 * 세션 상세 전용 **읽기** adapter — 기존 `@/lib/api` 함수(같은 /api/proxy 경로)를 감싸 응답을 엄격하게 판정한다.
 *
 * 🔴 구분하는 상태: 불러오는 중 / 조회 실패 / 정상 응답 / (정상 응답 뒤) 갱신 실패로 오래된 자료.
 *   - HTTP 200 이어도 `success !== true` 이거나 필수 `data` 가 없거나 모양이 다르면 **실패**다. 빈 배열로 바꾸지 않는다.
 *   - 브라우저에는 오류 원문(message — SQL·내부 경로가 섞일 수 있다)을 넘기지 않는다. 대문자 코드와 HTTP 상태만 쓴다.
 *   - 이 파일은 GET 만 한다. 시작/정지 같은 쓰기는 기존 hook(useTrading/useDynamicTrading)을 그대로 쓴다.
 */
import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';

export type FailureKind = 'http' | 'envelope' | 'shape' | 'network' | 'scope';

export class ApiFailure extends Error {
  constructor(public readonly kind: FailureKind, public readonly code: string, public readonly httpStatus?: number) {
    super(code);
    this.name = 'ApiFailure';
  }
}

const SAFE_CODE = /^[A-Z][A-Z0-9_]{0,39}$/;
const safeCode = (c: unknown) => (typeof c === 'string' && SAFE_CODE.test(c) ? c : 'ERROR');

/** 사람이 읽을 실패 한 줄 — 원문 메시지는 포함하지 않는다. */
export function describeFailure(f: ApiFailure): string {
  switch (f.kind) {
    case 'network': return '서버에 닿지 못함';
    case 'http': return `HTTP ${f.httpStatus ?? '?'}${f.code !== 'ERROR' ? ` · ${f.code}` : ''}`;
    case 'envelope': return `응답 실패 · ${f.code}`;
    case 'shape': return '응답 형식 불일치 또는 필수 값 누락';
    case 'scope': return `응답 범위가 선택한 세션·요청과 맞지 않음 · ${f.code}`;
  }
}

function toFailure(e: unknown): ApiFailure {
  if (e instanceof ApiFailure) return e;
  const res = (e as { response?: { status?: number; data?: { error?: { code?: unknown } } } } | null)?.response;
  if (res && typeof res.status === 'number') return new ApiFailure('http', safeCode(res.data?.error?.code), res.status);
  return new ApiFailure('network', 'NETWORK');
}

type Envelope = { success?: unknown; data?: unknown; error?: { code?: unknown } | null };

/** 기존 api 함수의 Promise<ApiResponse> 를 받아 data 만 돌려주거나 ApiFailure 를 던진다. */
export async function strict<T>(p: Promise<unknown>, check: (d: unknown) => boolean): Promise<T> {
  let res: Envelope;
  try {
    res = (await p) as Envelope;
  } catch (e) {
    throw toFailure(e);
  }
  if (!res || typeof res !== 'object' || !('success' in res)) throw new ApiFailure('shape', 'SHAPE');
  if (res.success !== true) throw new ApiFailure('envelope', safeCode(res.error?.code));
  if (res.data === null || res.data === undefined || !check(res.data)) throw new ApiFailure('shape', 'SHAPE');
  return res.data as T;
}

export const isObj = (d: unknown): d is Record<string, unknown> => !!d && typeof d === 'object' && !Array.isArray(d);
export const isArr = (d: unknown): d is unknown[] => Array.isArray(d);
export const hasIdStatus = (d: unknown) => isObj(d) && typeof d.id === 'number' && typeof d.status === 'string';
export const isPage = (d: unknown) => isObj(d) && Array.isArray(d.content);

export type Detail<T> =
  | { state: 'loading' }
  | { state: 'idle' }                                       // 탭이 닫혀 아직 읽지 않음
  | { state: 'error'; failure: ApiFailure }
  | { state: 'ok'; data: T; updatedAt: number; stale: StaleInfo | null };

export type StaleInfo = { reason: 'refetch-failed'; failure: ApiFailure } | { reason: 'aged'; ageMs: number };

/** 화면 시계 — 오래된 자료 판정·경과 표기용. 렌더 중 Date.now() 를 부르지 않는다. */
export function useNow(tickMs = 5000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), tickMs);
    return () => clearInterval(t);
  }, [tickMs]);
  return now;
}

/**
 * 엄격 판정 조회. `enabled=false` 면 요청하지 않고 'idle'.
 * 갱신 주기의 3배(최소 30초)를 넘겨 성공이 없으면 'aged' 로 오래된 자료 표시.
 */
export function useDetailQuery<T>(opts: {
  key: readonly unknown[];
  fetch: () => Promise<T>;
  intervalMs: number;
  enabled?: boolean;
  now: number;
}): Detail<T> {
  const enabled = opts.enabled ?? true;
  const q = useQuery<T, ApiFailure>({
    queryKey: opts.key,
    queryFn: opts.fetch,
    enabled,
    refetchInterval: opts.intervalMs,
    retry: 1,
  });
  if (q.data !== undefined) {
    let stale: StaleInfo | null = null;
    if (q.isError && q.error) stale = { reason: 'refetch-failed', failure: toFailure(q.error) };
    else {
      const age = opts.now - q.dataUpdatedAt;
      if (age > Math.max(30_000, opts.intervalMs * 3)) stale = { reason: 'aged', ageMs: age };
    }
    return { state: 'ok', data: q.data, updatedAt: q.dataUpdatedAt, stale };
  }
  if (!enabled) return { state: 'idle' };
  if (q.isError && q.error) return { state: 'error', failure: toFailure(q.error) };
  return { state: 'loading' };
}

/**
 * 신선한 정상 자료인가 — 성공 자료가 있고 갱신 실패·지연 표시가 없을 때만 true.
 * 🔴 오래된 자료(마지막 성공 뒤 갱신 실패)는 '마지막 확인 시' 값이지 현재 값이 아니다. 현재 0건·정상을 확정할 때는 이 판정을 쓴다.
 */
export const isFresh = <T,>(d: Detail<T>): boolean => d.state === 'ok' && d.stale === null;

/** 성공 자료만 꺼낸다(오래된 자료 포함). 없으면 undefined. */
export const dataOf = <T,>(d: Detail<T>): T | undefined => (d.state === 'ok' ? d.data : undefined);
