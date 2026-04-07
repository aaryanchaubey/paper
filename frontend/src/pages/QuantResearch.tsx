import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    TestTubes, BarChart3, GitCompare, Brain, RefreshCw as Rotate,
    TrendingDown, AlertTriangle
} from 'lucide-react';
import {
    useFactorRankings, useCompositePortfolio,
    useFindPairs, usePairSignal,
    useMLFeatures, useMLScore,
    useRegimeFactors, useRebalanceCheck,
} from '@/services/queries/useQuant';

type Tab = 'factors' | 'pairs' | 'ml' | 'regime' | 'reversion';

const tabs: { id: Tab; label: string; icon: typeof TestTubes }[] = [
    { id: 'factors', label: 'Factors', icon: BarChart3 },
    { id: 'pairs', label: 'Stat-Arb', icon: GitCompare },
    { id: 'ml', label: 'ML Signals', icon: Brain },
    { id: 'regime', label: 'Regime', icon: Rotate },
    { id: 'reversion', label: 'Mean Reversion', icon: TrendingDown },
];

export default function QuantResearch() {
    const [tab, setTab] = useState<Tab>('factors');

    return (
        <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="p-6 space-y-6"
        >
            <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-primary/10 flex items-center justify-center">
                    <TestTubes size={20} className="text-primary" />
                </div>
                <div>
                    <h1 className="text-xl font-black text-text-primary uppercase tracking-tight">Quant Research</h1>
                    <p className="text-[10px] text-text-muted uppercase tracking-widest mt-0.5">Factor Models, Stat-Arb, ML Signals</p>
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
                    {tab === 'factors' && <FactorsTab />}
                    {tab === 'pairs' && <PairsTab />}
                    {tab === 'ml' && <MLTab />}
                    {tab === 'regime' && <RegimeTab />}
                    {tab === 'reversion' && <ReversionTab />}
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

/* ── Factors Tab ───────────────────────────────────────── */
function FactorsTab() {
    const [factor, setFactor] = useState('momentum');
    const rankMutation = useFactorRankings();
    const compositeMutation = useCompositePortfolio();

    const demoStocks = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'ITC', 'LT', 'AXISBANK', 'KOTAKBANK',
        'BAJFINANCE', 'TATAMOTORS', 'BHARTIARTL', 'MARUTI', 'SUNPHARMA', 'TATASTEEL', 'WIPRO', 'HCLTECH', 'HINDUNILVR', 'ADANIENT'];

    const handleRank = () => {
        const scores = demoStocks.map(() => Math.random() * 100);
        rankMutation.mutate({ factor, stocks: demoStocks, scores, top_n: 10 });
    };

    const handleComposite = () => {
        compositeMutation.mutate({
            stocks: demoStocks,
            factor_scores: {
                momentum: demoStocks.map(() => Math.random() * 100),
                value: demoStocks.map(() => Math.random() * 100),
                quality: demoStocks.map(() => Math.random() * 100),
            },
            factor_weights: { momentum: 0.4, value: 0.3, quality: 0.3 },
            top_n: 10,
        });
    };

    return (
        <div className="space-y-6">
            <div className="flex items-center gap-4">
                <SelectField label="Factor" value={factor} onChange={setFactor} options={[
                    { value: 'momentum', label: 'Momentum' },
                    { value: 'value', label: 'Value' },
                    { value: 'quality', label: 'Quality' },
                    { value: 'low_vol', label: 'Low Volatility' },
                ]} />
                <div className="pt-5 flex gap-2">
                    <ActionButton label="Rank" loading={rankMutation.isPending} onClick={handleRank} />
                    <ActionButton label="Composite" loading={compositeMutation.isPending} onClick={handleComposite} />
                </div>
            </div>
            {rankMutation.data && (
                <div>
                    <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-3">
                        Top {rankMutation.data.rankings.length} by {rankMutation.data.factor}
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                        {rankMutation.data.rankings.map((r, i) => (
                            <motion.div key={r.symbol} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }}
                                transition={{ delay: i * 0.03 }} whileHover={{ scale: 1.05 }}
                                className="bg-surface-2/30 rounded-xl p-3 border border-border/20 text-center hover:border-primary/20 transition-colors cursor-default">
                                <div className="text-xs font-black text-text-primary">{r.symbol}</div>
                                <div className="text-sm font-black text-primary tabular-nums mt-1">{r.score.toFixed(2)}</div>
                                <div className="text-[9px] text-text-muted">#{i + 1}</div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
            {compositeMutation.data && (
                <div>
                    <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-3">Multi-Factor Portfolio</div>
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                        {compositeMutation.data.scores.map((s, i) => (
                            <motion.div key={s.symbol} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: i * 0.03 }}
                                className="bg-surface-2/30 rounded-xl p-3 border border-border/20 text-center hover:border-primary/20 transition-colors cursor-default">
                                <div className="text-xs font-black text-text-primary">{s.symbol}</div>
                                <div className={`text-sm font-black tabular-nums mt-1 ${s.score > 0 ? 'text-emerald-400' : 'text-red-400'}`}>{s.score.toFixed(4)}</div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}

/* ── Stat-Arb Pairs ────────────────────────────────────── */
function PairsTab() {
    const findMutation = useFindPairs();
    const signalMutation = usePairSignal();

    const handleFind = () => {
        const symbols = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK'];
        const prices: Record<string, number[]> = {};
        symbols.forEach(s => {
            const base = 1000 + Math.random() * 2000;
            prices[s] = Array.from({ length: 120 }, (_, i) => base + Math.sin(i * 0.1) * 50 + Math.random() * 30);
        });
        findMutation.mutate({ symbols, prices, min_correlation: 0.5, max_half_life: 50 });
    };

    const handleSignal = () => {
        const n = 120;
        const base = 2000;
        signalMutation.mutate({
            prices_a: Array.from({ length: n }, (_, i) => base + Math.sin(i * 0.1) * 50 + Math.random() * 20),
            prices_b: Array.from({ length: n }, (_, i) => base * 0.8 + Math.sin(i * 0.1) * 40 + Math.random() * 15),
            hedge_ratio: 1.25,
        });
    };

    return (
        <div className="space-y-6">
            <div className="flex gap-2">
                <ActionButton label="Find Pairs" loading={findMutation.isPending} onClick={handleFind} />
                <ActionButton label="Generate Signal" loading={signalMutation.isPending} onClick={handleSignal} />
            </div>
            {findMutation.data && (
                <div>
                    <MetricCard label="Pairs Found" value={findMutation.data.total_found} />
                    {findMutation.data.pairs.length > 0 && (
                        <div className="overflow-x-auto custom-scrollbar mt-4">
                            <table className="w-full text-xs">
                                <thead>
                                    <tr className="text-[10px] text-text-muted uppercase tracking-widest border-b border-border">
                                        <th className="text-left py-3 px-3">Pair</th>
                                        <th className="text-right py-3 px-3">Correlation</th>
                                        <th className="text-right py-3 px-3">Hedge Ratio</th>
                                        <th className="text-right py-3 px-3">Half-Life</th>
                                        <th className="text-center py-3 px-3">Fast Reverting</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {findMutation.data.pairs.map((p, i) => (
                                        <motion.tr key={`${p.symbol_a}-${p.symbol_b}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.03 }}
                                            className="border-b border-border/10 hover:bg-primary/[0.03] transition-colors">
                                            <td className="py-2.5 px-3 font-bold text-text-primary">{p.symbol_a} / {p.symbol_b}</td>
                                            <td className="py-2.5 px-3 text-right tabular-nums">{p.correlation.toFixed(4)}</td>
                                            <td className="py-2.5 px-3 text-right tabular-nums">{p.hedge_ratio.toFixed(4)}</td>
                                            <td className="py-2.5 px-3 text-right tabular-nums">{p.half_life.toFixed(1)} days</td>
                                            <td className="py-2.5 px-3 text-center">
                                                <span className={`text-[10px] font-black px-2 py-0.5 rounded-full ${p.is_fast_reverting ? 'bg-emerald-500/10 text-emerald-400' : 'bg-amber-500/10 text-amber-400'}`}>
                                                    {p.is_fast_reverting ? 'YES' : 'NO'}
                                                </span>
                                            </td>
                                        </motion.tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </div>
            )}
            {signalMutation.data && (
                <div className="grid grid-cols-3 gap-4">
                    <MetricCard label="Z-Score" value={signalMutation.data.zscore} positive={Math.abs(signalMutation.data.zscore) > 2} />
                    <MetricCard label="Signal" value={signalMutation.data.signal.toUpperCase()} delay={0.05} />
                    <MetricCard label="Hedge Ratio" value={signalMutation.data.hedge_ratio} delay={0.1} />
                </div>
            )}
        </div>
    );
}

/* ── ML Signals ────────────────────────────────────────── */
function MLTab() {
    const featuresMutation = useMLFeatures();
    const scoreMutation = useMLScore();
    const [bias, setBias] = useState('neutral');

    const handleFeatures = () => {
        const prices = Array.from({ length: 100 }, (_, i) => 2000 + Math.sin(i * 0.1) * 100 + Math.random() * 20);
        featuresMutation.mutate({ prices });
    };

    const handleScore = () => {
        if (featuresMutation.data?.features) {
            scoreMutation.mutate({ features: featuresMutation.data.features, bias });
        }
    };

    return (
        <div className="space-y-6">
            <div className="flex items-center gap-4">
                <SelectField label="Bias" value={bias} onChange={setBias} options={[
                    { value: 'neutral', label: 'Neutral' },
                    { value: 'bullish', label: 'Bullish' },
                    { value: 'bearish', label: 'Bearish' },
                ]} />
                <div className="pt-5 flex gap-2">
                    <ActionButton label="Compute Features" loading={featuresMutation.isPending} onClick={handleFeatures} />
                    <ActionButton label="Score" loading={scoreMutation.isPending} onClick={handleScore} />
                </div>
            </div>
            {featuresMutation.data?.features && (
                <div>
                    <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-3">Computed Features</div>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        {Object.entries(featuresMutation.data.features).map(([key, val], i) => (
                            <motion.div key={key} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: i * 0.03 }}
                                className="bg-surface-2/30 rounded-xl p-3 border border-border/20 hover:border-primary/20 transition-colors cursor-default">
                                <div className="text-[9px] text-text-muted font-bold uppercase tracking-widest">{key}</div>
                                <div className="text-sm font-black text-text-primary tabular-nums mt-1">{typeof val === 'number' ? val.toFixed(4) : val}</div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
            {scoreMutation.data && (
                <div className="grid grid-cols-3 gap-4">
                    <MetricCard label="Score" value={scoreMutation.data.score.toFixed(4)} positive={scoreMutation.data.score > 0.5} />
                    <MetricCard label="Actionable" value={scoreMutation.data.actionable ? 'YES' : 'NO'} positive={scoreMutation.data.actionable} delay={0.05} />
                    <MetricCard label="Bias" value={scoreMutation.data.bias.toUpperCase()} delay={0.1} />
                </div>
            )}
        </div>
    );
}

/* ── Regime Rotation ───────────────────────────────────── */
function RegimeTab() {
    const [regime, setRegime] = useState('trending_up');
    const [vix, setVix] = useState('14');
    const [prevRegime, setPrevRegime] = useState('ranging');
    const [prevVix, setPrevVix] = useState('12');

    const { data: factorsData } = useRegimeFactors(regime, parseFloat(vix) || 14);
    const { data: rebalData } = useRebalanceCheck({
        current_regime: regime,
        previous_regime: prevRegime,
        current_vix: parseFloat(vix) || 14,
        previous_vix: parseFloat(prevVix) || 12,
    });

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <SelectField label="Current Regime" value={regime} onChange={setRegime} options={[
                    { value: 'trending_up', label: 'Trending Up' },
                    { value: 'trending_down', label: 'Trending Down' },
                    { value: 'ranging', label: 'Ranging' },
                    { value: 'volatile', label: 'Volatile' },
                ]} />
                <InputField label="Current VIX" value={vix} onChange={setVix} />
                <SelectField label="Previous Regime" value={prevRegime} onChange={setPrevRegime} options={[
                    { value: 'trending_up', label: 'Trending Up' },
                    { value: 'trending_down', label: 'Trending Down' },
                    { value: 'ranging', label: 'Ranging' },
                    { value: 'volatile', label: 'Volatile' },
                ]} />
                <InputField label="Previous VIX" value={prevVix} onChange={setPrevVix} />
            </div>
            {factorsData && (
                <div className="space-y-4">
                    <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest">Active Factors</div>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        {factorsData.factors.map((f, i) => (
                            <motion.div key={f} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }}
                                transition={{ delay: i * 0.05 }}
                                className="bg-primary/10 rounded-xl p-4 border border-primary/20 text-center">
                                <div className="text-sm font-black text-primary uppercase">{f}</div>
                                <div className="text-lg font-black text-text-primary tabular-nums mt-1">
                                    {((factorsData.weights[f] ?? 0) * 100).toFixed(0)}%
                                </div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            )}
            {rebalData && (
                <div className={`text-sm font-black px-4 py-3 rounded-xl text-center ${rebalData.rebalance_needed
                    ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                    : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'}`}>
                    {rebalData.rebalance_needed ? 'REBALANCE NEEDED — Regime or VIX threshold changed' : 'No rebalance needed — Same regime key'}
                </div>
            )}
        </div>
    );
}

/* ── Mean Reversion ────────────────────────────────────── */
function ReversionTab() {
    const [rsi, setRsi] = useState('22');
    const [ret52w, setRet52w] = useState('0.30');
    const [price, setPrice] = useState('2400');
    const [lowerBB, setLowerBB] = useState('2380');
    const [middleBB, setMiddleBB] = useState('2500');
    const [vol, setVol] = useState('800000');
    const [avgVol, setAvgVol] = useState('1200000');
    const [curPrice, setCurPrice] = useState('2350');
    const [prevClose, setPrevClose] = useState('2450');

    return (
        <div className="space-y-8">
            {/* RSI Extreme */}
            <div className="space-y-4">
                <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest">RSI Extreme Signal</div>
                <div className="grid grid-cols-2 gap-4">
                    <InputField label="RSI(14)" value={rsi} onChange={setRsi} />
                    <InputField label="52W Return (fraction)" value={ret52w} onChange={setRet52w} />
                </div>
                <RSIResult rsi={parseFloat(rsi)} ret52w={parseFloat(ret52w)} />
            </div>

            {/* Bollinger */}
            <div className="space-y-4">
                <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest">Bollinger Reversion</div>
                <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                    <InputField label="Price" value={price} onChange={setPrice} />
                    <InputField label="Lower BB" value={lowerBB} onChange={setLowerBB} />
                    <InputField label="Middle BB" value={middleBB} onChange={setMiddleBB} />
                    <InputField label="Volume" value={vol} onChange={setVol} />
                    <InputField label="Avg Volume" value={avgVol} onChange={setAvgVol} />
                </div>
                <BollingerResult price={parseFloat(price)} lowerBB={parseFloat(lowerBB)} middleBB={parseFloat(middleBB)} volume={parseInt(vol)} avgVolume={parseFloat(avgVol)} />
            </div>

            {/* Gap Fill */}
            <div className="space-y-4">
                <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest">Gap Fill Signal</div>
                <div className="grid grid-cols-2 gap-4">
                    <InputField label="Current Price" value={curPrice} onChange={setCurPrice} />
                    <InputField label="Previous Close" value={prevClose} onChange={setPrevClose} />
                </div>
                <GapResult currentPrice={parseFloat(curPrice)} prevClose={parseFloat(prevClose)} />
            </div>
        </div>
    );
}

function RSIResult({ rsi, ret52w }: { rsi: number; ret52w: number }) {
    const isBuy = rsi < 25 && ret52w > 0.20;
    const isSell = rsi > 75 && ret52w < -0.20;
    return (
        <div className={`text-xs font-black px-3 py-2 rounded-lg ${isBuy ? 'bg-emerald-500/10 text-emerald-400' : isSell ? 'bg-red-500/10 text-red-400' : 'bg-surface-2/30 text-text-muted'}`}>
            {isBuy ? `BUY SIGNAL — RSI ${rsi.toFixed(1)} < 25 with 52W return ${(ret52w * 100).toFixed(1)}%`
                : isSell ? `SELL SIGNAL — RSI ${rsi.toFixed(1)} > 75 with 52W return ${(ret52w * 100).toFixed(1)}%`
                : 'No signal — conditions not met'}
        </div>
    );
}

function BollingerResult({ price, lowerBB, middleBB, volume, avgVolume }: {
    price: number; lowerBB: number; middleBB: number; volume: number; avgVolume: number;
}) {
    const triggered = price <= lowerBB && volume < avgVolume;
    return (
        <div className={`text-xs font-black px-3 py-2 rounded-lg ${triggered ? 'bg-emerald-500/10 text-emerald-400' : 'bg-surface-2/30 text-text-muted'}`}>
            {triggered ? `BUY SIGNAL — Price ${price.toFixed(2)} at lower BB ${lowerBB.toFixed(2)}, low volume, target ${middleBB.toFixed(2)}` : 'No signal — conditions not met'}
        </div>
    );
}

function GapResult({ currentPrice, prevClose }: { currentPrice: number; prevClose: number }) {
    const gapPct = prevClose > 0 ? ((currentPrice - prevClose) / prevClose) : 0;
    const triggered = gapPct < -0.03;
    return (
        <div className={`text-xs font-black px-3 py-2 rounded-lg ${triggered ? 'bg-emerald-500/10 text-emerald-400' : 'bg-surface-2/30 text-text-muted'}`}>
            {triggered ? `GAP FILL SIGNAL — Gap ${(gapPct * 100).toFixed(2)}%, 50% target ₹${(prevClose + (currentPrice - prevClose) * 0.5).toFixed(2)}, 100% target ₹${prevClose.toFixed(2)}`
                : `No gap signal — Gap ${(gapPct * 100).toFixed(2)}% (need > 3% down)`}
        </div>
    );
}
