import { motion } from 'framer-motion';
import { useGoal, useGoalProjection } from '@/services/queries/useGoals';
import CurrencyDisplay from '@/components/shared/CurrencyDisplay';
import {
    AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
    ResponsiveContainer, ReferenceLine
} from 'recharts';
import { Target, TrendingUp, Calendar, DollarSign, Flag, Zap } from 'lucide-react';
import { useAppStore } from '@/store/useAppStore';

// ── SVG Circular Progress ────────────────────────────────────────────────────
function GoalMeter({ pct, paperPct, label }: { pct: number; paperPct: number; label: string }) {
    const r = 90, cx = 110, cy = 110, stroke = 12;
    const circ = 2 * Math.PI * r;
    const fill = (v: number) => circ * (1 - Math.min(v / 100, 1));

    return (
        <div className="flex flex-col items-center">
            <svg width={220} height={220} viewBox="0 0 220 220" className="drop-shadow-2xl">
                {/* Track */}
                <circle cx={cx} cy={cy} r={r} fill="none" stroke="var(--surface-2)" strokeWidth={stroke} />

                {/* Paper ring (outer, subtle) */}
                <circle cx={cx} cy={cy} r={r} fill="none" stroke="var(--primary)" strokeWidth={stroke}
                    strokeDasharray={circ} strokeDashoffset={circ * (1 - Math.min(paperPct / 100, 1))}
                    strokeLinecap="round" transform={`rotate(-90 ${cx} ${cy})`}
                    style={{ transition: 'stroke-dashoffset 2s ease-out', opacity: 0.2 }} />

                {/* Live ring (main) */}
                <circle cx={cx} cy={cy} r={r} fill="none" stroke="var(--color-profit)" strokeWidth={stroke}
                    strokeDasharray={circ} strokeDashoffset={fill(pct)}
                    strokeLinecap="round" transform={`rotate(-90 ${cx} ${cy})`}
                    style={{ transition: 'stroke-dashoffset 1.5s ease-out' }} />

                {/* Minor inner track */}
                <circle cx={cx} cy={cy} r={r - 16} fill="none" stroke="var(--border)" strokeWidth={1} strokeDasharray="4 4" />

                {/* Center text */}
                <text x={cx} y={cy - 10} textAnchor="middle" fill="var(--text-primary)" fontSize="28" fontWeight="900" fontFamily="JetBrains Mono">
                    {pct.toFixed(2)}%
                </text>
                <text x={cx} y={cy + 12} textAnchor="middle" fill="var(--text-muted)" fontSize="10" fontWeight="bold" className="uppercase tracking-widest">
                    of ₹10 Crore
                </text>
                <text x={cx} y={cy + 28} textAnchor="middle" fill="var(--primary)" fontSize="9" fontWeight="black" className="uppercase opacity-70">
                    Target Bound
                </text>
            </svg>
            <div className="flex gap-6 text-[10px] font-black uppercase tracking-widest mt-6">
                <span className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-sm bg-[var(--color-profit)] shadow-[0_0_8px_var(--color-profit)]" />
                    Live Equity
                </span>
                <span className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-sm bg-primary opacity-40" />
                    Paper Path
                </span>
            </div>
        </div>
    );
}

// ── Milestone Timeline ────────────────────────────────────────────────────────
function MilestoneTimeline({ milestones }: { milestones: Array<{ amount: number; label: string; achieved: boolean; achieved_date?: string }> }) {
    return (
        <div className="overflow-x-auto pb-6 pt-4 custom-scrollbar">
            <div className="flex items-center gap-0 min-w-max px-4">
                {milestones.map((m, i) => (
                    <div key={m.amount} className="flex items-center">
                        <div className="flex flex-col items-center gap-2 group">
                            <motion.div
                                whileHover={{ scale: 1.1 }}
                                className={`w-10 h-10 rounded-2xl rotate-3 flex items-center justify-center transition-all shadow-md ${m.achieved
                                        ? 'bg-emerald-500 text-white shadow-emerald-500/20'
                                        : 'bg-surface-2 border border-border text-text-muted opacity-60'
                                    }`}>
                                {m.achieved ? <Flag size={16} className="-rotate-3" /> : <span className="text-xs font-black -rotate-3">{i + 1}</span>}
                            </motion.div>
                            <div className="flex flex-col items-center">
                                <span className={`text-[10px] font-black uppercase tracking-tighter ${m.achieved ? 'text-text-primary' : 'text-text-muted'}`}>
                                    {m.label}
                                </span>
                                {m.achieved_date && <span className="text-[9px] font-bold text-emerald-500/70">{m.achieved_date}</span>}
                            </div>
                        </div>
                        {i < milestones.length - 1 && (
                            <div className={`w-16 h-[2px] mx-1 rounded-full ${m.achieved ? 'bg-emerald-500/40' : 'bg-border/40'}`} />
                        )}
                    </div>
                ))}
            </div>
        </div>
    );
}

