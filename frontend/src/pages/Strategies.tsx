import { useState } from 'react';
import { motion } from 'framer-motion';
import { clsx } from 'clsx';
import { useStrategies, useStrategySignals, useToggleStrategy, useUpdateStrategyParams } from '@/services/queries/useStrategies';
import type { Strategy } from '@/types/strategy';
import { ToggleLeft, ToggleRight, Zap, SlidersHorizontal, ChevronRight, TrendingUp } from 'lucide-react';

// ── Params Editor Modal ──────────────────────────────────────────────────────
function ParamsModal({ strategy, onClose }: { strategy: Strategy; onClose: () => void }) {
    const [params, setParams] = useState({ ...strategy.params });
    const update = useUpdateStrategyParams();

    const save = () => {
        update.mutate({ name: strategy.name, params: params as Record<string, unknown> });
        onClose();
    };

    const paramDefs: Record<string, { min: number; max: number; step: number; label: string }> = {
        min_range_pct: { min: 0.1, max: 2.0, step: 0.05, label: 'Min Range %' },
        max_range_pct: { min: 0.5, max: 5.0, step: 0.1, label: 'Max Range %' },
        volume_multiplier: { min: 1.0, max: 3.0, step: 0.1, label: 'Vol Multiplier' },
        target_multiplier: { min: 1.0, max: 4.0, step: 0.1, label: 'TGT Multiplier' },
        deviation_threshold: { min: 0.1, max: 2.0, step: 0.05, label: 'VWAP Dev %' },
        rsi_period: { min: 5, max: 30, step: 1, label: 'RSI Period' },
        rsi_oversold: { min: 20, max: 45, step: 1, label: 'RSI Oversold' },
        rsi_overbought: { min: 55, max: 80, step: 1, label: 'RSI Overbought' },
        momentum_threshold: { min: 0.1, max: 1.0, step: 0.05, label: 'Mom Threshold' },
        volume_spike_multiplier: { min: 1.0, max: 4.0, step: 0.1, label: 'Vol Spike Mult' },
        max_hold_min: { min: 5, max: 120, step: 5, label: 'Max Hold (min)' },
        trailing_stop_pct: { min: 0.1, max: 1.5, step: 0.05, label: 'Trail Stop %' },
        lookback_period: { min: 3, max: 20, step: 1, label: 'Lookback Period' },
        orb_duration_min: { min: 5, max: 30, step: 5, label: 'ORB Duration' },
    };

    return (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4" onClick={onClose}>
            <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }}
                className="bg-surface border border-border rounded-xl w-full max-w-md p-6 shadow-2xl" onClick={e => e.stopPropagation()}>
                <h2 className="font-bold text-text-primary mb-1 uppercase tracking-tight">{strategy.display_name}</h2>
                <p className="text-[11px] font-bold text-text-muted mb-5 uppercase">Tuning Parameters</p>
                <div className="space-y-5 max-h-[400px] overflow-y-auto pr-2 custom-scrollbar">
                    {Object.entries(params).map(([key, val]) => {
                        if (typeof val === 'boolean') return (
                            <div key={key} className="flex items-center justify-between">
                                <label className="text-xs font-semibold text-text-secondary">{paramDefs[key]?.label ?? key}</label>
                                <button onClick={() => setParams(p => ({ ...p, [key]: !p[key] }))}
                                    className={clsx('relative inline-flex h-5 w-9 items-center rounded-full transition-colors', val ? 'bg-primary' : 'bg-surface-2')}>
                                    <span className={clsx('inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform', val ? 'translate-x-5' : 'translate-x-0.5')} />
                                </button>
                            </div>
                        );
                        const def = paramDefs[key];
                        if (!def) return null;
                        return (
                            <div key={key}>
                                <div className="flex justify-between text-[10px] font-black mb-1.5 uppercase tracking-wide">
                                    <span className="text-text-muted">{def.label}</span>
                                    <span className="text-primary font-mono">{Number(val).toFixed(2)}</span>
                                </div>
                                <input type="range" min={def.min} max={def.max} step={def.step} value={Number(val)}
                                    onChange={e => setParams(p => ({ ...p, [key]: parseFloat(e.target.value) }))}
                                    className="w-full h-1.5 rounded-full appearance-none bg-surface-2 accent-primary cursor-pointer" />
                                <div className="flex justify-between text-[9px] font-bold text-text-muted/50 mt-1">
                                    <span>{def.min}</span><span>{def.max}</span>
                                </div>
                            </div>
                        );
                    })}
                </div>
                <div className="flex gap-3 mt-8">
                    <button onClick={onClose} className="flex-1 py-2 rounded-lg border border-border text-text-secondary text-xs font-bold uppercase hover:bg-surface-2 transition-all">Cancel</button>
                    <button onClick={save} className="flex-1 py-2 rounded-lg bg-primary text-white text-xs font-black uppercase hover:opacity-90 transition-all shadow-lg shadow-primary/20">Apply Changes</button>
                </div>
            </motion.div>
        </div>
    );
}

