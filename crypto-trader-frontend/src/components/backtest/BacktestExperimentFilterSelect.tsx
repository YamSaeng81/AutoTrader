import type { BacktestExperimentFilter } from '@/lib/backtestExperimentBadges';

const options: { value: BacktestExperimentFilter; label: string }[] = [
  { value: 'ALL', label: '실험 조건 전체' },
  { value: 'ENTRY_FILTER', label: '진입 필터(F1~F3) 포함' },
  { value: 'VOL_TARGET', label: 'VolTarget 포함' },
  { value: 'OTHER_OVERRIDE', label: '트레일링·최대 보유·손절 중 하나 이상 포함' },
  { value: 'DEFAULT_V6', label: '기본 v6 (실험 배지 없음)' },
];

type Props = {
  value: BacktestExperimentFilter;
  onChange: (value: BacktestExperimentFilter) => void;
  className: string;
};

export function BacktestExperimentFilterSelect({ value, onChange, className }: Props) {
  return (
    <select
      aria-label="실험 조건"
      value={value}
      onChange={event => {
        const option = options.find(option => option.value === event.target.value);
        if (option) onChange(option.value);
      }}
      className={`max-w-full rounded-lg border border-slate-200 bg-white px-3 text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:scheme-dark ${className}`}
    >
      {options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
    </select>
  );
}