// ── Projection Chart ──────────────────────────────────────────────────────────
function ProjectionChart({ data }: { data: Array<{ month: number; date: string; conservative: number; target: number; optimistic: number }> }) {
    const themeMode = useAppStore(s => s.themeMode);
    const isDark = themeMode === 'dark';

    const gridColor = isDark ? 'rgba(51, 65, 85, 0.4)' : 'rgba(226, 232, 240, 0.8)';
    const textColor = isDark ? '#475569' : '#64748B';
    const tooltipBg = isDark ? '#1E293B' : '#FFFFFF';
    const tooltipBorder = isDark ? '#334155' : '#E2E8F0';

    const milestoneAmounts = [100000, 1000000, 10000000, 100000000];
    const fmt = (v: number) => {
        if (v >= 10000000) return `₹${(v / 10000000).toFixed(1)}Cr`;
        if (v >= 100000) return `₹${(v / 100000).toFixed(0)}L`;
        return `₹${(v / 1000).toFixed(0)}K`;
    };
    const subset = data.filter((_, i) => i % 6 === 0);

    return (
        <div className="w-full h-[320px]">
            <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={subset} margin={{ top: 10, right: 10, left: 10, bottom: 0 }}>
                    <defs>
                        <linearGradient id="conservGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#F59E0B" stopOpacity={0.15} /><stop offset="95%" stopColor="#F59E0B" stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="targetGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.2} /><stop offset="95%" stopColor="#3B82F6" stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="optimGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#10B981" stopOpacity={0.15} /><stop offset="95%" stopColor="#10B981" stopOpacity={0} />
                        </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                    <XAxis
                        dataKey="date"
                        tick={{ fill: textColor, fontSize: 10, fontWeight: 700 }}
                        axisLine={false}
                        tickLine={false}
                    />
                    <YAxis
                        tick={{ fill: textColor, fontSize: 10, fontWeight: 700 }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={fmt}
                        scale="log"
                        domain={['auto', 'auto']}
                    />
                    <Tooltip
                        contentStyle={{
                            background: tooltipBg,
                            border: `1px solid ${tooltipBorder}`,
                            borderRadius: 12,
                            fontSize: 11,
                            boxShadow: '0 10px 15px -3px rgba(0,0,0,0.1)',
                            color: isDark ? '#F1F5F9' : '#0F172A'
                        }}
                        labelStyle={{ color: isDark ? '#94A3B8' : '#475569', fontWeight: 800, marginBottom: 4 }}
                        formatter={(v) => [fmt(Number(v)), '']}
                    />
                    <Legend
                        verticalAlign="top"
                        align="right"
                        iconType="circle"
                        wrapperStyle={{ fontSize: 10, fontWeight: 900, textTransform: 'uppercase', letterSpacing: '0.05em', paddingBottom: 20 }}
                    />
                    {milestoneAmounts.map(a => (
                        <ReferenceLine
                            key={a}
                            y={a}
                            stroke={isDark ? 'rgba(51, 65, 85, 0.5)' : 'rgba(203, 213, 225, 0.8)'}
                            strokeDasharray="4 4"
                            label={{ value: fmt(a), fill: textColor, fontSize: 9, fontWeight: 600, position: 'insideBottomRight' }}
                        />
                    ))}
                    <ReferenceLine
                        y={100000000}
                        stroke="#EF4444"
                        strokeWidth={2}
                        strokeDasharray="8 4"
                        label={{ value: '₹10Cr Goal', fill: '#EF4444', fontSize: 10, fontWeight: 900, position: 'insideTopRight' }}
                    />
                    <Area type="monotone" dataKey="conservative" name="Low (4% PM)" stroke="#F59E0B" strokeWidth={2} fill="url(#conservGrad)" dot={false} />
                    <Area type="monotone" dataKey="target" name="Base (6% PM)" stroke="#3B82F6" strokeWidth={3} fill="url(#targetGrad)" dot={false} />
                    <Area type="monotone" dataKey="optimistic" name="High (8% PM)" stroke="#10B981" strokeWidth={2} fill="url(#optimGrad)" dot={false} />
                </AreaChart>
            </ResponsiveContainer>
        </div>
    );
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function GoalTracker() {
    const { data } = useGoal();
    const { data: projections = [] } = useGoalProjection(0.15);

    const goal = data?.goal;
    const milestones = data?.milestones ?? [];

    if (!goal) return (
        <div className="flex flex-col gap-5">
            <div className="skeleton h-64 w-full" />
            <div className="grid grid-cols-4 gap-4">
                <div className="skeleton h-20" /><div className="skeleton h-20" /><div className="skeleton h-20" /><div className="skeleton h-20" />
            </div>
        </div>
    );

    const stats = [
        { icon: Calendar, label: 'Market Tenure', value: `${goal.days_trading} Days` },
        { icon: TrendingUp, label: 'Efficiency', value: `${goal.daily_avg_return.toFixed(2)}% Avg` },
        { icon: Target, label: 'ETA Target', value: goal.projected_completion_date || 'Q4 2032' },
        { icon: DollarSign, label: 'Capital Inject', value: `₹${(goal.monthly_topup / 1000).toFixed(0)}k/mo` },
    ];

    return (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }} className="space-y-6">
            <div className="flex items-center justify-between px-1">
                <h1 className="text-xl font-black text-text-primary uppercase tracking-tight flex items-center gap-2">
                    <Target size={24} className="text-primary" />
                    Wealth Trajectory
                </h1>
                <span className="text-[10px] font-black text-text-muted uppercase tracking-widest">Retirement Protocol</span>
            </div>

            {/* Hero */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <div className="card text-center flex flex-col items-center justify-center p-8 border-border/60 shadow-xl overflow-hidden relative">
                    <div className="absolute top-0 left-0 w-full h-1 bg-gradient-to-r from-primary to-emerald-500" />
                    <p className="text-text-muted text-[10px] font-black uppercase tracking-widest mb-4">Cumulative Destination</p>
                    <h2 className="font-mono text-4xl font-black text-text-primary mb-2 flex items-center justify-center gap-2">
                        <CurrencyDisplay value={goal.live_capital} compact />
                        <span className="text-border text-2xl">/</span>
                        <span className="opacity-40">₹10Cr</span>
                    </h2>
                    <div className="mt-4">
                        <GoalMeter
                            pct={goal.live_progress_pct}
                            paperPct={goal.paper_progress_pct}
                            label={`${goal.live_progress_pct.toFixed(2)}% Physical Progress`}
                        />
                    </div>
                </div>

                <div className="lg:col-span-2 flex flex-col gap-6">
                    {/* Stats row */}
                    <div className="grid grid-cols-2 gap-4">
                        {stats.map(s => (
                            <div key={s.label} className="card bg-surface hover:bg-surface-2 transition-colors border-border/50">
                                <div className="flex items-center gap-3">
                                    <div className="p-2 bg-primary/10 rounded-xl text-primary">
                                        <s.icon size={18} />
                                    </div>
                                    <div>
                                        <p className="text-[10px] font-black text-text-muted uppercase tracking-tighter">{s.label}</p>
                                        <p className="font-mono font-black text-sm text-text-primary mt-0.5">{s.value}</p>
                                    </div>
                                </div>
                            </div>
                        ))}
                    </div>

                    {/* Milestone timeline */}
                    <div className="card flex-1 border-border/60">
                        <h2 className="text-xs font-black text-text-primary uppercase tracking-widest mb-6 flex items-center gap-2">
                            <Zap size={14} className="text-amber-400" />
                            Milestone Velocity
                        </h2>
                        <MilestoneTimeline milestones={milestones} />
                    </div>
                </div>
            </div>

            {/* Projection chart */}
            <div className="card border-border/60 shadow-lg">
                <div className="flex items-center justify-between mb-8">
                    <h2 className="text-xs font-black text-text-primary uppercase tracking-widest flex items-center gap-2">
                        <TrendingUp size={14} className="text-emerald-500" />
                        Logarithmic Capital Projection (5 Year Plan)
                    </h2>
                    <span className="text-[10px] font-bold text-text-muted italic px-2 py-1 bg-surface-2 rounded border border-border">Based on 0.15% Daily Efficiency</span>
                </div>
                <ProjectionChart data={projections} />
            </div>
        </motion.div>
    );
}
