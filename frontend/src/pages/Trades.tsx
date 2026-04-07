import { useState, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    useReactTable, getCoreRowModel, getSortedRowModel, getFilteredRowModel,
    flexRender, type ColumnDef, type SortingState,
} from '@tanstack/react-table';
import { clsx } from 'clsx';
import { useTrades } from '@/services/queries/useTrades';
import type { Trade, TradeMode, TradeStatus, StrategyName } from '@/types/trade';
import { format, parseISO } from 'date-fns';
import { ChevronUp, ChevronDown, Download, Filter, X, List } from 'lucide-react';
import CurrencyDisplay from '@/components/shared/CurrencyDisplay';

// ── Trade Detail Modal ────────────────────────────────────────────────────────
function TradeModal({ trade, onClose }: { trade: Trade; onClose: () => void }) {
    const isPos = (trade.pnl ?? 0) >= 0;
    const verdictColor = { GOOD: 'text-emerald-400', BAD: 'text-red-400', NEUTRAL: 'text-amber-400' };

    return (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4" onClick={onClose}>
            <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.95 }}
                className="bg-surface border border-border rounded-xl w-full max-w-lg p-6 shadow-2xl" onClick={e => e.stopPropagation()}>
                {/* Header */}
                <div className="flex items-start justify-between mb-4">
                    <div>
                        <h2 className="font-bold text-text-primary text-lg">{trade.symbol}</h2>
                        <div className="flex items-center gap-2 mt-1">
                            <span className="badge bg-primary/15 text-primary">{trade.strategy.toUpperCase()}</span>
                            <span className={clsx('badge', trade.mode === 'paper' ? 'bg-blue-500/15 text-blue-400' : 'bg-emerald-500/15 text-emerald-400')}>
                                {trade.mode.toUpperCase()}
                            </span>
                            <span className="text-[10px] text-text-muted font-bold tracking-wider">
                                {trade.entry_time ? format(parseISO(trade.entry_time), 'dd MMM yyyy') : ''}
                            </span>
                        </div>
                    </div>
                    <button onClick={onClose} className="text-text-muted hover:text-text-primary transition-colors">
                        <X size={18} />
                    </button>
                </div>

                {/* Trade Stats */}
                <div className="grid grid-cols-2 gap-3 mb-4">
                    {[
                        ['Entry', trade.entry_time ? `${format(parseISO(trade.entry_time), 'HH:mm')} IST` : '—'],
                        ['Exit', trade.exit_price ? (trade.exit_time ? `${format(parseISO(trade.exit_time), 'HH:mm')} IST` : '—') : 'OPEN'],
                        ['Quantity', `${trade.quantity} shares`],
                        ['Status', trade.status],
                    ].map(([k, v]) => (
                        <div key={k} className="bg-surface-2 rounded-lg p-2.5 border border-border/50">
                            <p className="text-[10px] uppercase font-bold text-text-muted tracking-tight">{k}</p>
                            <p className="font-mono text-xs text-text-primary mt-0.5">{v}</p>
                        </div>
                    ))}
                </div>

                {/* P&L Bar */}
                <div className={clsx('rounded-xl p-4 mb-4 border', isPos ? 'border-emerald-500/30 bg-emerald-500/5' : 'border-red-500/30 bg-red-500/5')}>
                    <div className="flex items-end justify-between">
                        <div>
                            <p className="text-[10px] font-bold text-text-muted uppercase">P&L</p>
                            <p className={clsx('font-mono font-bold text-2xl', isPos ? 'text-emerald-400' : 'text-red-400')}>
                                <CurrencyDisplay value={trade.pnl ?? 0} />
                            </p>
                        </div>
                        <div className="text-right">
                            <p className="text-[10px] font-bold text-text-muted uppercase">Return %</p>
                            <p className={clsx('font-mono font-bold text-base', isPos ? 'text-emerald-400' : 'text-red-400')}>
                                {(trade.pnl_pct ?? 0) >= 0 ? '+' : ''}{(trade.pnl_pct ?? 0).toFixed(2)}%
                            </p>
                        </div>
                    </div>
                </div>

                {/* Signal */}
                {trade.signal_reason && (
                    <div className="mb-4">
                        <p className="text-[10px] font-bold text-text-muted uppercase mb-1">Entry Reason</p>
                        <p className="text-xs text-text-secondary bg-surface-2 rounded-lg p-3 border border-border/30 italic">
                            "{trade.signal_reason}"
                        </p>
                    </div>
                )}

                {/* AI Review */}
                {trade.llm_review && (
                    <div className="border border-border/60 bg-surface-2/40 rounded-xl p-4 text-xs">
                        <p className="text-[10px] font-black text-text-muted uppercase mb-3 flex items-center gap-2">
                            🤖 LLM Review Insight
                        </p>
                        <div className="space-y-3">
                            <div>
                                <span className={clsx('px-2 py-0.5 rounded-full font-bold uppercase text-[9px]', verdictColor[trade.llm_review.verdict])}>
                                    Verdict: {trade.llm_review.verdict}
                                </span>
                            </div>
                            {trade.llm_review.what_worked && (
                                <div>
                                    <p className="text-text-secondary font-medium mb-0.5">What Worked:</p>
                                    <p className="text-text-muted leading-relaxed">{trade.llm_review.what_worked}</p>
                                </div>
                            )}
                            {trade.llm_review.improvement && (
                                <div>
                                    <p className="text-text-secondary font-medium mb-0.5">To Improve:</p>
                                    <p className="text-text-muted leading-relaxed">{trade.llm_review.improvement}</p>
                                </div>
                            )}
                        </div>
                    </div>
                )}
            </motion.div>
        </div>
    );
}

