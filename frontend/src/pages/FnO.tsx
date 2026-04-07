import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    Sigma, TrendingUp, Activity, BarChart3, Calendar, DollarSign,
    AlertTriangle, RefreshCw, Search
} from 'lucide-react';
import {
    useStrategyPicker, useGreeks, useIVAnalysis, useExpiry,
    useFuturesSize, useBasis,
} from '@/services/queries/useFnO';

type Tab = 'strategy' | 'greeks' | 'chain' | 'iv' | 'expiry' | 'futures';

const tabs: { id: Tab; label: string; icon: typeof Sigma }[] = [
    { id: 'strategy', label: 'Strategy', icon: Search },
    { id: 'greeks', label: 'Greeks', icon: Activity },
    { id: 'chain', label: 'Chain', icon: BarChart3 },
    { id: 'iv', label: 'IV Analysis', icon: TrendingUp },
    { id: 'expiry', label: 'Expiry', icon: Calendar },
    { id: 'futures', label: 'Futures', icon: DollarSign },
];

export default function FnO() {
    const [tab, setTab] = useState<Tab>('strategy');

    return (
        <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="p-6 space-y-6"
        >
            {/* Header */}
            <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-primary/10 flex items-center justify-center">
                    <Sigma size={20} className="text-primary" />
                </div>
                <div>
                    <h1 className="text-xl font-black text-text-primary uppercase tracking-tight">F&O</h1>
                    <p className="text-[10px] text-text-muted uppercase tracking-widest mt-0.5">Futures & Options Toolkit</p>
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

            <AnimatePresence mode="wait">
                <motion.div
                    key={tab}
                    initial={{ opacity: 0, x: 10 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: -10 }}
                    transition={{ duration: 0.2 }}
                    className="card p-6"
                >
                    {tab === 'strategy' && <StrategyTab />}
                    {tab === 'greeks' && <GreeksTab />}
                    {tab === 'chain' && <ChainTab />}
                    {tab === 'iv' && <IVTab />}
                    {tab === 'expiry' && <ExpiryTab />}
                    {tab === 'futures' && <FuturesTab />}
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

/* ── Strategy Picker ───────────────────────────────────── */
function StrategyTab() {
    const [regime, setRegime] = useState('trending_up');
    const [vix, setVix] = useState('14');
    const [bias, setBias] = useState('neutral');
    const { data, isLoading } = useStrategyPicker(regime, parseFloat(vix) || 14, bias);

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-3 gap-4">
                <SelectField label="Regime" value={regime} onChange={setRegime} options={[
                    { value: 'trending_up', label: 'Trending Up' },
                    { value: 'trending_down', label: 'Trending Down' },
                    { value: 'ranging', label: 'Ranging' },
                    { value: 'volatile', label: 'Volatile' },
                ]} />
                <InputField label="VIX" value={vix} onChange={setVix} placeholder="14" />
                <SelectField label="Bias" value={bias} onChange={setBias} options={[
                    { value: 'neutral', label: 'Neutral' },
                    { value: 'bullish', label: 'Bullish' },
                    { value: 'bearish', label: 'Bearish' },
                    { value: 'hedge', label: 'Hedge' },
                ]} />
            </div>
            {isLoading && <div className="skeleton h-32 rounded-xl" />}
            {data && data.strategy && data.spec && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                    className="bg-surface-2/30 rounded-xl p-5 border border-border/20 space-y-4">
                    <div className="flex items-center justify-between">
                        <span className="text-lg font-black text-primary uppercase tracking-wider">{data.strategy.replace(/_/g, ' ')}</span>
                        <span className="text-[10px] font-bold text-text-muted bg-surface-2 px-3 py-1 rounded-full">{data.spec.max_loss} risk</span>
                    </div>
                    <p className="text-xs text-text-muted">{data.spec.rationale}</p>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        <MetricCard label="Max Loss" value={data.spec.max_loss} />
                        <MetricCard label="Max Gain" value={data.spec.max_gain} positive />
                        <MetricCard label="Delta Target" value={data.spec.delta_target} />
                        <MetricCard label="Exit Rule" value={data.spec.exit_rule.split(' OR ')[0]} />
                    </div>
                    <div>
                        <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-2">Legs</div>
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            {data.spec.legs.map((leg, i) => (
                                <div key={i} className="flex items-center gap-2 bg-surface-2/40 rounded-lg px-3 py-2 text-xs">
                                    <span className={`font-black ${leg[0] === 'BUY' ? 'text-emerald-400' : 'text-red-400'}`}>{leg[0]}</span>
                                    <span className="text-text-primary font-bold">{leg[1]}</span>
                                    <span className="text-text-muted">{leg[2]}</span>
                                </div>
                            ))}
                        </div>
                    </div>
                </motion.div>
            )}
            {data && !data.strategy && (
                <div className="flex items-center gap-3 bg-amber-500/10 border border-amber-500/20 rounded-xl px-4 py-3">
                    <AlertTriangle size={16} className="text-amber-400 flex-shrink-0" />
                    <span className="text-amber-400 text-[11px] font-bold uppercase tracking-wider">No matching strategy for this combination</span>
                </div>
            )}
        </div>
    );
}

