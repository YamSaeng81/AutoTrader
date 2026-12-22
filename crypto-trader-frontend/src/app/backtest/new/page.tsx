import { BacktestForm } from '@/components/backtest/BacktestForm';
import { PageHeader } from '@/components/ui/MinimalLayout';

export default function NewBacktestPage() {
    return (
        <div className="max-w-4xl mx-auto animate-in fade-in slide-in-from-bottom-4 duration-500 space-y-6">
            <PageHeader title="새 백테스트" subtitle="전략·기간·자금을 설정하고 백테스트를 실행합니다." backHref="/backtest" backLabel="백테스트 목록" />
            <BacktestForm />
        </div>
    );
}
