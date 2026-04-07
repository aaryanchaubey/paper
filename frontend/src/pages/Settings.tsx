import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { clsx } from 'clsx';

import {
    Server, Brain, ShieldAlert, Coins, Database, Settings as SettingsIcon, ChevronRight
} from 'lucide-react';
import ConnectionTest from '@/components/shared/ConnectionTest';
import { mockRiskSettings, mockCapitalSettings, mockDatabaseSettings, mockSystemSettings } from '@/data/mock';
import api from '@/services/api';

const TABS = [
    { id: 'broker', label: 'Broker', icon: Server },
    { id: 'llm', label: 'LLM / AI', icon: Brain },
    { id: 'risk', label: 'Risk', icon: ShieldAlert },
    { id: 'capital', label: 'Capital', icon: Coins },
    { id: 'database', label: 'Database', icon: Database },
    { id: 'system', label: 'System', icon: SettingsIcon },
];

// ── Reusable form field components ────────────────────────────────────────────
const Label = ({ children }: { children: React.ReactNode }) => (
    <label className="text-[10px] font-black uppercase text-text-muted tracking-widest block mb-2 px-1">{children}</label>
);

const Input = (props: React.InputHTMLAttributes<HTMLInputElement>) => (
    <input {...props} className={clsx('w-full bg-surface-2 border border-border rounded-xl px-4 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none focus:border-primary/50 transition-all font-mono shadow-sm', props.className)} />
);

const SectionTitle = ({ children }: { children: React.ReactNode }) => (
    <h3 className="text-[10px] font-black uppercase tracking-widest text-primary mb-4 mt-6 first:mt-0 flex items-center gap-2">
        <span className="w-1 h-3 bg-primary rounded-full" />
        {children}
    </h3>
);

function Toggle({ value, onChange, label }: { value: boolean; onChange: (v: boolean) => void; label?: string }) {
    return (
        <div className="flex items-center justify-between p-1">
            {label && <span className="text-sm font-semibold text-text-secondary">{label}</span>}
            <button onClick={() => onChange(!value)}
                className={clsx('relative inline-flex h-6 w-11 items-center rounded-full transition-colors duration-200 focus:outline-none', value ? 'bg-primary' : 'bg-surface-2 border border-border')}>
                <span className={clsx('inline-block h-4 w-4 transform rounded-full bg-white shadow-lg transition-transform', value ? 'translate-x-6' : 'translate-x-1')} />
            </button>
        </div>
    );
}

function Slider({ label, value, min, max, step, unit, onChange }: { label: string; value: number; min: number; max: number; step: number; unit?: string; onChange: (v: number) => void }) {
    return (
        <div className="space-y-3">
            <div className="flex justify-between items-end px-1">
                <span className="text-xs font-bold text-text-secondary uppercase">{label}</span>
                <span className="font-mono text-sm font-black text-primary bg-primary/5 px-2 py-0.5 rounded-lg border border-primary/10">
                    {value}{unit}
                </span>
            </div>
            <input type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(parseFloat(e.target.value))}
                className="w-full h-1.5 rounded-full appearance-none bg-surface-2 accent-primary cursor-pointer border border-border/30" />
            <div className="flex justify-between text-[9px] font-black text-text-muted/50 uppercase tracking-tighter mt-1">
                <span>{min}{unit}</span><span>{max}{unit}</span>
            </div>
        </div>
    );
}

