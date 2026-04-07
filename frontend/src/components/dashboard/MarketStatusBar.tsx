import { clsx } from 'clsx';
import { Clock, ShieldCheck, Zap, AlertTriangle } from 'lucide-react';
import type { MarketStatus } from '@/types/settings';

const STATUS = {
    open: {
        label: 'MARKET OPEN',
        sub: 'NSE: 09:15 – 15:30 IST',
        color: 'emerald',
        icon: Zap
    },
    'pre-market': {
        label: 'PRE-MARKET SCAN',
        sub: 'Opening in T-Minus 15m',
        color: 'amber',
        icon: Clock
    },
    closed: {
        label: 'TRADING HALTED',
        sub: 'Next Cycle: Tomorrow 09:15',
        color: 'slate',
        icon: ShieldCheck
    },
};

export default function MarketStatusBar({ status }: { status: MarketStatus }) {
    const s = STATUS[status];
    const Icon = s.icon;

    return (
        <div className={clsx(
            'flex items-center gap-4 px-5 py-3.5 rounded-2xl border transition-all shadow-sm',
            status === 'open' && 'border-emerald-500/20 bg-emerald-500/5',
            status === 'pre-market' && 'border-amber-500/20 bg-amber-500/5',
            status === 'closed' && 'border-border bg-surface-2/30'
        )}>
            <div className={clsx(
                'relative flex items-center justify-center w-8 h-8 rounded-xl transition-all',
                status === 'open' && 'bg-emerald-500/10 text-emerald-500',
                status === 'pre-market' && 'bg-amber-500/10 text-amber-500',
                status === 'closed' && 'bg-surface-2 text-text-muted'
            )}>
                <Icon size={16} className={status === 'open' ? 'animate-pulse' : ''} />
                {status === 'open' && (
                    <span className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-emerald-500 rounded-full border-2 border-background animate-ping" />
                )}
            </div>

            <div className="flex-1">
                <div className="flex items-center gap-2">
                    <span className={clsx(
                        'font-black text-[11px] tracking-widest uppercase',
                        status === 'open' && 'text-emerald-400',
                        status === 'pre-market' && 'text-amber-400',
                        status === 'closed' && 'text-text-muted'
                    )}>
                        {s.label}
                    </span>
                    {status === 'open' && (
                        <span className="px-1.5 py-0.5 rounded text-[8px] font-black bg-emerald-500 text-white animate-pulse">LIVE</span>
                    )}
                </div>
                <p className="text-[10px] font-bold text-text-muted/60 uppercase tracking-tighter mt-0.5">{s.sub}</p>
            </div>

            {status !== 'closed' && (
                <div className="hidden md:flex items-center gap-1.5 px-3 py-1 bg-surface-2 rounded-lg border border-border/50">
                    <AlertTriangle size={10} className="text-amber-500" />
                    <span className="text-[9px] font-black text-text-muted uppercase">Volatility Warning</span>
                </div>
            )}
        </div>
    );
}
