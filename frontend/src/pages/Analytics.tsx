import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    BarChart3, TrendingUp, Clock, PieChart, GitCompare, Receipt, Calculator,
    AlertTriangle, RefreshCw, Activity
} from 'lucide-react';
import { usePerformanceMetrics, useStreaks, useTimeAnalysis, useSymbolBreakdown, useStrategyComparison, useCharges, useTaxEstimate } from '@/services/queries/useAnalytics';
import { useAppStore } from '@/store/useAppStore';

type Tab = 'performance' | 'streaks' | 'time' | 'symbols' | 'strategies' | 'charges' | 'tax';

const tabs: { id: Tab; label: string; icon: typeof BarChart3 }[] = [
    { id: 'performance', label: 'Performance', icon: BarChart3 },
    { id: 'streaks', label: 'Streaks', icon: TrendingUp },
    { id: 'time', label: 'Time Analysis', icon: Clock },
    { id: 'symbols', label: 'Symbols', icon: PieChart },
    { id: 'strategies', label: 'Strategies', icon: GitCompare },
    { id: 'charges', label: 'Charges', icon: Receipt },
    { id: 'tax', label: 'Tax', icon: Calculator },
];

export default function Analytics() {
    const [tab, setTab] = useState<Tab>('performance');
    const [mode, setMode] = useState<string>('paper');
    const [days, setDays] = useState(90);
    const isDummyData = useAppStore((s) => s.isDummyData);

    return (
        <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="p-6 space-y-6"
        >
            {/* Header */}
            <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-primary/10 flex items-center justify-center">
                        <Activity size={20} className="text-primary" />
                    </div>
                    <div>
                        <h1 className="text-xl font-black text-text-primary uppercase tracking-tight">Analytics</h1>
                        <p className="text-[10px] text-text-muted uppercase tracking-widest mt-0.5">Advanced Performance Metrics</p>
                    </div>
                </div>
                <div className="flex gap-2">
                    <select value={mode} onChange={(e) => setMode(e.target.value)}
                        className="bg-surface-2 border border-border text-text-primary text-[11px] font-bold uppercase tracking-wider rounded-lg px-3 py-2 hover:border-text-muted transition-colors cursor-pointer">
                        <option value="paper">Paper</option>
                        <option value="live">Live</option>
                    </select>
                    <select value={days} onChange={(e) => setDays(Number(e.target.value))}
                        className="bg-surface-2 border border-border text-text-primary text-[11px] font-bold uppercase tracking-wider rounded-lg px-3 py-2 hover:border-text-muted transition-colors cursor-pointer">
                        <option value={30}>30 Days</option>
                        <option value={90}>90 Days</option>
                        <option value={180}>180 Days</option>
                        <option value={365}>1 Year</option>
                    </select>
                </div>
            </div>

            {/* Tabs */}
            <div className="flex gap-1 bg-surface-2/30 p-1.5 rounded-xl overflow-x-auto custom-scrollbar">
                {tabs.map(({ id, label, icon: Icon }) => (
                    <button key={id} onClick={() => setTab(id)}
                        className={`relative flex items-center gap-2 px-4 py-2.5 rounded-lg text-[10px] font-black uppercase tracking-widest whitespace-nowrap transition-all duration-200 ${
                            tab === id
                                ? 'bg-primary text-white shadow-lg shadow-primary/25 scale-[1.02]'
                                : 'text-text-muted hover:text-text-primary hover:bg-surface-2'
                        }`}>
                        <Icon size={13} />
                        {label}
                    </button>
                ))}
            </div>

            {isDummyData && (
                <motion.div
                    initial={{ opacity: 0, y: -5 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="flex items-center gap-3 bg-amber-500/10 border border-amber-500/20 rounded-xl px-4 py-3"
                >
                    <AlertTriangle size={16} className="text-amber-400 flex-shrink-0" />
                    <span className="text-amber-400 text-[11px] font-bold uppercase tracking-wider">
                        Analytics requires live data. Disable dummy mode in the header to see real metrics.
                    </span>
                </motion.div>
            )}

            {/* Tab Content with AnimatePresence */}
            <AnimatePresence mode="wait">
                <motion.div
                    key={tab}
                    initial={{ opacity: 0, x: 10 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: -10 }}
                    transition={{ duration: 0.2 }}
                    className="card p-6"
                >
                    {tab === 'performance' && <PerformanceTab mode={mode} days={days} />}
                    {tab === 'streaks' && <StreaksTab mode={mode} days={days} />}
                    {tab === 'time' && <TimeTab mode={mode} days={days} />}
                    {tab === 'symbols' && <SymbolsTab mode={mode} days={days} />}
                    {tab === 'strategies' && <StrategiesTab mode={mode} days={days} />}
                    {tab === 'charges' && <ChargesTab mode={mode} />}
                    {tab === 'tax' && <TaxTab />}
                </motion.div>
            </AnimatePresence>
        </motion.div>
    );
}

/* ── Shared Components ────────────────────────────────────── */

function SkeletonGrid({ count = 8 }: { count?: number }) {
    return (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {Array.from({ length: count }).map((_, i) => (
                <div key={i} className="skeleton h-24 rounded-xl" />
            ))}
        </div>
    );
}

function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
    return (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-col items-center justify-center py-12 gap-4">
            <div className="w-12 h-12 rounded-full bg-red-500/10 flex items-center justify-center">
                <AlertTriangle size={24} className="text-red-400" />
            </div>
            <p className="text-sm text-text-muted">{message}</p>
            {onRetry && (
                <button onClick={onRetry} className="flex items-center gap-2 text-xs font-bold text-primary hover:underline">
                    <RefreshCw size={12} /> Retry
                </button>
            )}
        </motion.div>
    );
}

function EmptyState({ message }: { message: string }) {
    return (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-col items-center justify-center py-12 gap-3">
            <BarChart3 size={40} className="text-text-muted/30" />
            <p className="text-sm text-text-muted">{message}</p>
        </motion.div>
    );
}

function MetricCard({ label, value, suffix, positive, delay = 0 }: {
    label: string; value: string | number | null; suffix?: string; positive?: boolean; delay?: number;
}) {
    const color = positive === undefined ? 'text-text-primary' : positive ? 'text-emerald-400' : 'text-red-400';
    return (
        <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay }}
            whileHover={{ scale: 1.02, y: -2 }}
            className="bg-surface-2/40 rounded-xl p-4 border border-border/30 hover:border-primary/30 transition-colors cursor-default"
        >
            <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-2">{label}</div>
            <div className={`text-xl font-black tabular-nums ${color}`}>
                {value ?? '—'}{suffix && <span className="text-sm ml-1 font-bold">{suffix}</span>}
            </div>
        </motion.div>
    );
}