// ── Strategy Card ─────────────────────────────────────────────────────────────
function StrategyCard({ strategy }: { strategy: Strategy }) {
    const [paramsOpen, setParamsOpen] = useState(false);
    const toggle = useToggleStrategy();
    const winRatePct = Math.round(strategy.stats.win_rate * 100);

    return (
        <>
            <div className="card hover:shadow-2xl transition-all duration-300 space-y-5 border-border/60">
                <div className="flex items-start justify-between">
                    <div>
                        <h3 className="font-bold text-text-primary uppercase tracking-tight">{strategy.display_name}</h3>
                        <p className="text-[10px] font-medium text-text-muted mt-0.5 leading-relaxed">{strategy.description}</p>
                    </div>
                    <div className="p-2 bg-surface-2 rounded-lg text-text-muted">
                        <Zap size={16} />
                    </div>
                </div>

                {/* Toggles */}
                <div className="grid grid-cols-2 gap-2">
                    {(['paper', 'live'] as const).map(mode => {
                        const enabled = mode === 'paper' ? strategy.paper_enabled : strategy.live_enabled;
                        return (
                            <button
                                key={mode}
                                onClick={() => toggle.mutate({ name: strategy.name, mode, enabled: !enabled })}
                                className={clsx(
                                    'flex flex-col items-center justify-center gap-1 p-3 rounded-xl border transition-all duration-200',
                                    enabled
                                        ? 'bg-primary/5 border-primary/30 text-primary'
                                        : 'bg-surface-2/40 border-border text-text-muted grayscale'
                                )}
                            >
                                <span className="text-[9px] font-black uppercase tracking-widest">{mode} DEPLOY</span>
                                <div className="flex items-center gap-1.5">
                                    {enabled ? <ToggleRight size={20} /> : <ToggleLeft size={20} />}
                                    <span className="text-[10px] font-bold">{enabled ? 'ACTIVE' : 'INACTIVE'}</span>
                                </div>
                            </button>
                        );
                    })}
                </div>

                {/* Stats */}
                <div className="pt-4 border-t border-border grid grid-cols-2 gap-4">
                    <div className="space-y-1">
                        <p className="text-[10px] font-black text-text-muted uppercase tracking-tighter">Win Accuracy</p>
                        <div className="flex items-center gap-2 mt-1">
                            <div className="flex-1 h-1.5 rounded-full bg-surface-2 overflow-hidden border border-border/30">
                                <div className="h-full rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.4)] transition-all duration-700" style={{ width: `${winRatePct}%` }} />
                            </div>
                            <span className="font-mono text-emerald-400 text-xs font-black">{winRatePct}%</span>
                        </div>
                    </div>
                    <div className="space-y-1 text-right">
                        <p className="text-[10px] font-black text-text-muted uppercase tracking-tighter">Performance</p>
                        <p className={clsx('font-mono font-black text-xs', strategy.stats.live_pnl >= 0 ? 'text-emerald-400' : 'text-red-400')}>
                            {strategy.stats.live_pnl >= 0 ? '+' : ''}₹{strategy.stats.live_pnl}
                        </p>
                    </div>
                </div>

                <div className="grid grid-cols-2 gap-4 text-[10px] font-bold uppercase text-text-secondary">
                    <div className="p-2 bg-surface-2/50 rounded-lg border border-border/50 text-center">
                        <span className="text-text-muted mr-1">T:</span> {strategy.stats.total_trades}
                    </div>
                    <div className="p-2 bg-surface-2/50 rounded-lg border border-border/50 text-center">
                        <span className="text-emerald-500 mr-1">W:</span> {strategy.stats.wins}
                        <span className="mx-1.5 text-border">|</span>
                        <span className="text-red-500 mr-1">L:</span> {strategy.stats.losses}
                    </div>
                </div>

                {/* Actions */}
                <div className="flex gap-2 pt-1">
                    <button onClick={() => setParamsOpen(true)}
                        className="flex-1 flex items-center justify-center gap-2 py-2 rounded-xl bg-surface border border-border text-[11px] font-bold uppercase text-text-primary hover:bg-surface-2 hover:border-text-muted transition-all shadow-sm">
                        <SlidersHorizontal size={13} /> Settings
                    </button>
                    <button className="flex-1 flex items-center justify-center gap-2 py-2 rounded-xl bg-surface border border-border text-[11px] font-bold uppercase text-text-primary hover:bg-surface-2 hover:border-text-muted transition-all shadow-sm">
                        <TrendingUp size={13} /> Backtest
                    </button>
                </div>
            </div>
            {paramsOpen && <ParamsModal strategy={strategy} onClose={() => setParamsOpen(false)} />}
        </>
    );
}

