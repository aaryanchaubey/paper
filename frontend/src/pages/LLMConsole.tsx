import { useState } from 'react';
import { motion } from 'framer-motion';
import { clsx } from 'clsx';
import { useDailyBriefing, useLLMUsage, useTradeReviews, useAnalyzeSentiment } from '@/services/queries/useLLM';
import { TrendingUp, TrendingDown, Minus, Loader2, Sparkles, BarChart2, Search, BrainCircuit } from 'lucide-react';
import type { Trade } from '@/types/trade';
import type { DailyBriefing } from '@/types/websocket';
import { format, parseISO } from 'date-fns';

const MoodIcon = ({ mood }: { mood: DailyBriefing['mood'] }) => {
    if (mood === 'Bullish') return <TrendingUp size={18} className="text-emerald-400" />;
    if (mood === 'Bearish') return <TrendingDown size={18} className="text-red-400" />;
    return <Minus size={18} className="text-amber-400" />;
};

export default function LLMConsole() {
    const { data: briefing } = useDailyBriefing();
    const { data: usage } = useLLMUsage();
    const { data: reviews = [] } = useTradeReviews();
    const sentiment = useAnalyzeSentiment();

    const [symbol, setSymbol] = useState('');
    const [sentResult, setSentResult] = useState<{ symbol: string; sentiment: string; confidence: number; key_factors: string[] } | null>(null);

    const analyze = async () => {
        if (!symbol.trim()) return;
        const res = await sentiment.mutateAsync({ symbol: symbol.toUpperCase(), news: [] });
        setSentResult(res as { symbol: string; sentiment: string; confidence: number; key_factors: string[] });
    };

    const verdictColor: Record<string, string> = { GOOD: 'text-emerald-400', BAD: 'text-red-400', NEUTRAL: 'text-amber-400' };

    return (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }} className="space-y-6">
            <div className="flex items-center justify-between px-1">
                <h1 className="text-xl font-black text-text-primary uppercase tracking-tight flex items-center gap-2">
                    <BrainCircuit size={24} className="text-primary" />
                    Intelligence Hub
                </h1>
                <div className="flex items-center gap-2 px-3 py-1 bg-surface-2 rounded-full border border-border">
                    <div className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse shadow-[0_0_8px_var(--primary)]" />
                    <span className="text-[10px] font-black text-text-muted uppercase tracking-widest">Neural Link Active</span>
                </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Daily Briefing */}
                <div className="card flex flex-col h-full border-border/60">
                    <div className="flex items-center justify-between mb-6">
                        <h2 className="text-xs font-black text-text-primary uppercase tracking-widest flex items-center gap-2">
                            <Sparkles size={14} className="text-primary" />
                            Market Intel — {briefing?.date ?? '—'}
                        </h2>
                        <div className="flex items-center gap-2 px-3 py-1.5 bg-surface-2 rounded-xl border border-border">
                            {briefing && <MoodIcon mood={briefing.mood} />}
                            <span className={clsx('text-[11px] font-black uppercase tracking-wider',
                                briefing?.mood === 'Bullish' ? 'text-emerald-400' :
                                    briefing?.mood === 'Bearish' ? 'text-red-400' : 'text-amber-400')}>
                                {briefing?.mood ?? '—'}
                            </span>
                        </div>
                    </div>
                    {briefing && (
                        <div className="space-y-4 flex-1">
                            <div className="grid grid-cols-2 gap-3">
                                <div className="p-3 bg-surface-2/50 rounded-xl border border-border/40">
                                    <p className="text-[9px] font-black text-text-muted uppercase mb-1">Target Range</p>
                                    <p className="font-mono text-xs text-text-primary">{briefing.expected_range_low.toLocaleString()} – {briefing.expected_range_high.toLocaleString()}</p>
                                </div>
                                <div className="p-3 bg-emerald-500/5 rounded-xl border border-emerald-500/10">
                                    <p className="text-[9px] font-black text-emerald-500/60 uppercase mb-1">Key Support</p>
                                    <p className="font-mono text-xs text-emerald-400">{briefing.support_level.toLocaleString()}</p>
                                </div>
                            </div>

                            <div className="p-4 bg-surface-2 rounded-2xl border border-border/60">
                                <p className="text-[10px] font-black text-text-muted uppercase mb-3 px-1">Sectors to Watch</p>
                                <div className="flex flex-wrap gap-2">
                                    {briefing.sectors_to_watch.map((s: string) => (
                                        <span key={s} className="px-2.5 py-1 bg-primary/10 text-primary border border-primary/20 rounded-lg text-[10px] font-bold uppercase">{s}</span>
                                    ))}
                                </div>
                            </div>

                            <div className="p-4 bg-surface-2 rounded-2xl border border-border/60">
                                <p className="text-[10px] font-black text-text-muted uppercase mb-3 px-1">Focus Equities</p>
                                <div className="flex flex-wrap gap-2">
                                    {briefing.stocks_to_watch.map((s: string) => (
                                        <span key={s} className="px-2.5 py-1 bg-purple-500/10 text-purple-400 border border-purple-500/20 rounded-lg text-[10px] font-bold uppercase font-mono">{s}</span>
                                    ))}
                                </div>
                            </div>

                            <div className="pt-4 border-t border-border mt-auto">
                                <p className="text-text-secondary text-[11px] leading-relaxed italic font-medium">"{briefing.summary}"</p>
                            </div>
                        </div>
                    )}
                </div>

                {/* Sentiment & Usage */}
                <div className="space-y-6">
                    {/* Sentiment Analysis */}
                    <div className="card bg-gradient-to-br from-surface to-surface-2 border-border/60 shadow-xl">
                        <h2 className="text-xs font-black text-text-primary uppercase tracking-widest mb-4 flex items-center gap-2">
                            <Search size={14} className="text-primary" />
                            Instant Sentiment Scan
                        </h2>
                        <div className="flex gap-2 mb-4">
                            <input value={symbol} onChange={e => setSymbol(e.target.value)}
                                placeholder="SYMBOL (e.g. RELIANCE)" onKeyDown={e => e.key === 'Enter' && analyze()}
                                className="flex-1 bg-surface-2 border border-border text-text-primary placeholder:text-text-muted rounded-xl px-4 py-2.5 text-xs font-bold uppercase outline-none focus:border-primary/50 transition-all font-mono" />
                            <button onClick={analyze} disabled={sentiment.isPending || !symbol.trim()}
                                className="flex items-center gap-2 px-4 py-2 bg-primary text-white rounded-xl text-[11px] font-black uppercase hover:opacity-90 disabled:opacity-50 transition-all shadow-lg shadow-primary/20">
                                {sentiment.isPending ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}
                                Scan
                            </button>
                        </div>
                        {sentResult && (
                            <motion.div initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} className="p-4 bg-surface/50 rounded-2xl border border-border/40 space-y-4">
                                <div className="flex items-center justify-between">
                                    <div className="flex items-center gap-3">
                                        <span className="font-mono font-black text-text-primary text-sm tracking-tighter">{sentResult.symbol}</span>
                                        <span className={clsx('px-2 py-0.5 rounded-full font-black text-[9px] uppercase tracking-tighter', sentResult.sentiment === 'Bullish' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400')}>
                                            {sentResult.sentiment}
                                        </span>
                                    </div>
                                    <span className="font-mono text-[11px] font-black text-primary">{(sentResult.confidence).toFixed(0)}% Confidence</span>
                                </div>
                                <div className="h-1.5 rounded-full bg-surface-2 overflow-hidden border border-border/20">
                                    <div className={clsx('h-full rounded-full transition-all duration-1000', sentResult.sentiment === 'Bullish' ? 'bg-emerald-500' : 'bg-red-500')} style={{ width: `${sentResult.confidence}%` }} />
                                </div>
                                <div className="space-y-1.5 pt-1">
                                    {sentResult.key_factors.map((f, i) => (
                                        <div key={i} className="flex gap-2 text-[10px] text-text-secondary">
                                            <span className="text-primary">•</span>
                                            <p className="leading-snug">{f}</p>
                                        </div>
                                    ))}
                                </div>
                            </motion.div>
                        )}
                    </div>

                    {/* LLM Usage */}
                    {usage && (
                        <div className="card border-border/60">
                            <h2 className="text-xs font-black text-text-primary uppercase tracking-widest mb-4 flex items-center gap-2">
                                <BarChart2 size={14} className="text-primary" />
                                Neural Compute Stats
                            </h2>
                            <div className="grid grid-cols-2 gap-3">
                                {[
                                    ['Daily Volume', `${usage.tokens_today.toLocaleString()} tokens`],
                                    ['Daily Cost', `$${usage.cost_today.toFixed(4)}`],
                                    ['Monthly usage', `${usage.tokens_month.toLocaleString()} tokens`],
                                    ['Aggregated Cost', `$${usage.cost_month.toFixed(2)}`],
                                ].map(([k, v]) => (
                                    <div key={k} className="bg-surface-2/40 rounded-xl p-3 border border-border/30">
                                        <p className="text-[9px] font-bold text-text-muted uppercase tracking-tighter mb-1">{k}</p>
                                        <p className="font-mono font-black text-xs text-text-primary">{v}</p>
                                    </div>
                                ))}
                            </div>
                            <div className="mt-4 pt-3 border-t border-border flex items-center justify-between text-[9px] font-bold text-text-muted/60 uppercase tracking-widest px-1">
                                <span>Core: {usage.provider}</span>
                                <span>Engine: {usage.model}</span>
                            </div>
                        </div>
                    )}
                </div>
            </div>

            {/* Recent Trade Reviews */}
            <div className="card border-border/60">
                <h2 className="text-xs font-black text-text-primary uppercase tracking-widest mb-4">Post-Trade Cognitive Reviews</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {(reviews as Trade[]).map(t => (
                        <div key={t.id} className="flex flex-col gap-2 p-3.5 rounded-2xl bg-surface-2/30 border border-border/40 hover:border-primary/30 transition-all group">
                            <div className="flex items-center justify-between">
                                <div className="flex items-center gap-2">
                                    <span className="font-mono font-black text-text-primary text-xs tracking-tighter">{t.symbol}</span>
                                    <span className="text-[9px] font-black text-text-muted uppercase tracking-tighter bg-surface-2 px-1.5 py-0.5 rounded">{t.strategy}</span>
                                </div>
                                <span className={clsx('px-2 py-0.5 rounded-full font-black text-[9px] uppercase tracking-tighter', verdictColor[t.llm_review?.verdict ?? 'NEUTRAL'])}>
                                    {t.llm_review?.verdict}
                                </span>
                            </div>
                            <div className="flex items-center justify-between border-b border-border/20 pb-2 mb-1">
                                <span className="text-[10px] font-medium text-text-muted uppercase">{t.entry_time ? format(parseISO(t.entry_time), 'dd MMM HH:mm') : ''}</span>
                                <span className={clsx('font-mono font-bold text-xs', (t.pnl ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400')}>
                                    {(t.pnl ?? 0) >= 0 ? '+' : ''}₹{t.pnl?.toFixed(1)}
                                </span>
                            </div>
                            <p className="text-[11px] text-text-secondary leading-normal italic font-medium px-1">
                                "{t.llm_review?.improvement ?? t.llm_review?.what_worked}"
                            </p>
                        </div>
                    ))}
                    {reviews.length === 0 && (
                        <div className="col-span-full py-12 flex flex-col items-center justify-center opacity-30">
                            <Sparkles size={32} className="mb-3" />
                            <p className="text-[10px] font-black uppercase tracking-widest">Awaiting trade feedback cycles</p>
                        </div>
                    )}
                </div>
            </div>
        </motion.div>
    );
}