/* ── Tab Components ───────────────────────────────────────── */

function PerformanceTab({ mode, days }: { mode: string; days: number }) {
    const { data: m, isLoading, isError, refetch } = usePerformanceMetrics(mode, undefined, days);
    if (isLoading) return <SkeletonGrid count={16} />;
    if (isError) return <ErrorState message="Failed to load performance metrics" onRetry={() => refetch()} />;
    if (!m || m.total_trades === 0) return <EmptyState message="No closed trades found for this period" />;

    const metrics = [
        { label: 'Net P&L', value: `₹${m.net_pnl.toLocaleString()}`, positive: m.net_pnl >= 0 },
        { label: 'Win Rate', value: m.win_rate, suffix: '%', positive: m.win_rate >= 50 },
        { label: 'Sharpe Ratio', value: m.sharpe_ratio, positive: m.sharpe_ratio > 1 },
        { label: 'Sortino Ratio', value: m.sortino_ratio, positive: m.sortino_ratio > 1 },
        { label: 'Profit Factor', value: m.profit_factor ?? '∞', positive: (m.profit_factor ?? 0) > 1 },
        { label: 'Expectancy', value: `₹${m.expectancy.toFixed(0)}`, positive: m.expectancy > 0 },
        { label: 'Max Drawdown', value: m.max_drawdown_pct, suffix: '%', positive: false },
        { label: 'Calmar Ratio', value: m.calmar_ratio, positive: m.calmar_ratio > 1 },
        { label: 'Risk:Reward', value: `1:${m.risk_reward_ratio.toFixed(1)}`, positive: m.risk_reward_ratio > 1 },
        { label: 'Avg Win', value: `₹${m.avg_win.toFixed(0)}`, positive: true },
        { label: 'Avg Loss', value: `₹${m.avg_loss.toFixed(0)}`, positive: false },
        { label: 'Total Trades', value: m.total_trades },
        { label: 'Recovery Factor', value: m.recovery_factor, positive: m.recovery_factor > 1 },
        { label: 'DD Duration', value: m.max_drawdown_duration_days, suffix: ' trades' },
        { label: 'Wins', value: m.win_count, positive: true },
        { label: 'Losses', value: m.loss_count, positive: false },
    ];

    return (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {metrics.map((p, i) => <MetricCard key={p.label} {...p} delay={i * 0.03} />)}
        </div>
    );
}