// ── Signal Feed ───────────────────────────────────────────────────────────────
function SignalFeed() {
    const { data: signals = [] } = useStrategySignals('orb');
    const { data: vwapSignals = [] } = useStrategySignals('vwap');
    const all = [...signals, ...vwapSignals].sort((a, b) => b.time.localeCompare(a.time));

    return (
        <div className="card h-full border-border/60">
            <div className="flex items-center gap-2 mb-6">
                <div className="p-1.5 bg-primary/10 rounded-lg">
                    <TrendingUp size={14} className="text-primary" />
                </div>
                <h2 className="text-xs font-black text-text-primary uppercase tracking-widest">Real-time Signals</h2>
                <div className="ml-auto flex items-center gap-2 px-2 py-1 bg-emerald-500/10 border border-emerald-500/20 rounded-full">
                    <div className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                    <span className="text-[9px] font-bold text-emerald-400 uppercase">Live</span>
                </div>
            </div>
            <div className="space-y-3 max-h-[700px] overflow-y-auto pr-1 custom-scrollbar">
                {all.map((s, i) => (
                    <motion.div key={s.id} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}
                        className="p-3 rounded-xl bg-surface-2 border border-border/60 hover:border-primary/40 transition-colors">
                        <div className="flex items-center justify-between mb-2">
                            <span className="text-[10px] font-black text-text-muted font-mono">{s.time}</span>
                            <span className={clsx('px-2 py-0.5 rounded text-[9px] font-black uppercase tracking-widest',
                                s.action === 'BUY' ? 'bg-emerald-500/15 text-emerald-400' : 'bg-red-500/15 text-red-400')}>
                                {s.action}
                            </span>
                        </div>
                        <div className="flex items-center justify-between mb-2">
                            <span className="font-mono font-black text-text-primary text-sm tracking-tight">{s.symbol}</span>
                            <span className="font-mono text-xs font-bold text-primary">{(s.confidence * 100).toFixed(0)}% CONF</span>
                        </div>
                        <p className="text-[11px] text-text-secondary leading-normal mb-2 italic">"{s.reason}"</p>

                        {(s.stop_loss || s.target) && (
                            <div className="flex gap-4 pt-2 mt-2 border-t border-border/40 font-mono text-[10px] font-bold">
                                {s.stop_loss && <span className="text-red-400/80">SL: ₹{s.stop_loss.toLocaleString()}</span>}
                                {s.target && <span className="text-emerald-400/80">TG: ₹{s.target.toLocaleString()}</span>}
                            </div>
                        )}
                    </motion.div>
                ))}
                {all.length === 0 && (
                    <div className="flex flex-col items-center justify-center py-20 opacity-20">
                        <Zap size={30} className="mb-2" />
                        <p className="text-[10px] font-bold uppercase tracking-widest">Scanning Markets...</p>
                    </div>
                )}
            </div>
        </div>
    );
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function Strategies() {
    const { data: strategies = [] } = useStrategies();
    return (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }} className="space-y-6">
            <div className="flex items-center justify-between px-1">
                <h1 className="text-xl font-black text-text-primary uppercase tracking-tight">Strategy Center</h1>
                <span className="text-[10px] font-bold text-text-muted uppercase tracking-widest">{strategies.length} Systems Active</span>
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
                <div className="xl:col-span-2 grid grid-cols-1 md:grid-cols-2 gap-5">
                    {strategies.map(s => <StrategyCard key={s.name} strategy={s} />)}
                    {/* Add placeholder card */}
                    <div className="border-2 border-dashed border-border rounded-2xl flex flex-col items-center justify-center p-8 opacity-40 hover:opacity-100 transition-opacity cursor-pointer group">
                        <div className="w-12 h-12 rounded-full border-2 border-dashed border-border flex items-center justify-center mb-3 group-hover:border-primary transition-colors">
                            <Zap size={20} className="group-hover:text-primary transition-colors" />
                        </div>
                        <p className="text-xs font-black uppercase tracking-widest">Add New Protocol</p>
                    </div>
                </div>
                <div className="h-full">
                    <SignalFeed />
                </div>
            </div>
        </motion.div>
    );
}