// ── Tab panels ────────────────────────────────────────────────────────────────
function BrokerTab() {
    const [paperProv, setPaperProv] = useState('internal');
    const [liveProv, setLiveProv] = useState('dhan');
    const paperProvs = [['internal', 'Internal Engine'], ['dhan_paper', 'Dhan Paper API'], ['kite_free', 'Zerodha Sandbox']];
    const liveProvs = [['dhan', 'Dhan Live'], ['shoonya', 'Shoonya (Finvasia)'], ['zerodha', 'Zerodha Kite']];
    const [params, setParams] = useState({ clientId: '', token: '', showToken: false });
    const p = (k: string, v: string | boolean) => setParams(prev => ({ ...prev, [k]: v }));

    return (
        <div className="space-y-8">
            <div className="space-y-4">
                <SectionTitle>Paper Trading Gateway</SectionTitle>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {paperProvs.map(([val, lbl]) => (
                        <button key={val} onClick={() => setPaperProv(val)}
                            className={clsx('flex items-center justify-between p-4 rounded-2xl border transition-all text-left shadow-sm',
                                paperProv === val ? 'bg-primary/5 border-primary ring-1 ring-primary/20' : 'bg-surface-2/40 border-border hover:border-text-muted')}>
                            <div className="flex flex-col">
                                <span className={clsx('text-[10px] font-black uppercase tracking-widest', paperProv === val ? 'text-primary' : 'text-text-muted')}>Protocol</span>
                                <span className="text-sm font-bold text-text-primary">{lbl}</span>
                            </div>
                            {paperProv === val && <div className="w-2 h-2 rounded-full bg-primary shadow-[0_0_8px_var(--primary)]" />}
                        </button>
                    ))}
                </div>
                {paperProv !== 'internal' && (
                    <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} className="space-y-4 mt-4 p-5 bg-surface-2 rounded-2xl border border-border shadow-inner">
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                            <div><Label>Client ID</Label><Input placeholder="ID..." value={params.clientId} onChange={e => p('clientId', e.target.value)} /></div>
                            <div>
                                <Label>Access Secret</Label>
                                <div className="relative flex gap-2">
                                    <Input type={params.showToken ? 'text' : 'password'} placeholder="SECRET..." value={params.token} onChange={e => p('token', e.target.value)} />
                                    <button onClick={() => p('showToken', !params.showToken)} className="absolute right-3 top-1/2 -translate-y-1/2 text-text-muted hover:text-text-primary">
                                        {params.showToken ? '🙈' : '👁'}
                                    </button>
                                </div>
                            </div>
                        </div>
                        <ConnectionTest onTest={async () => {
                            const res = await api.post('/settings/broker/dhan_paper/test', {}).catch(() => ({ data: { success: false, message: 'Endpoint unreachable' } }));
                            return res.data;
                        }} />
                    </motion.div>
                )}
            </div>

            <div className="space-y-4">
                <SectionTitle>Live Execution Broker</SectionTitle>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {liveProvs.map(([val, lbl]) => (
                        <button key={val} onClick={() => setLiveProv(val)}
                            className={clsx('flex items-center justify-between p-4 rounded-2xl border transition-all text-left shadow-sm',
                                liveProv === val ? 'bg-primary/5 border-primary ring-1 ring-primary/20' : 'bg-surface-2/40 border-border hover:border-text-muted')}>
                            <div className="flex flex-col">
                                <span className={clsx('text-[10px] font-black uppercase tracking-widest', liveProv === val ? 'text-primary' : 'text-text-muted')}>Enterprise</span>
                                <span className="text-sm font-bold text-text-primary">{lbl}</span>
                            </div>
                            {val === 'zerodha' && <span className="text-[9px] font-black text-amber-500 bg-amber-500/10 px-1.5 py-0.5 rounded">PAID API</span>}
                        </button>
                    ))}
                </div>
            </div>
        </div>
    );
}

