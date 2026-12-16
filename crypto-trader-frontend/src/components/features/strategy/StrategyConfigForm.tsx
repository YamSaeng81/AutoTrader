import type { StrategyInfo } from '@/lib/types';

export default function StrategyConfigForm({ strategy }: { strategy: StrategyInfo }) {
    const timeframes = strategy.allowedTimeframes;
    const coins = strategy.recommendedCoins;

    return (
        <div className="space-y-4 text-sm">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
                <dt className="text-slate-600 dark:text-slate-300">최소 캔들 수</dt>
                <dd>{strategy.minimumCandleCount.toLocaleString()}봉</dd>
                <dt className="text-slate-600 dark:text-slate-300">허용 주기</dt>
                <dd className="break-words">{timeframes?.length ? timeframes.join(', ') : '제한 없음'}</dd>
                <dt className="text-slate-600 dark:text-slate-300">추천 코인</dt>
                <dd className="break-words">{coins?.length ? coins.join(', ') : '지정 없음'}</dd>
                <dt className="text-slate-600 dark:text-slate-300">코드 상태</dt>
                <dd className="break-words">{strategy.status}</dd>
                <dt className="text-slate-600 dark:text-slate-300">DB 상태</dt>
                <dd>{strategy.isActive ? '활성' : '비활성 · 신규 세션 생성 차단'}</dd>
            </dl>
            {strategy.status === 'SKELETON' && <p className="text-slate-600 dark:text-slate-300">테스트·보존 전용 전략입니다.</p>}
            <p className="rounded-lg bg-slate-100 p-3 text-slate-700 dark:bg-slate-800 dark:text-slate-200">
                파라미터는 전략 기본값 또는 세션 생성 시 개별 설정으로 관리됩니다.
            </p>
        </div>
    );
}
