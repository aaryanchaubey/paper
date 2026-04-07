import { motion, AnimatePresence } from 'framer-motion';
import { clsx } from 'clsx';
import { History } from 'lucide-react';
import type { RecentTrade } from '@/types/trade';

const strategyColors: Record<string, string> = {
    'orb': 'bg-blue-500/20 text-blue-400',
    'vwap': 'bg-purple-500/20 text-purple-400',
    'momentum': 'bg-amber-500/20 text-amber-400',
};

export default function TradesFeed({ trades }: { trades: RecentTrade[] }) {
    return (
        <div className="bg-surface border border-border rounded-xl flex flex-col overflow-hidden h-full">
            <div className="px-4 py-3 border-b border-border flex items-center justify-between">
                <h3 className="text-xs font-bold text-text-primary uppercase tracking-widest flex items-center gap-2">
                    <History size={14} className="text-primary" />
                    Recent Activity
                </h3>
                <span className="text-[10px] font-bold text-text-muted">LIVE FEED</span>
            </div>
            <div className="flex-1 overflow-y-auto p-1 font-mono">
                <AnimatePresence initial={false}>
                    {trades.map((t) => (
                        <motion.div
                            key={t.id}
                            initial={{ x: 30, opacity: 0 }}
                            animate={{ x: 0, opacity: 1 }}
                            exit={{ x: -30, opacity: 0 }}
                            transition={{ duration: 0.25 }}
                            className="flex items-center gap-2 text-xs py-1.5 px-2 rounded bg-surface/50 border border-border/50 mb-1 last:mb-0"
                        >
                            <span className="text-text-muted font-mono w-10 flex-shrink-0">{t.time}</span>
                            <span className={clsx(
                                'font-bold text-[10px] px-1.5 py-0.5 rounded',
                                t.side === 'BUY' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-red-500/20 text-red-400'
                            )}>{t.side}</span>
                            <span className="font-mono font-semibold text-text-primary">{t.symbol}</span>
                            <span className="text-text-muted font-mono">@{t.price.toLocaleString('en-IN')}</span>
                            <span className={clsx('text-[10px] px-1.5 py-0.5 rounded ml-auto', strategyColors[t.strategy] ?? 'bg-surface-2 text-text-muted')}>
                                {t.strategy.toUpperCase()}
                            </span>
                            {t.pnl !== undefined && (
                                <span className={clsx('font-mono font-semibold ml-1', t.pnl >= 0 ? 'text-emerald-400' : 'text-red-400')}>
                                    {t.pnl >= 0 ? '+' : ''}₹{t.pnl}
                                </span>
                            )}
                        </motion.div>
                    ))}
                </AnimatePresence>
                {trades.length === 0 && (
                    <div className="h-20 flex items-center justify-center text-text-muted text-[10px] uppercase tracking-tighter italic">
                        Waiting for trades...
                    </div>
                )}
            </div>
        </div>
    );
}