function LLMTab() {
    const providers = ['LiteLLM Proxy', 'Anthropic (Native)', 'OpenAI (Native)', 'Google Vertex AI', 'Perplexity'];
    const [prov, setProv] = useState(0);
    const [model, setModel] = useState('claude-3-5-sonnet-latest');
    const [apiKey, setApiKey] = useState('');
    const [showKey, setShowKey] = useState(false);

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {providers.map((p, i) => (
                    <button key={p} onClick={() => setProv(i)}
                        className={clsx('p-3 rounded-xl border text-[11px] font-black uppercase tracking-tighter transition-all',
                            prov === i ? 'bg-primary border-primary text-white shadow-lg shadow-primary/20 scale-[1.02]' : 'bg-surface-2/50 border-border text-text-muted hover:text-text-primary')}>
                        {p}
                    </button>
                ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 border-t border-border pt-6">
                <div><Label>Model Identifier</Label><Input value={model} onChange={e => setModel(e.target.value)} /></div>
                <div>
                    <Label>Auth Token</Label>
                    <div className="flex gap-2">
                        <Input type={showKey ? 'text' : 'password'} value={apiKey} onChange={e => setApiKey(e.target.value)} placeholder="sk-..." />
                        <button onClick={() => setShowKey(s => !s)} className="p-2.5 bg-surface-2 border border-border rounded-xl text-text-muted hover:text-text-primary transition-colors">
                            {showKey ? '🙈' : '👁'}
                        </button>
                    </div>
                </div>
            </div>

            <div className="flex justify-end pt-2">
                <button className="px-6 py-2.5 bg-primary text-white text-xs font-black uppercase rounded-xl hover:opacity-90 shadow-lg shadow-primary/20 transition-all">Update Intelligence Engine</button>
            </div>

            <div className="p-5 bg-surface-2 rounded-2xl border border-border/60">
                <SectionTitle>Network Compute Usage</SectionTitle>
                <div className="grid grid-cols-2 gap-6 mt-4">
                    <div>
                        <p className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-1">Telemetry Traffic</p>
                        <p className="font-mono text-xl font-black text-text-primary tracking-tighter">742,109 <span className="text-xs text-text-muted">TX</span></p>
                    </div>
                    <div>
                        <p className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-1">Compute Cost</p>
                        <p className="font-mono text-xl font-black text-text-primary tracking-tighter">$4.12 <span className="text-xs text-text-muted">USD</span></p>
                    </div>
                </div>
            </div>
        </div>
    );
}

function RiskTab() {
    const [r, setR] = useState(mockRiskSettings);
    const set = (k: keyof typeof r) => (v: number | boolean) => setR(prev => ({ ...prev, [k]: v }));

    return (
        <div className="space-y-6">
            <div className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/10 flex items-start gap-3">
                <ShieldAlert size={18} className="text-amber-500 mt-0.5" />
                <p className="text-xs font-semibold text-amber-500/80 leading-relaxed">
                    CRITICAL: Risk modifiers directly impact terminal capital safety. Default settings are calibrated for standard equity volatility.
                </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <Slider label="Daily Drawdown Limit" value={r.daily_loss_limit_pct} min={0.1} max={5} step={0.1} unit="%" onChange={v => set('daily_loss_limit_pct')(v)} />
                <Slider label="Exposure Per Node" value={r.risk_per_trade_pct} min={0.1} max={3} step={0.1} unit="%" onChange={v => set('risk_per_trade_pct')(v)} />
                <Slider label="Capital Saturation" value={r.max_capital_per_trade_pct} min={5} max={100} step={5} unit="%" onChange={v => set('max_capital_per_trade_pct')(v)} />
                <Slider label="Confidence Floor" value={r.min_signal_confidence} min={40} max={95} step={1} unit="%" onChange={v => set('min_signal_confidence')(v)} />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 pt-4 border-t border-border">
                <div>
                    <Label>Concurrency Limit</Label>
                    <Input type="number" value={r.max_positions} min={1} max={20} onChange={e => set('max_positions')(parseInt(e.target.value))} />
                </div>
                <div className="flex items-center pt-8">
                    <Toggle label="EOD Auto-Liquidation" value={r.auto_close_eod} onChange={v => set('auto_close_eod')(v)} />
                </div>
            </div>
        </div>
    );
}

function CapitalTab() {
    const [c, setC] = useState(mockCapitalSettings);
    const set = (k: keyof typeof c) => (v: string | number) => setC(prev => ({ ...prev, [k]: v }));

    const fields: [string, keyof typeof c, string][] = [
        ['Simulation Capital Pool', 'paper_capital', '₹'],
        ['Live Operational Capital', 'live_capital', '₹'],
        ['Monthly Funding Inject', 'monthly_topup', '₹'],
        ['Terminal Wealth Target', 'goal_target', '₹'],
    ];

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                {fields.map(([label, key]) => (
                    <div key={key}>
                        <Label>{label}</Label>
                        <div className="relative">
                            <span className="absolute left-4 top-1/2 -translate-y-1/2 font-mono text-text-muted font-bold">₹</span>
                            <Input type="number"
                                value={c[key] as number}
                                onChange={e => set(key)(parseFloat(e.target.value))}
                                className="pl-8" />
                        </div>
                    </div>
                ))}
            </div>
            <div className="pt-2">
                <Label>Trajectory Initialization Date</Label>
                <Input type="date" value={c.goal_start_date} onChange={e => set('goal_start_date')(e.target.value)} />
            </div>
            <div className="flex justify-end pt-4">
                <button className="px-8 py-3 bg-emerald-500 text-white text-xs font-black uppercase rounded-2xl hover:opacity-90 shadow-xl shadow-emerald-500/20 transition-all">Re-calibrate Trajectory</button>
            </div>
        </div>
    );
}

function DatabaseTab() {
    const [d, setD] = useState(mockDatabaseSettings);
    const set = (k: keyof typeof d) => (v: string | number) => setD(prev => ({ ...prev, [k]: v }));

    return (
        <div className="space-y-6">
            <div className="flex items-center gap-4 bg-surface-2 p-3 rounded-2xl border border-border w-fit">
                {(['postgresql', 'sqlite', 'mysql'] as const).map(t => (
                    <button key={t} onClick={() => set('db_type')(t)}
                        className={clsx('px-4 py-1.5 rounded-xl text-[10px] font-black uppercase tracking-widest transition-all',
                            d.db_type === t ? 'bg-primary text-white shadow-md' : 'text-text-muted hover:text-text-secondary')}>
                        {t}
                    </button>
                ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="md:col-span-2"><Label>Core End-point / URI</Label><Input value={d.host} onChange={e => set('host')(e.target.value)} placeholder="localhost" /></div>
                <div><Label>Security Principal</Label><Input value={d.user} onChange={e => set('user')(e.target.value)} placeholder="admin" /></div>
                <div><Label>Access Credential</Label><Input type="password" value={d.password} onChange={e => set('password')(e.target.value)} placeholder="••••••••" /></div>
            </div>
            <div className="pt-2">
                <Label>Schema Identifier</Label>
                <Input value={d.database} onChange={e => set('database')(e.target.value)} placeholder="antigravity_prod" />
            </div>

            <div className="flex items-center justify-between pt-4">
                <ConnectionTest onTest={async () => ({ success: false, message: 'Interface simulation — connection disabled' })} />
                <button className="px-6 py-2.5 bg-surface-2 border border-border text-text-primary text-xs font-black uppercase rounded-xl hover:bg-surface transition-all">Flush Buffers</button>
            </div>
        </div>
    );
}

function SystemTab() {
    const [s, setS] = useState(mockSystemSettings);
    const set = (k: keyof typeof s) => (v: boolean | string) => setS(prev => ({ ...prev, [k]: v }));

    return (
        <div className="space-y-6">
            <div className="grid grid-cols-1 gap-4 bg-surface-2/30 p-5 rounded-2xl border border-border/60">
                <Toggle label="Protocol Scheduler (Market Cron)" value={s.scheduler_enabled} onChange={v => set('scheduler_enabled')(v)} />
                <div className="h-px bg-border/40" />
                <Toggle label="OS-Level Telemetry Notifications" value={s.notifications_enabled} onChange={v => set('notifications_enabled')(v)} />
                <div className="h-px bg-border/40" />
                <Toggle label="Enhanced Cognitive Diagnostics" value={s.debug_mode} onChange={v => set('debug_mode')(v)} />
            </div>

            <div className="flex items-center justify-between gap-4 pt-4">
                <div className="flex-1">
                    <Label>Telemetry Verbosity</Label>
                    <select value={s.log_level} onChange={e => set('log_level')(e.target.value)}
                        className="w-full bg-surface-2 border border-border rounded-xl px-4 py-2.5 text-xs font-bold text-text-primary outline-none focus:border-primary/50 appearance-none cursor-pointer">
                        {['DEBUG (VERBOSE)', 'INFO (STANDARD)', 'WARNING (STRICT)', 'ERROR (CRITICAL)'].map(l => <option key={l}>{l}</option>)}
                    </select>
                </div>
            </div>

            <div className="p-4 bg-primary/5 rounded-2xl border border-primary/10">
                <p className="text-[10px] font-black uppercase text-primary tracking-widest mb-3">Sync Protocols</p>
                <div className="space-y-2 font-mono text-[10px] text-text-secondary font-bold">
                    <div className="flex justify-between"><span>Pre-market Initialization</span><span>09:00:00 IST</span></div>
                    <div className="flex justify-between"><span>Terminal Liquidation Cycle</span><span>15:15:00 IST</span></div>
                    <div className="flex justify-between"><span>Database Check-point</span><span>Every 600s</span></div>
                </div>
            </div>
        </div>
    );
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function Settings() {
    const [tab, setTab] = useState('broker');
    const tabMap: Record<string, React.ReactNode> = {
        broker: <BrokerTab />, llm: <LLMTab />, risk: <RiskTab />,
        capital: <CapitalTab />, database: <DatabaseTab />, system: <SystemTab />,
    };

    return (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }} className="max-w-4xl space-y-6">
            <div className="flex items-center justify-between px-1">
                <h1 className="text-xl font-black text-text-primary uppercase tracking-tight flex items-center gap-2">
                    <SettingsIcon size={24} className="text-text-muted" />
                    System Configuration
                </h1>
                <span className="text-[10px] font-black text-text-muted uppercase tracking-widest">Protocol Version 2.4.0</span>
            </div>

            <div className="flex gap-2 p-1 bg-surface border border-border rounded-2xl overflow-x-auto custom-scrollbar shadow-sm">
                {TABS.map(t => (
                    <button key={t.id} onClick={() => setTab(t.id)}
                        className={clsx('flex items-center gap-2 px-5 py-3 rounded-xl text-xs font-black uppercase tracking-widest transition-all whitespace-nowrap',
                            tab === t.id
                                ? 'bg-primary text-white shadow-lg shadow-primary/25 scale-[1.02]'
                                : 'text-text-muted hover:text-text-primary hover:bg-surface-2')}>
                        <t.icon size={14} />{t.label}
                    </button>
                ))}
            </div>

            <div className="card shadow-2xl border-border/60">
                <AnimatePresence mode="wait">
                    <motion.div
                        key={tab}
                        initial={{ opacity: 0, x: 10 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: -10 }}
                        transition={{ duration: 0.2 }}>
                        {tabMap[tab]}
                    </motion.div>
                </AnimatePresence>
            </div>
        </motion.div>
    );
}
