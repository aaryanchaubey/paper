import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    FlaskConical, Play, FileText, Dice5, Waypoints, ShieldCheck,
    Receipt, History, AlertTriangle, RefreshCw
} from 'lucide-react';
import {
    useRunBacktest, useBacktestHistory, useGenerateReport,
    useMonteCarlo, useWalkForward, useApprovalGate,
    useCostEstimate, useOverfittingCheck,
} from '@/services/queries/useBacktest';

type Tab = 'run' | 'report' | 'montecarlo' | 'walkforward' | 'approval' | 'costs' | 'history';

const tabs: { id: Tab; label: string; icon: typeof FlaskConical }[] = [
    { id: 'run', label: 'Run', icon: Play },
    { id: 'report', label: 'Full Report', icon: FileText },
    { id: 'montecarlo', label: 'Monte Carlo', icon: Dice5 },
    { id: 'walkforward', label: 'Walk-Forward', icon: Waypoints },
    { id: 'approval', label: 'Approval', icon: ShieldCheck },
    { id: 'costs', label: 'Costs', icon: Receipt },
    { id: 'history', label: 'History', icon: History },
];

export default function Backtest() {
    const [tab, setTab] = useState<Tab>('run');

    return (
        <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="p-6 space-y-6"
        >
            <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-primary/10 flex items-center justify-center">
                    <FlaskConical size={20} className="text-primary" />
                </div>
                <div>
                    <h1 className="text-xl font-black text-text-primary uppercase tracking-tight">Backtest</h1>
                    <p className="text-[10px] text-text-muted uppercase tracking-widest mt-0.5">Strategy Validation Framework</p>
                </div>
            </div>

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

            <AnimatePresence mode="wait">
                <motion.div key={tab}
                    initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: -10 }} transition={{ duration: 0.2 }}
                    className="card p-6">
                    {tab === 'run' && <RunTab />}
                    {tab === 'report' && <ReportTab />}
                    {tab === 'montecarlo' && <MonteCarloTab />}
                    {tab === 'walkforward' && <WalkForwardTab />}
                    {tab === 'approval' && <ApprovalTab />}
                    {tab === 'costs' && <CostsTab />}
                    {tab === 'history' && <HistoryTab />}
                </motion.div>
            </AnimatePresence>
        </motion.div>
    );
}

/* ── Shared ────────────────────────────────────────────── */
function MetricCard({ label, value, suffix, positive, delay = 0 }: {
    label: string; value: string | number | null; suffix?: string; positive?: boolean; delay?: number;
}) {
    const color = positive === undefined ? 'text-text-primary' : positive ? 'text-emerald-400' : 'text-red-400';
    return (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay }}
            whileHover={{ scale: 1.02, y: -2 }}
            className="bg-surface-2/40 rounded-xl p-4 border border-border/30 hover:border-primary/30 transition-colors cursor-default">
            <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-2">{label}</div>
            <div className={`text-xl font-black tabular-nums ${color}`}>
                {value ?? '—'}{suffix && <span className="text-sm ml-1 font-bold">{suffix}</span>}
            </div>
        </motion.div>
    );
}

function InputField({ label, value, onChange, type = 'number', placeholder }: {
    label: string; value: string; onChange: (v: string) => void; type?: string; placeholder?: string;
}) {
    return (
        <div>
            <label className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-1 block">{label}</label>
            <input type={type} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
                className="w-full bg-surface-2 border border-border text-text-primary text-xs rounded-lg px-3 py-2 focus:border-primary outline-none transition-colors" />
        </div>
    );
}