/* ── Greeks Calculator ─────────────────────────────────── */
function GreeksTab() {
    const [spot, setSpot] = useState('22000');
    const [strike, setStrike] = useState('22000');
    const [dte, setDte] = useState('7');
    const [iv, setIv] = useState('0.15');
    const [optType, setOptType] = useState('CE');

    const canFetch = parseFloat(spot) > 0 && parseFloat(strike) > 0 && parseInt(dte) > 0 && parseFloat(iv) > 0;
    const { data, isLoading } = useGreeks({
        spot: canFetch ? parseFloat(spot) : undefined,
        strike: canFetch ? parseFloat(strike) : undefined,
        dte: canFetch ? parseInt(dte) : undefined,
        iv: canFetch ? parseFloat(iv) : undefined,
        option_type: optType,
    });

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                <InputField label="Spot" value={spot} onChange={setSpot} placeholder="22000" />
                <InputField label="Strike" value={strike} onChange={setStrike} placeholder="22000" />
                <InputField label="DTE" value={dte} onChange={setDte} placeholder="7" />
                <InputField label="IV (decimal)" value={iv} onChange={setIv} placeholder="0.15" />
                <SelectField label="Type" value={optType} onChange={setOptType} options={[
                    { value: 'CE', label: 'Call (CE)' },
                    { value: 'PE', label: 'Put (PE)' },
                ]} />
            </div>
            {isLoading && <div className="grid grid-cols-4 gap-4">{Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-24 rounded-xl" />)}</div>}
            {data?.greeks && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <MetricCard label="Delta" value={data.greeks.delta} positive={data.greeks.delta > 0} />
                    <MetricCard label="Gamma" value={data.greeks.gamma} delay={0.05} />
                    <MetricCard label="Theta" value={`₹${data.greeks.theta}`} positive={data.greeks.theta > 0} delay={0.1} />
                    <MetricCard label="Vega" value={`₹${data.greeks.vega}`} delay={0.15} />
                </div>
            )}
        </div>
    );
}

/* ── Chain Analysis (static form — needs chain data input) ── */
function ChainTab() {
    return (
        <div className="flex flex-col items-center justify-center py-12 gap-3">
            <BarChart3 size={40} className="text-text-muted/30" />
            <p className="text-sm text-text-muted">Chain analysis requires options chain data.</p>
            <p className="text-xs text-text-muted">Connect a live data feed to populate PCR, max pain, support/resistance, and unusual activity.</p>
        </div>
    );
}