function StreaksTab({ mode, days }: { mode: string; days: number }) {
    const { data: s, isLoading, isError, refetch } = useStreaks(mode, days);
    if (isLoading) return <SkeletonGrid count={4} />;
    if (isError) return <ErrorState message="Failed to load streak data" onRetry={() => refetch()} />;
    if (!s || s.total_trades === 0) return <EmptyState message="No trades found for streak analysis" />;

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <MetricCard label="Current Streak" value={`${s.current_streak}${s.current_streak_length}`} positive={s.current_streak === 'W'} delay={0} />
                <MetricCard label="Longest Win" value={s.longest_win_streak} suffix=" trades" positive={true} delay={0.05} />
                <MetricCard label="Longest Loss" value={s.longest_loss_streak} suffix=" trades" positive={false} delay={0.1} />
                <MetricCard label="Tilt Detected" value={s.tilt_detected ? 'YES' : 'No'} positive={!s.tilt_detected} delay={0.15} />
            </div>
            {s.tilt_detected && (
                <motion.div initial={{ opacity: 0, y: -5 }} animate={{ opacity: 1, y: 0 }}
                    className="flex items-center gap-3 bg-red-500/10 border border-red-500/20 rounded-xl px-4 py-3">
                    <AlertTriangle size={16} className="text-red-400 flex-shrink-0" />
                    <span className="text-red-400 text-[11px] font-bold uppercase tracking-wider">
                        Tilt detected: Position size increased after consecutive losses. Consider pausing.
                    </span>
                </motion.div>
            )}
            {Object.keys(s.strategy_streaks).length > 0 && (
                <div>
                    <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Per Strategy</h3>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        {Object.entries(s.strategy_streaks).map(([name, data], i) => (
                            <motion.div key={name}
                                initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: i * 0.05 }}
                                className="bg-surface-2/30 rounded-xl p-4 border border-border/20 hover:border-primary/20 transition-colors"
                            >
                                <div className="text-xs font-black text-text-primary uppercase mb-2">{name}</div>
                                <div className="text-xs text-text-muted space-y-1">
                                    <div>Current: <span className={data.current === 'W' ? 'text-emerald-400 font-bold' : 'text-red-400 font-bold'}>{data.current}{data.current_length}</span></div>
                                    <div>Best Win: <span className="text-emerald-400">{data.longest_win}</span> | Worst Loss: <span className="text-red-400">{data.longest_loss}</span></div>
                                </div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}

function TimeTab({ mode, days }: { mode: string; days: number }) {
    const { data: t, isLoading, isError, refetch } = useTimeAnalysis(mode, days);
    if (isLoading) return <SkeletonGrid count={4} />;
    if (isError) return <ErrorState message="Failed to load time analysis" onRetry={() => refetch()} />;
    if (!t || t.total_trades === 0) return <EmptyState message="No trades found for time analysis" />;

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <MetricCard label="Best Hour" value={t.best_hour ?? '—'} positive={true} delay={0} />
                <MetricCard label="Worst Hour" value={t.worst_hour ?? '—'} positive={false} delay={0.05} />
                <MetricCard label="Best Day" value={t.best_day ?? '—'} positive={true} delay={0.1} />
                <MetricCard label="Worst Day" value={t.worst_day ?? '—'} positive={false} delay={0.15} />
            </div>
            <div>
                <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Hourly P&L (IST)</h3>
                <div className="grid grid-cols-3 md:grid-cols-6 gap-2">
                    {t.hourly.filter(h => h.trades > 0).map((h, i) => (
                        <motion.div key={h.hour} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }}
                            transition={{ delay: i * 0.03 }} whileHover={{ scale: 1.05 }}
                            className="bg-surface-2/30 rounded-xl p-3 border border-border/20 text-center hover:border-primary/20 transition-colors cursor-default">
                            <div className="text-[10px] font-black text-text-muted uppercase">{h.hour}</div>
                            <div className={`text-sm font-black tabular-nums mt-1 ${h.pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>₹{h.pnl.toFixed(0)}</div>
                            <div className="text-[9px] text-text-muted mt-0.5">{h.trades} trades</div>
                        </motion.div>
                    ))}
                </div>
            </div>
            <div>
                <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Day of Week</h3>
                <div className="grid grid-cols-5 gap-2">
                    {t.daily.map((d, i) => (
                        <motion.div key={d.day} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                            transition={{ delay: i * 0.05 }} whileHover={{ scale: 1.05 }}
                            className="bg-surface-2/30 rounded-xl p-3 border border-border/20 text-center hover:border-primary/20 transition-colors cursor-default">
                            <div className="text-[10px] font-black text-text-muted uppercase">{d.day.slice(0, 3)}</div>
                            <div className={`text-sm font-black tabular-nums mt-1 ${d.pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>₹{d.pnl.toFixed(0)}</div>
                            <div className="text-[9px] text-text-muted mt-0.5">{d.trades} ({d.wins}W)</div>
                        </motion.div>
                    ))}
                </div>
            </div>
        </div>
    );
}

function SymbolsTab({ mode, days }: { mode: string; days: number }) {
    const { data: b, isLoading, isError, refetch } = useSymbolBreakdown(mode, days);
    if (isLoading) return <><SkeletonGrid count={2} /><div className="skeleton h-64 mt-4 rounded-xl" /></>;
    if (isError) return <ErrorState message="Failed to load symbol breakdown" onRetry={() => refetch()} />;
    if (!b || b.total_trades === 0) return <EmptyState message="No trades found for symbol analysis" />;

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4">
                <MetricCard label="Best Symbol" value={b.best_symbol ?? '—'} positive={true} />
                <MetricCard label="Worst Symbol" value={b.worst_symbol ?? '—'} positive={false} delay={0.05} />
            </div>
            <div className="overflow-x-auto custom-scrollbar">
                <table className="w-full text-xs">
                    <thead>
                        <tr className="text-[10px] text-text-muted uppercase tracking-widest border-b border-border">
                            <th className="text-left py-3 px-3">Symbol</th>
                            <th className="text-left py-3 px-3">Sector</th>
                            <th className="text-right py-3 px-3">P&L</th>
                            <th className="text-right py-3 px-3">Trades</th>
                            <th className="text-right py-3 px-3">Win Rate</th>
                        </tr>
                    </thead>
                    <tbody>
                        {b.symbols.map((s, i) => (
                            <motion.tr key={s.symbol}
                                initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.02 }}
                                className="border-b border-border/10 hover:bg-primary/[0.03] transition-colors">
                                <td className="py-2.5 px-3 font-bold text-text-primary">{s.symbol}</td>
                                <td className="py-2.5 px-3"><span className="text-[10px] bg-surface-2 px-2 py-0.5 rounded-full text-text-muted">{s.sector}</span></td>
                                <td className={`py-2.5 px-3 text-right font-black tabular-nums ${s.pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>₹{s.pnl.toLocaleString()}</td>
                                <td className="py-2.5 px-3 text-right text-text-muted tabular-nums">{s.trades}</td>
                                <td className="py-2.5 px-3 text-right">
                                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${s.win_rate >= 50 ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'}`}>
                                        {s.win_rate}%
                                    </span>
                                </td>
                            </motion.tr>
                        ))}
                    </tbody>
                </table>
            </div>
            {b.sectors.length > 0 && (
                <div>
                    <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Sector Breakdown</h3>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        {b.sectors.map((s, i) => (
                            <motion.div key={s.sector} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: i * 0.04 }} whileHover={{ scale: 1.02 }}
                                className="bg-surface-2/30 rounded-xl p-4 border border-border/20 hover:border-primary/20 transition-colors cursor-default">
                                <div className="text-[10px] font-black text-text-primary uppercase tracking-wider">{s.sector}</div>
                                <div className={`text-lg font-black tabular-nums mt-1 ${s.pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>₹{s.pnl.toLocaleString()}</div>
                                <div className="text-[9px] text-text-muted mt-1">{s.trades} trades | {s.win_rate}% WR</div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}

function StrategiesTab({ mode, days }: { mode: string; days: number }) {
    const { data: c, isLoading, isError, refetch } = useStrategyComparison(mode, days);
    if (isLoading) return <div className="skeleton h-64 rounded-xl" />;
    if (isError) return <ErrorState message="Failed to load strategy comparison" onRetry={() => refetch()} />;
    if (!c || c.strategies.length === 0) return <EmptyState message="No strategy data available" />;

    return (
        <div className="space-y-6">
            <div className="overflow-x-auto custom-scrollbar">
                <table className="w-full text-xs">
                    <thead>
                        <tr className="text-[10px] text-text-muted uppercase tracking-widest border-b border-border">
                            <th className="text-left py-3 px-3">Strategy</th>
                            <th className="text-right py-3 px-3">Net P&L</th>
                            <th className="text-right py-3 px-3">Trades</th>
                            <th className="text-right py-3 px-3">Win Rate</th>
                            <th className="text-right py-3 px-3">Sharpe</th>
                            <th className="text-right py-3 px-3">Profit Factor</th>
                            <th className="text-right py-3 px-3">Max DD</th>
                        </tr>
                    </thead>
                    <tbody>
                        {c.strategies.map((s, i) => (
                            <motion.tr key={s.strategy}
                                initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.05 }}
                                className="border-b border-border/10 hover:bg-primary/[0.03] transition-colors">
                                <td className="py-3 px-3 font-black text-text-primary uppercase tracking-wider">{s.strategy}</td>
                                <td className={`py-3 px-3 text-right font-black tabular-nums ${s.net_pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>₹{s.net_pnl.toLocaleString()}</td>
                                <td className="py-3 px-3 text-right text-text-muted tabular-nums">{s.total_trades}</td>
                                <td className="py-3 px-3 text-right tabular-nums">{s.win_rate}%</td>
                                <td className={`py-3 px-3 text-right font-bold tabular-nums ${s.sharpe_ratio > 1 ? 'text-emerald-400' : s.sharpe_ratio > 0 ? 'text-text-primary' : 'text-red-400'}`}>{s.sharpe_ratio}</td>
                                <td className="py-3 px-3 text-right tabular-nums">{s.profit_factor ?? '∞'}</td>
                                <td className="py-3 px-3 text-right text-red-400 tabular-nums">{s.max_drawdown_pct}%</td>
                            </motion.tr>
                        ))}
                    </tbody>
                </table>
            </div>
            {Object.keys(c.correlation).length > 0 && (
                <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
                    <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Return Correlation Matrix</h3>
                    <div className="overflow-x-auto custom-scrollbar">
                        <table className="text-xs">
                            <thead>
                                <tr><th className="px-4 py-2"></th>{Object.keys(c.correlation).map(s => <th key={s} className="px-4 py-2 text-[10px] text-text-muted uppercase tracking-wider font-black">{s}</th>)}</tr>
                            </thead>
                            <tbody>
                                {Object.entries(c.correlation).map(([s1, row]) => (
                                    <tr key={s1}>
                                        <td className="px-4 py-2 font-black text-text-primary uppercase tracking-wider text-[10px]">{s1}</td>
                                        {Object.values(row).map((v, i) => (
                                            <td key={i} className="px-4 py-2 text-center font-bold tabular-nums rounded-lg" style={{
                                                backgroundColor: v > 0.5 ? `rgba(239,68,68,${Math.min(Math.abs(v) * 0.4, 0.4)})` :
                                                    v < -0.3 ? `rgba(34,197,94,${Math.min(Math.abs(v) * 0.4, 0.4)})` : 'transparent',
                                                color: Math.abs(v) > 0.3 ? 'white' : undefined
                                            }}>{v.toFixed(2)}</td>
                                        ))}
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    <p className="text-[9px] text-text-muted mt-2">Red = correlated (same risk), Green = uncorrelated (diversified)</p>
                </motion.div>
            )}
        </div>
    );
}

function ChargesTab({ mode }: { mode: string }) {
    const { data: c, isLoading, isError, refetch } = useCharges(mode, 'month');
    if (isLoading) return <SkeletonGrid count={4} />;
    if (isError) return <ErrorState message="Failed to load charges data" onRetry={() => refetch()} />;
    if (!c || c.total_trades === 0) return <EmptyState message="No trades found for charges calculation" />;

    const chargeItems = [
        { label: 'Brokerage', value: c.charges.brokerage },
        { label: 'STT', value: c.charges.stt },
        { label: 'Exchange', value: c.charges.exchange_charges },
        { label: 'GST (18%)', value: c.charges.gst },
        { label: 'SEBI Fee', value: c.charges.sebi_fee },
        { label: 'Stamp Duty', value: c.charges.stamp_duty },
    ];

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <MetricCard label="Gross P&L" value={`₹${c.gross_pnl.toLocaleString()}`} positive={c.gross_pnl >= 0} />
                <MetricCard label="Total Charges" value={`₹${c.charges.total_charges.toLocaleString()}`} positive={false} delay={0.05} />
                <MetricCard label="Net After Charges" value={`₹${c.net_after_charges.toLocaleString()}`} positive={c.net_after_charges >= 0} delay={0.1} />
                <MetricCard label="Charges % of Profit" value={c.charges_as_pct_of_profit?.toFixed(1) ?? '—'} suffix="%" delay={0.15} />
            </div>
            <div>
                <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Charge Breakdown (Monthly)</h3>
                <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                    {chargeItems.map((item, i) => (
                        <motion.div key={item.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                            transition={{ delay: i * 0.04 }} whileHover={{ scale: 1.02 }}
                            className="bg-surface-2/30 rounded-xl p-4 border border-border/20 hover:border-primary/20 transition-colors cursor-default">
                            <div className="text-[10px] text-text-muted font-black uppercase tracking-widest">{item.label}</div>
                            <div className="text-lg font-black text-text-primary tabular-nums mt-1">₹{item.value.toFixed(2)}</div>
                        </motion.div>
                    ))}
                </div>
            </div>
            <div className="text-[10px] text-text-muted bg-surface-2/20 rounded-lg px-4 py-2.5 border border-border/10">
                Turnover: ₹{c.total_turnover.toLocaleString()} | Charges as % of turnover: {c.charges_as_pct_of_turnover.toFixed(4)}%
            </div>
        </div>
    );
}

function TaxTab() {
    const { data: t, isLoading, isError, refetch } = useTaxEstimate();
    if (isLoading) return <SkeletonGrid count={4} />;
    if (isError) return <ErrorState message="Failed to load tax estimate" onRetry={() => refetch()} />;
    if (!t || t.total_trades === 0) return <EmptyState message="No trades found for this financial year" />;

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <MetricCard label={`FY ${t.fy}`} value={`₹${t.intraday_pnl.toLocaleString()}`} positive={t.intraday_pnl >= 0} />
                <MetricCard label="Turnover" value={`₹${t.turnover_crore.toFixed(2)} Cr`} delay={0.05} />
                <MetricCard label="Tax Audit" value={t.tax_audit_required ? 'REQUIRED' : 'Not Required'} positive={!t.tax_audit_required} delay={0.1} />
                <MetricCard label="Est. Tax (30%)" value={`₹${t.estimated_tax_at_30pct.toLocaleString()}`} positive={false} delay={0.15} />
            </div>
            {t.tax_audit_required && (
                <motion.div initial={{ opacity: 0, y: -5 }} animate={{ opacity: 1, y: 0 }}
                    className="flex items-center gap-3 bg-red-500/10 border border-red-500/20 rounded-xl px-4 py-3">
                    <AlertTriangle size={16} className="text-red-400 flex-shrink-0" />
                    <span className="text-red-400 text-[11px] font-bold uppercase tracking-wider">{t.tax_audit_reason}</span>
                </motion.div>
            )}
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}
                className="bg-surface-2/30 rounded-xl p-4 border border-border/20">
                <div className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-2">Classification</div>
                <div className="text-sm text-text-primary font-bold">{t.classification}</div>
                <div className="text-xs text-text-muted mt-2">Profit as % of turnover: <span className="font-bold tabular-nums">{t.profit_pct_of_turnover.toFixed(2)}%</span></div>
            </motion.div>
            <div>
                <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">Advance Tax Schedule</h3>
                <div className="grid grid-cols-4 gap-3">
                    {t.advance_tax_schedule.map((a, i) => (
                        <motion.div key={a.date} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }}
                            transition={{ delay: i * 0.05 }} whileHover={{ scale: 1.05 }}
                            className="bg-surface-2/30 rounded-xl p-3 border border-border/20 text-center hover:border-primary/20 transition-colors cursor-default">
                            <div className="text-[10px] font-bold text-text-muted">{a.date}</div>
                            <div className="text-lg font-black text-primary tabular-nums mt-1">{a.cumulative}%</div>
                            <div className="text-[9px] text-text-muted">+{a.pct}%</div>
                        </motion.div>
                    ))}
                </div>
            </div>
            <div className="text-[10px] text-amber-400/80 bg-amber-500/5 rounded-lg px-4 py-2.5 border border-amber-500/10">{t.note}</div>
        </div>
    );
}