function SelectField({ label, value, onChange, options }: {
    label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[];
}) {
    return (
        <div>
            <label className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-1 block">{label}</label>
            <select value={value} onChange={(e) => onChange(e.target.value)}
                className="w-full bg-surface-2 border border-border text-text-primary text-xs rounded-lg px-3 py-2 focus:border-primary outline-none transition-colors cursor-pointer">
                {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
        </div>
    );
}

function ActionButton({ onClick, loading, label }: { onClick: () => void; loading?: boolean; label: string }) {
    return (
        <button onClick={onClick} disabled={loading}
            className="bg-primary text-white text-[10px] font-black uppercase tracking-widest px-6 py-2.5 rounded-lg hover:bg-primary/80 disabled:opacity-50 transition-all shadow-lg shadow-primary/20">
            {loading ? 'Processing...' : label}
        </button>
    );
}

/* ── Run ───────────────────────────────────────────────── */
function RunTab() {
    const [strategy, setStrategy] = useState('orb');
    const [symbols, setSymbols] = useState('RELIANCE,TCS,HDFCBANK');
    const [capital, setCapital] = useState('100000');
    const { mutate, data, isPending } = useRunBacktest();

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-3 gap-4">
                <SelectField label="Strategy" value={strategy} onChange={setStrategy} options={[
                    { value: 'orb', label: 'ORB' }, { value: 'vwap', label: 'VWAP' }, { value: 'momentum', label: 'Momentum' },
                ]} />
                <InputField label="Symbols (comma-separated)" value={symbols} onChange={setSymbols} type="text" />
                <InputField label="Capital" value={capital} onChange={setCapital} />
            </div>
            <ActionButton label="Run Backtest" loading={isPending}
                onClick={() => mutate({ strategy, symbols: symbols.split(',').map(s => s.trim()), initial_capital: parseFloat(capital) })} />
            {data && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <MetricCard label="Total Trades" value={data.total_trades} />
                    <MetricCard label="Win Rate" value={data.win_rate} suffix="%" positive={(data.win_rate ?? 0) >= 50} delay={0.05} />
                    <MetricCard label="Total P&L" value={`₹${data.total_pnl?.toLocaleString()}`} positive={(data.total_pnl ?? 0) >= 0} delay={0.1} />
                    <MetricCard label="Sharpe" value={data.sharpe_ratio} positive={(data.sharpe_ratio ?? 0) > 1} delay={0.15} />
                </div>
            )}
        </div>
    );
}

