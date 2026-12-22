'use client';

import { ExitReason } from '@/components/ExitReason';

import { TradeRecord } from '@/lib/types';
import { cn, parseUtc } from '@/lib/utils';
import { format } from 'date-fns';
import { formatSignedKrw, formatSignedPct, pnlTextClass } from '@/lib/pnlColor';

interface TradesTableProps {
    trades: TradeRecord[];
}

export function TradesTable({ trades }: TradesTableProps) {
    if (!trades || trades.length === 0) {
        return (
            <div className="w-full rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-8 text-center text-slate-500 dark:text-slate-400">
                <p className="font-medium">매매 기록이 없습니다.</p>
                <p className="text-sm mt-1 text-slate-400 dark:text-slate-500">백테스트 기간 동안 발생한 매매 신호가 없습니다.</p>
            </div>
        );
    }

    return (
        <div className="w-full rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
            <div className="p-5 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between ">
                <h3 className="font-semibold text-slate-800 dark:text-slate-100">상세 매매 기록</h3>
                <span className="text-xs font-medium text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-700 px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-600 shadow-sm">{trades.length}건의 거래</span>
            </div>
            <div className="overflow-x-auto">
                <table className="w-full text-sm text-left">
                    <thead className="bg-slate-50/80 dark:bg-slate-800 text-slate-500 dark:text-slate-400 font-medium border-b border-slate-200 dark:border-slate-700">
                        <tr>
                            <th className="px-5 py-3.5 whitespace-nowrap">시간</th>
                            <th className="px-5 py-3.5 whitespace-nowrap">포지션</th>
                            <th className="px-5 py-3.5 whitespace-nowrap text-right">체결가(원)</th>
                            <th className="px-5 py-3.5 whitespace-nowrap text-right">수량</th>
                            <th className="px-5 py-3.5 whitespace-nowrap text-right">수익금(원)</th>
                            <th className="px-5 py-3.5 whitespace-nowrap text-right">수익률</th>
                            <th className="px-5 py-3.5 whitespace-nowrap text-right">누적수익(원)</th>
                            <th className="px-5 py-3.5 whitespace-nowrap">신호 / 상태</th>
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                        {trades.map((trade, i) => (
                            <tr key={i} className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors group">
                                <td className="px-5 py-4 text-slate-600 dark:text-slate-300 font-medium">
                                    {format(parseUtc(trade.executedAt)!, 'yyyy.MM.dd HH:mm')}
                                </td>
                                <td className="px-5 py-4">
                                    <span className={cn(
                                        "px-2.5 py-1 rounded-md text-[11px] font-bold tracking-wide",
                                        trade.side === 'BUY'
                                            ? "bg-rose-50 text-[#f04452] dark:bg-[#ff5c69]/15 dark:text-[#ff5c69]"
                                            : "bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#4b94ff]"
                                    )}>
                                        {trade.side === 'BUY' ? '매수' : '매도'}
                                    </span>
                                </td>
                                <td className="px-5 py-4 text-right font-semibold text-slate-700 dark:text-slate-200">
                                    {trade.price.toLocaleString()}
                                </td>
                                <td className="px-5 py-4 text-right text-slate-500 dark:text-slate-400">
                                    {trade.quantity}
                                </td>
                                <td className="px-5 py-4 text-right">
                                    <span className={cn(
                                        "font-bold",
                                        pnlTextClass(trade.pnl, 0)
                                    )}>
                                        {formatSignedKrw(trade.pnl, '')}
                                    </span>
                                </td>
                                <td className="px-5 py-4 text-right">
                                    {trade.side === 'SELL' && trade.pnl !== 0 ? (() => {
                                        const cost = trade.price * trade.quantity - trade.pnl;
                                        const pct = cost !== 0 ? (trade.pnl / cost) * 100 : 0;
                                        return (
                                            <span className={cn("font-bold text-xs", pnlTextClass(pct, 2))}>
                                                {formatSignedPct(pct, 2)}
                                            </span>
                                        );
                                    })() : <span className="text-slate-300 dark:text-slate-600">—</span>}
                                </td>
                                <td className="px-5 py-4 text-right font-semibold text-slate-900 dark:text-slate-100">
                                    <span className={pnlTextClass(trade.cumulativePnl, 0)}>{formatSignedKrw(trade.cumulativePnl, '')}</span>
                                </td>
                                <td className="px-5 py-4 text-slate-500 dark:text-slate-400 max-w-[220px]">
                                    <div className="flex flex-col gap-0.5">
                                        <span className="text-[10px] uppercase font-bold text-slate-400 dark:text-slate-500 tracking-wider hidden group-hover:block transition-all">{trade.marketRegime}</span>
                                        <span className="text-xs font-medium text-slate-600 dark:text-slate-300 line-clamp-2" title={trade.signalReason}><ExitReason reason={trade.signalReason} /></span>
                                    </div>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </div>
    );
}