/* ── IV Analysis ───────────────────────────────────────── */
function IVTab() {
    const [currentIv, setCurrentIv] = useState('0.18');
    const [high52w, setHigh52w] = useState('0.35');
    const [low52w, setLow52w] = useState('0.12');

    const canFetch = parseFloat(currentIv) > 0 && parseFloat(high52w) > 0;
    const { data, isLoading } = useIVAnalysis(
        canFetch ? parseFloat(currentIv) : undefined,
        canFetch ? parseFloat(high52w) : undefined,
        canFetch ? parseFloat(low52w) : undefined,
    );

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-3 gap-4">
                <InputField label="Current IV" value={currentIv} onChange={setCurrentIv} placeholder="0.18" />
                <InputField label="52W High IV" value={high52w} onChange={setHigh52w} placeholder="0.35" />
                <InputField label="52W Low IV" value={low52w} onChange={setLow52w} placeholder="0.12" />
            </div>
            {isLoading && <div className="grid grid-cols-3 gap-4">{Array.from({ length: 3 }).map((_, i) => <div key={i} className="skeleton h-24 rounded-xl" />)}</div>}
            {data && (
                <div className="space-y-4">
                    <div className="grid grid-cols-3 gap-4">
                        <MetricCard label="IV Rank" value={data.iv_rank} suffix="%" positive={data.iv_rank < 30} />
                        <MetricCard label="Regime" value={data.regime.toUpperCase()} delay={0.05} />
                        <MetricCard label="Bias" value={data.bias.replace('_', ' ').toUpperCase()} delay={0.1} />
                    </div>
                    {/* IV Rank gauge bar */}
                    <div className="bg-surface-2/30 rounded-xl p-4 border border-border/20">
                        <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest mb-3">IV Rank Gauge</div>
                        <div className="relative h-4 bg-surface-2 rounded-full overflow-hidden">
                            <motion.div initial={{ width: 0 }} animate={{ width: `${data.iv_rank}%` }}
                                transition={{ duration: 0.8 }}
                                className={`absolute h-full rounded-full ${data.iv_rank < 30 ? 'bg-emerald-500' : data.iv_rank < 60 ? 'bg-amber-500' : 'bg-red-500'}`} />
                        </div>
                        <div className="flex justify-between text-[9px] text-text-muted mt-1">
                            <span>0 (Buy Options)</span>
                            <span>30</span>
                            <span>60</span>
                            <span>100 (Sell Options)</span>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}

/* ── Expiry ─────────────────────────────────────────────── */
function ExpiryTab() {
    const [symbol, setSymbol] = useState('NIFTY');
    const { data, isLoading } = useExpiry(symbol);

    return (
        <div className="space-y-6">
            <SelectField label="Symbol" value={symbol} onChange={setSymbol} options={[
                { value: 'NIFTY', label: 'Nifty' },
                { value: 'BANKNIFTY', label: 'Bank Nifty' },
                { value: 'FINNIFTY', label: 'Fin Nifty' },
            ]} />
            {isLoading && <div className="grid grid-cols-2 gap-4">{Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-24 rounded-xl" />)}</div>}
            {data && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <MetricCard label="Weekly Expiry" value={data.weekly_expiry} />
                    <MetricCard label="Weekly DTE" value={data.weekly_dte} suffix=" days" positive={data.weekly_dte > 2} delay={0.05} />
                    <MetricCard label="Monthly Expiry" value={data.monthly_expiry} delay={0.1} />
                    <MetricCard label="Monthly DTE" value={data.monthly_dte} suffix=" days" delay={0.15} />
                </div>
            )}
        </div>
    );
}

/* ── Futures ────────────────────────────────────────────── */
function FuturesTab() {
    const [foCapital, setFoCapital] = useState('500000');
    const [spotPrice, setSpotPrice] = useState('22000');
    const [symbol, setSymbol] = useState('NIFTY');
    const [futuresPrice, setFuturesPrice] = useState('22100');

    const canFetchSize = parseFloat(foCapital) > 0 && parseFloat(spotPrice) > 0 && symbol;
    const { data: sizeData } = useFuturesSize({
        fo_capital: canFetchSize ? parseFloat(foCapital) : undefined,
        spot_price: canFetchSize ? parseFloat(spotPrice) : undefined,
        symbol: canFetchSize ? symbol : undefined,
    });

    const canFetchBasis = parseFloat(spotPrice) > 0 && parseFloat(futuresPrice) > 0;
    const { data: basisData } = useBasis(
        canFetchBasis ? parseFloat(spotPrice) : undefined,
        canFetchBasis ? parseFloat(futuresPrice) : undefined,
    );

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <InputField label="F&O Capital" value={foCapital} onChange={setFoCapital} placeholder="500000" />
                <InputField label="Spot Price" value={spotPrice} onChange={setSpotPrice} placeholder="22000" />
                <SelectField label="Symbol" value={symbol} onChange={setSymbol} options={[
                    { value: 'NIFTY', label: 'Nifty' },
                    { value: 'BANKNIFTY', label: 'Bank Nifty' },
                    { value: 'RELIANCE', label: 'Reliance' },
                    { value: 'TCS', label: 'TCS' },
                    { value: 'HDFCBANK', label: 'HDFC Bank' },
                ]} />
                <InputField label="Futures Price" value={futuresPrice} onChange={setFuturesPrice} placeholder="22100" />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                {sizeData && (
                    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                        className="bg-surface-2/30 rounded-xl p-4 border border-border/20 space-y-3">
                        <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest">Position Sizing</div>
                        <div className="grid grid-cols-2 gap-3">
                            <MetricCard label="Lots" value={sizeData.lots} />
                            <MetricCard label="Quantity" value={sizeData.quantity} delay={0.05} />
                            <MetricCard label="Margin Req." value={`₹${sizeData.margin_required.toLocaleString()}`} delay={0.1} />
                            <MetricCard label="Contract Value" value={`₹${sizeData.contract_value.toLocaleString()}`} delay={0.15} />
                        </div>
                    </motion.div>
                )}
                {basisData && (
                    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}
                        className="bg-surface-2/30 rounded-xl p-4 border border-border/20 space-y-3">
                        <div className="text-[10px] text-text-muted font-bold uppercase tracking-widest">Futures Basis</div>
                        <div className="grid grid-cols-2 gap-3">
                            <MetricCard label="Basis" value={`₹${basisData.basis_absolute}`} positive={basisData.is_contango} />
                            <MetricCard label="Basis %" value={basisData.basis_pct} suffix="%" positive={basisData.is_contango} delay={0.05} />
                        </div>
                        <div className={`text-xs font-bold px-3 py-1.5 rounded-lg text-center ${basisData.is_contango ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'}`}>
                            {basisData.is_contango ? 'Contango (Premium)' : 'Backwardation (Discount)'}
                        </div>
                    </motion.div>
                )}
            </div>
        </div>
    );
}