/* ── Full Report ───────────────────────────────────────── */
function ReportTab() {
    const { mutate, data, isPending } = useGenerateReport();
    const [strategyName, setStrategyName] = useState('orb');

    const handleGenerate = () => {
        // Demo trade data for report generation
        const demoTrades = Array.from({ length: 120 }, (_, i) => ({
            symbol: 'RELIANCE', side: 'BUY',
            entry_price: 2500 + Math.random() * 100,
            exit_price: 2500 + Math.random() * 100,
            quantity: 100, return_pct: (Math.random() - 0.45) * 0.04,
            entry_date: `2024-0${1 + Math.floor(i / 20)}-${String(1 + (i % 28)).padStart(2, '0')}`,
            exit_date: `2024-0${1 + Math.floor(i / 20)}-${String(2 + (i % 27)).padStart(2, '0')}`,
        }));
        mutate({ strategy_name: strategyName, trades: demoTrades });
    };

    return (
        <div className="space-y-6">
            <div className="flex items-center gap-4">
                <InputField label="Strategy Name" value={strategyName} onChange={setStrategyName} type="text" />
                <div className="pt-5"><ActionButton label="Generate Report" loading={isPending} onClick={handleGenerate} /></div>
            </div>
            {data?.report && (
                <div className="space-y-4">
                    <div className="flex items-center gap-3">
                        <span className={`text-xs font-black px-3 py-1.5 rounded-lg ${data.report.approved_for_live ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'}`}>
                            {data.report.approved_for_live ? 'APPROVED FOR LIVE' : 'REJECTED'}
                        </span>
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                        <MetricCard label="Sharpe" value={data.report.sharpe_ratio} positive={data.report.sharpe_ratio > 1} />
                        <MetricCard label="Sortino" value={data.report.sortino_ratio} positive={data.report.sortino_ratio > 1.5} delay={0.03} />
                        <MetricCard label="Calmar" value={data.report.calmar_ratio} positive={data.report.calmar_ratio > 0.5} delay={0.06} />
                        <MetricCard label="Max DD" value={data.report.max_drawdown_pct} suffix="%" positive={false} delay={0.09} />
                        <MetricCard label="Alpha" value={data.report.alpha} suffix="%" positive={data.report.alpha > 0} delay={0.12} />
                        <MetricCard label="Profit Factor" value={data.report.profit_factor} positive={data.report.profit_factor > 1.5} delay={0.15} />
                        <MetricCard label="Win Rate" value={data.report.win_rate} suffix="%" positive={data.report.win_rate >= 50} delay={0.18} />
                        <MetricCard label="WFE" value={data.report.walk_forward_efficiency} positive={data.report.walk_forward_efficiency > 0.5} delay={0.21} />
                    </div>
                    {data.report.rejection_reasons.length > 0 && (
                        <div className="space-y-2">
                            {data.report.rejection_reasons.map((r, i) => (
                                <div key={i} className="flex items-center gap-2 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
                                    <AlertTriangle size={12} className="text-red-400 flex-shrink-0" />
                                    <span className="text-red-400 text-[11px] font-bold">{r}</span>
                                </div>
                            ))}
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}

/* ── Monte Carlo ───────────────────────────────────────── */
function MonteCarloTab() {
    const { mutate, data, isPending } = useMonteCarlo();
    const [capital, setCapital] = useState('100000');
    const [sims, setSims] = useState('10000');

    const handleRun = () => {
        const returns = Array.from({ length: 200 }, () => (Math.random() - 0.45) * 0.04);
        mutate({ trade_returns: returns, starting_capital: parseFloat(capital), num_simulations: parseInt(sims) });
    };

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4">
                <InputField label="Starting Capital" value={capital} onChange={setCapital} />
                <InputField label="Simulations" value={sims} onChange={setSims} />
            </div>
            <ActionButton label="Run Monte Carlo" loading={isPending} onClick={handleRun} />
            {data && (
                <div className="space-y-4">
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                        <MetricCard label="Median Return" value={`₹${data.monte_carlo.median_return.toLocaleString()}`} positive={data.monte_carlo.median_return > parseFloat(capital)} />
                        <MetricCard label="VaR 95%" value={`₹${data.monte_carlo.var_95.toLocaleString()}`} positive={false} delay={0.05} />
                        <MetricCard label="VaR 99%" value={`₹${data.monte_carlo.var_99.toLocaleString()}`} positive={false} delay={0.1} />
                        <MetricCard label="P(Loss)" value={(data.monte_carlo.probability_loss * 100).toFixed(1)} suffix="%" positive={data.monte_carlo.probability_loss < 0.3} delay={0.15} />
                    </div>
                    <div className="grid grid-cols-2 gap-4">
                        <MetricCard label="Best Case" value={`₹${data.monte_carlo.best_case.toLocaleString()}`} positive delay={0.2} />
                        <MetricCard label="Worst Case" value={`₹${data.monte_carlo.worst_case.toLocaleString()}`} positive={false} delay={0.25} />
                    </div>
                    <div className="bg-surface-2/30 rounded-xl p-4 border border-border/20">
                        <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-2">Drawdown Distribution</div>
                        <div className="grid grid-cols-3 gap-3">
                            <MetricCard label="Median DD" value={(data.drawdown_distribution.median_dd * 100).toFixed(1)} suffix="%" />
                            <MetricCard label="95th DD" value={(data.drawdown_distribution.dd_95 * 100).toFixed(1)} suffix="%" positive={false} delay={0.05} />
                            <MetricCard label="Worst DD" value={(data.drawdown_distribution.worst_dd * 100).toFixed(1)} suffix="%" positive={false} delay={0.1} />
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}

/* ── Walk-Forward ──────────────────────────────────────── */
function WalkForwardTab() {
    const { mutate, data, isPending } = useWalkForward();
    const [start, setStart] = useState('2020-01-01');
    const [end, setEnd] = useState('2024-12-31');
    const [trainMonths, setTrainMonths] = useState('36');
    const [testMonths, setTestMonths] = useState('3');

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <InputField label="Start Date" value={start} onChange={setStart} type="date" />
                <InputField label="End Date" value={end} onChange={setEnd} type="date" />
                <InputField label="Train Months" value={trainMonths} onChange={setTrainMonths} />
                <InputField label="Test Months" value={testMonths} onChange={setTestMonths} />
            </div>
            <ActionButton label="Generate Windows" loading={isPending}
                onClick={() => mutate({ data_start: start, data_end: end, train_months: parseInt(trainMonths), test_months: parseInt(testMonths) })} />
            {data && (
                <div className="space-y-4">
                    <MetricCard label="Total Windows" value={data.total_windows} />
                    <div className="overflow-x-auto custom-scrollbar">
                        <table className="w-full text-xs">
                            <thead>
                                <tr className="text-[10px] text-text-muted uppercase tracking-widest border-b border-border">
                                    <th className="text-left py-3 px-3">#</th>
                                    <th className="text-left py-3 px-3">Train Start</th>
                                    <th className="text-left py-3 px-3">Train End</th>
                                    <th className="text-left py-3 px-3">Test Start</th>
                                    <th className="text-left py-3 px-3">Test End</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.windows.map((w, i) => (
                                    <motion.tr key={w.window_id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.03 }}
                                        className="border-b border-border/10 hover:bg-primary/[0.03] transition-colors">
                                        <td className="py-2.5 px-3 font-bold text-text-primary">{w.window_id}</td>
                                        <td className="py-2.5 px-3 text-text-muted tabular-nums">{w.train_start}</td>
                                        <td className="py-2.5 px-3 text-text-muted tabular-nums">{w.train_end}</td>
                                        <td className="py-2.5 px-3 text-primary tabular-nums">{w.test_start}</td>
                                        <td className="py-2.5 px-3 text-primary tabular-nums">{w.test_end}</td>
                                    </motion.tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}
        </div>
    );
}

/* ── Approval Gate ─────────────────────────────────────── */
function ApprovalTab() {
    const { mutate, data, isPending } = useApprovalGate();
    const [sharpe, setSharpe] = useState('1.5');
    const [sortino, setSortino] = useState('2.0');
    const [maxDD, setMaxDD] = useState('0.15');
    const [profitFactor, setProfitFactor] = useState('1.8');
    const [trades, setTrades] = useState('150');

    const handleCheck = () => {
        mutate({
            metrics: {
                sharpe_ratio: parseFloat(sharpe), sortino_ratio: parseFloat(sortino),
                max_drawdown_pct: parseFloat(maxDD), profit_factor: parseFloat(profitFactor),
                total_trades: parseInt(trades), calmar_ratio: 1.0,
                walk_forward_efficiency: 0.6, max_consecutive_losses: 5, alpha: 0.05,
            },
        });
    };

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                <InputField label="Sharpe" value={sharpe} onChange={setSharpe} />
                <InputField label="Sortino" value={sortino} onChange={setSortino} />
                <InputField label="Max DD (%)" value={maxDD} onChange={setMaxDD} />
                <InputField label="Profit Factor" value={profitFactor} onChange={setProfitFactor} />
                <InputField label="Total Trades" value={trades} onChange={setTrades} />
            </div>
            <ActionButton label="Check Approval" loading={isPending} onClick={handleCheck} />
            {data && (
                <div className="space-y-4">
                    <div className={`text-sm font-black px-4 py-3 rounded-xl text-center ${data.approved ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' : 'bg-red-500/10 text-red-400 border border-red-500/20'}`}>
                        {data.approved ? 'APPROVED FOR LIVE TRADING' : 'REJECTED — Does not meet thresholds'}
                    </div>
                    <div className="overflow-x-auto custom-scrollbar">
                        <table className="w-full text-xs">
                            <thead>
                                <tr className="text-[10px] text-text-muted uppercase tracking-widest border-b border-border">
                                    <th className="text-left py-3 px-3">Metric</th>
                                    <th className="text-right py-3 px-3">Value</th>
                                    <th className="text-center py-3 px-3">Op</th>
                                    <th className="text-right py-3 px-3">Threshold</th>
                                    <th className="text-center py-3 px-3">Status</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.checks.map((c, i) => (
                                    <motion.tr key={c.metric} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.03 }}
                                        className="border-b border-border/10">
                                        <td className="py-2.5 px-3 font-bold text-text-primary">{c.metric}</td>
                                        <td className="py-2.5 px-3 text-right tabular-nums text-text-primary">{typeof c.value === 'number' ? c.value.toFixed(4) : c.value}</td>
                                        <td className="py-2.5 px-3 text-center text-text-muted">{c.op}</td>
                                        <td className="py-2.5 px-3 text-right tabular-nums text-text-muted">{typeof c.threshold === 'number' ? c.threshold : c.threshold}</td>
                                        <td className="py-2.5 px-3 text-center">
                                            <span className={`text-[10px] font-black px-2 py-0.5 rounded-full ${c.passed ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'}`}>
                                                {c.passed ? 'PASS' : 'FAIL'}
                                            </span>
                                        </td>
                                    </motion.tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}
        </div>
    );
}

/* ── Cost Analysis ─────────────────────────────────────── */
function CostsTab() {
    const [entryPrice, setEntryPrice] = useState('2500');
    const [exitPrice, setExitPrice] = useState('2550');
    const [quantity, setQuantity] = useState('100');
    const [tradeType, setTradeType] = useState('intraday');

    const canFetch = parseFloat(entryPrice) > 0 && parseFloat(exitPrice) > 0;
    const { data } = useCostEstimate(
        canFetch ? parseFloat(entryPrice) : undefined,
        canFetch ? parseFloat(exitPrice) : undefined,
        parseInt(quantity) || 100,
        tradeType,
    );

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <InputField label="Entry Price" value={entryPrice} onChange={setEntryPrice} />
                <InputField label="Exit Price" value={exitPrice} onChange={setExitPrice} />
                <InputField label="Quantity" value={quantity} onChange={setQuantity} />
                <SelectField label="Trade Type" value={tradeType} onChange={setTradeType} options={[
                    { value: 'intraday', label: 'Intraday' },
                    { value: 'delivery', label: 'Delivery' },
                    { value: 'fo', label: 'F&O' },
                ]} />
            </div>
            {data && (
                <div className="space-y-4">
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                        <MetricCard label="Total Cost" value={`₹${data.total.toFixed(2)}`} positive={false} />
                        <MetricCard label="Cost % of Turnover" value={data.cost_pct_of_turnover.toFixed(4)} suffix="%" delay={0.05} />
                        <MetricCard label="Gross P&L" value={`₹${((parseFloat(exitPrice) - parseFloat(entryPrice)) * parseInt(quantity)).toFixed(2)}`}
                            positive={(parseFloat(exitPrice) - parseFloat(entryPrice)) >= 0} delay={0.1} />
                        <MetricCard label="Net P&L" value={`₹${(((parseFloat(exitPrice) - parseFloat(entryPrice)) * parseInt(quantity)) - data.total).toFixed(2)}`}
                            positive={(((parseFloat(exitPrice) - parseFloat(entryPrice)) * parseInt(quantity)) - data.total) >= 0} delay={0.15} />
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                        {[
                            { label: 'Brokerage', value: data.brokerage },
                            { label: 'STT', value: data.stt },
                            { label: 'Exchange Charges', value: data.exchange_charges },
                            { label: 'GST (18%)', value: data.gst },
                            { label: 'SEBI Fee', value: data.sebi_fees },
                            { label: 'Stamp Duty', value: data.stamp_duty },
                        ].map((item, i) => (
                            <motion.div key={item.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: i * 0.04 }} whileHover={{ scale: 1.02 }}
                                className="bg-surface-2/30 rounded-xl p-4 border border-border/20 hover:border-primary/20 transition-colors cursor-default">
                                <div className="text-[10px] text-text-muted font-black uppercase tracking-widest">{item.label}</div>
                                <div className="text-lg font-black text-text-primary tabular-nums mt-1">₹{item.value.toFixed(2)}</div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}

/* ── History ───────────────────────────────────────────── */
function HistoryTab() {
    const { data, isLoading, isError, refetch } = useBacktestHistory();

    if (isLoading) return <div className="space-y-3">{Array.from({ length: 3 }).map((_, i) => <div key={i} className="skeleton h-16 rounded-xl" />)}</div>;
    if (isError) return (
        <div className="flex flex-col items-center justify-center py-12 gap-4">
            <AlertTriangle size={24} className="text-red-400" />
            <p className="text-sm text-text-muted">Failed to load history</p>
            <button onClick={() => refetch()} className="flex items-center gap-2 text-xs font-bold text-primary hover:underline"><RefreshCw size={12} /> Retry</button>
        </div>
    );
    if (!data || data.length === 0) return (
        <div className="flex flex-col items-center justify-center py-12 gap-3">
            <History size={40} className="text-text-muted/30" />
            <p className="text-sm text-text-muted">No backtest results cached</p>
        </div>
    );

    return (
        <div className="overflow-x-auto custom-scrollbar">
            <table className="w-full text-xs">
                <thead>
                    <tr className="text-[10px] text-text-muted uppercase tracking-widest border-b border-border">
                        <th className="text-left py-3 px-3">Strategy</th>
                        <th className="text-left py-3 px-3">Symbols</th>
                        <th className="text-right py-3 px-3">Trades</th>
                        <th className="text-right py-3 px-3">P&L</th>
                        <th className="text-right py-3 px-3">Win Rate</th>
                        <th className="text-right py-3 px-3">Sharpe</th>
                    </tr>
                </thead>
                <tbody>
                    {data.map((r, i) => (
                        <motion.tr key={r.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.03 }}
                            className="border-b border-border/10 hover:bg-primary/[0.03] transition-colors">
                            <td className="py-2.5 px-3 font-black text-text-primary uppercase">{r.strategy}</td>
                            <td className="py-2.5 px-3 text-text-muted">{r.symbols?.join(', ')}</td>
                            <td className="py-2.5 px-3 text-right tabular-nums text-text-muted">{r.total_trades}</td>
                            <td className={`py-2.5 px-3 text-right font-black tabular-nums ${(r.total_pnl ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>₹{r.total_pnl?.toLocaleString()}</td>
                            <td className="py-2.5 px-3 text-right tabular-nums">{r.win_rate}%</td>
                            <td className={`py-2.5 px-3 text-right font-bold tabular-nums ${(r.sharpe_ratio ?? 0) > 1 ? 'text-emerald-400' : 'text-text-primary'}`}>{r.sharpe_ratio}</td>
                        </motion.tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