// ── Trades Page ───────────────────────────────────────────────────────────────
const STATUS_COLORS: Record<TradeStatus, string> = {
    OPEN: 'bg-blue-500/15 text-blue-400',
    CLOSED: 'bg-emerald-500/15 text-emerald-400',
    SL_HIT: 'bg-red-500/15 text-red-400',
    TARGET_HIT: 'bg-purple-500/15 text-purple-400',
    CANCELLED: 'bg-surface-2 text-text-muted',
};

export default function Trades() {
    const [mode, setMode] = useState<'all' | TradeMode>('all');
    const [strategy, setStrategy] = useState<'all' | StrategyName>('all');
    const [status, setStatus] = useState<'all' | TradeStatus>('all');
    const [symbol, setSymbol] = useState('');
    const [sorting, setSorting] = useState<SortingState>([]);
    const [selectedTrade, setSelectedTrade] = useState<Trade | null>(null);

    const filters = { mode: mode as TradeMode | 'all', strategy: strategy as StrategyName | 'all', status: status as TradeStatus | 'all', symbol };
    const { data } = useTrades(filters);
    const trades = data?.items ?? [];

    const columns = useMemo<ColumnDef<Trade>[]>(() => [
        {
            header: 'Date / Time',
            accessorKey: 'entry_time',
            cell: i => <span className="text-[11px] font-mono text-text-secondary tracking-tight">{i.getValue<string>() ? format(parseISO(i.getValue<string>()), 'dd MMM HH:mm') : '—'}</span>,
        },
        {
            header: 'Mode',
            accessorKey: 'mode',
            cell: i => <span className={clsx('badge text-[9px]', i.getValue() === 'paper' ? 'bg-blue-500/15 text-blue-400' : 'bg-emerald-500/15 text-emerald-400')}>{(i.getValue() as string).toUpperCase()}</span>,
        },
        { header: 'Symbol', accessorKey: 'symbol', cell: i => <span className="font-mono font-bold text-text-primary text-xs">{i.getValue<string>()}</span> },
        { header: 'Strategy', accessorKey: 'strategy', cell: i => <span className="text-[10px] uppercase text-text-muted font-bold tracking-tighter">{i.getValue<string>()}</span> },
        {
            header: 'Side',
            accessorKey: 'side',
            cell: i => <span className={clsx('badge text-[10px]', i.getValue() === 'BUY' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-red-500/20 text-red-400')}>{i.getValue<string>()}</span>,
        },
        {
            header: 'Entry',
            accessorKey: 'entry_price',
            cell: i => <span className="font-mono text-[11px] text-text-secondary">₹{i.getValue<number>().toLocaleString('en-IN')}</span>
        },
        {
            header: 'Status',
            accessorKey: 'status',
            cell: i => <span className={clsx('badge text-[9px] font-black', STATUS_COLORS[i.getValue<TradeStatus>()])}>{i.getValue<string>().replace('_', ' ')}</span>
        },
        {
            header: 'P&L %',
            accessorKey: 'pnl_pct',
            cell: i => {
                const v = i.getValue<number>();
                return <span className={clsx('font-mono font-bold text-xs', v >= 0 ? 'text-emerald-400' : 'text-red-400')}>{v >= 0 ? '+' : ''}{v?.toFixed(2)}%</span>;
            },
        },
        {
            header: 'P&L',
            accessorKey: 'pnl',
            cell: i => {
                const v = i.getValue<number>();
                return <span className={clsx('font-mono font-black text-xs px-2 py-1 rounded', v >= 0 ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400')}>{v >= 0 ? '+' : ''}₹{v?.toFixed(1)}</span>;
            },
        },
    ], []);

    const table = useReactTable({
        data: trades,
        columns,
        state: { sorting },
        onSortingChange: setSorting,
        getCoreRowModel: getCoreRowModel(),
        getSortedRowModel: getSortedRowModel(),
        getFilteredRowModel: getFilteredRowModel(),
    });

    const exportCSV = () => {
        const rows = trades;
        const headers = ['id', 'mode', 'symbol', 'strategy', 'side', 'quantity', 'entry_price', 'exit_price', 'pnl', 'pnl_pct', 'status', 'entry_time'];
        const csv = [headers.join(','), ...rows.map((r: Trade) => headers.map(h => ((r as unknown) as Record<string, unknown>)[h] ?? '').join(','))].join('\n');
        const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv])); a.download = 'trades.csv'; a.click();
    };

    const filterSelect = (label: string, val: string, setVal: (v: string) => void, opts: string[]) => (
        <select value={val} onChange={e => setVal(e.target.value)}
            className="text-[11px] font-bold uppercase bg-surface border border-border text-text-secondary rounded-lg px-3 py-1.5 outline-none focus:border-primary/50 cursor-pointer hover:bg-surface-2 transition-colors">
            {opts.map(o => <option key={o} value={o.toLowerCase().replace(' ', '_')}>{o}</option>)}
        </select>
    );

    return (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }} className="space-y-4">
            {/* Filter bar */}
            <div className="flex flex-wrap items-center gap-2 px-1">
                <Filter size={14} className="text-text-muted" />
                {filterSelect('Mode', mode, v => setMode(v as 'all' | TradeMode), ['All', 'Paper', 'Live'])}
                {filterSelect('Strategy', strategy, v => setStrategy(v as 'all' | StrategyName), ['All', 'ORB', 'VWAP', 'Momentum'])}
                {filterSelect('Status', status, v => setStatus(v as 'all' | TradeStatus), ['All', 'Open', 'Closed', 'SL_HIT', 'Target_HIT'])}
                <input placeholder="SYMBOL…" value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())}
                    className="text-[11px] font-bold uppercase bg-surface border border-border text-text-primary placeholder:text-text-muted rounded-lg px-3 py-1.5 outline-none focus:border-primary/50 w-32 shadow-sm" />

                <div className="flex-1" />

                <span className="text-[10px] font-black text-text-muted uppercase tracking-widest">{trades.length} Records</span>
                <button onClick={exportCSV}
                    className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-surface border border-border text-text-primary text-[11px] font-bold uppercase hover:bg-surface-2 transition-all shadow-sm active:scale-95">
                    <Download size={12} className="text-primary" /> Export
                </button>
            </div>

            {/* Table */}
            <div className="card p-0 overflow-hidden shadow-xl border-border/60">
                <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                        <thead>
                            {table.getHeaderGroups().map(hg => (
                                <tr key={hg.id} className="border-b border-border bg-surface-2/30">
                                    {hg.headers.map(h => (
                                        <th key={h.id} onClick={h.column.getToggleSortingHandler()}
                                            className={clsx('px-4 py-3 text-left text-[10px] uppercase tracking-wider font-bold text-text-muted', h.column.getCanSort() && 'cursor-pointer hover:text-text-secondary select-none')}>
                                            <span className="flex items-center gap-1">
                                                {flexRender(h.column.columnDef.header, h.getContext())}
                                                {h.column.getIsSorted() === 'asc' && <ChevronUp size={10} className="text-primary" />}
                                                {h.column.getIsSorted() === 'desc' && <ChevronDown size={10} className="text-primary" />}
                                            </span>
                                        </th>
                                    ))}
                                </tr>
                            ))}
                        </thead>
                        <tbody className="divide-y divide-border/40">
                            {table.getRowModel().rows.map((row) => (
                                <tr key={row.id} onClick={() => setSelectedTrade(row.original)}
                                    className="cursor-pointer hover:bg-primary/[0.03] transition-colors group">
                                    {row.getVisibleCells().map(cell => (
                                        <td key={cell.id} className="px-4 py-3 leading-none">{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                                    ))}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    {trades.length === 0 && (
                        <div className="flex flex-col items-center justify-center py-20 bg-surface/30">
                            <List size={40} className="text-text-muted/20 mb-3" />
                            <p className="text-text-muted text-xs font-bold uppercase tracking-widest">No matching activities found</p>
                        </div>
                    )}
                </div>
            </div>

            {/* Detail Modal */}
            <AnimatePresence>
                {selectedTrade && <TradeModal trade={selectedTrade} onClose={() => setSelectedTrade(null)} />}
            </AnimatePresence>
        </motion.div>
    );
}
