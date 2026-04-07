import { useState, useEffect } from 'react';
import { clsx } from 'clsx';
import CurrencyDisplay from '@/components/shared/CurrencyDisplay';
import type { Position } from '@/types/trade';

export default function PositionCard({ position: p }: { position: Position }) {
    const [flash, setFlash] = useState<'green' | 'red' | null>(null);
    const [lastPrice, setLastPrice] = useState(p.current_price);

    useEffect(() => {
        if (p.current_price > lastPrice) setFlash('green');
        else if (p.current_price < lastPrice) setFlash('red');
        setLastPrice(p.current_price);

        const timer = setTimeout(() => setFlash(null), 800);
        return () => clearTimeout(timer);
    }, [p.current_price, lastPrice]);

    // Use entry_price as per types/trade.ts
    const pnl = (p.current_price - p.entry_price) * p.quantity * (p.side === 'BUY' ? 1 : -1);
    const pnlPct = ((p.current_price - p.entry_price) / p.entry_price) * 100 * (p.side === 'BUY' ? 1 : -1);

    return (
        <div className={clsx(
            'flex items-center justify-between py-2.5 px-3 rounded-xl bg-surface-2/40 border transition-all duration-300',
            flash === 'green' ? 'border-emerald-500/30 bg-emerald-500/5 shadow-[0_0_10px_rgba(16,185,129,0.1)]' :
                flash === 'red' ? 'border-red-500/30 bg-red-500/5 shadow-[0_0_10px_rgba(239,68,68,0.1)]' : 'border-border/60'
        )}>
            <div className="flex flex-col">
                <div className="flex items-center gap-2">
                    <span className="font-mono font-black text-text-primary text-xs tracking-tight">{p.symbol}</span>
                    <span className={clsx(
                        'text-[9px] font-black px-1.5 py-0.5 rounded uppercase tracking-tighter',
                        p.side === 'BUY' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'
                    )}>
                        {p.side}
                    </span>
                    <span className="text-[9px] font-bold text-text-muted uppercase tracking-widest">{p.strategy}</span>
                </div>
                <div className="text-[10px] text-text-muted mt-1 font-mono font-bold flex items-center gap-1">
                    {p.quantity} <span className="text-[8px] opacity-40">LOTS</span> @ <CurrencyDisplay value={p.entry_price} />
                    <span className="text-[8px] opacity-40 mx-0.5">→</span>
                    <span className="text-text-secondary"><CurrencyDisplay value={p.current_price} /></span>
                </div>
                {(p.stop_loss || p.target) && (
                    <div className="flex gap-3 mt-1.5 font-mono text-[8px] font-black uppercase">
                        {p.stop_loss && <span className="text-red-400/60 transition-opacity">SL: {p.stop_loss.toLocaleString()}</span>}
                        {p.target && <span className="text-emerald-400/60 transition-opacity">TG: {p.target.toLocaleString()}</span>}
                    </div>
                )}
            </div>
            <div className="text-right">
                <div className={clsx('text-xs font-black font-mono tracking-tighter', pnl >= 0 ? 'text-emerald-400' : 'text-red-400')}>
                    {pnl >= 0 ? '+' : ''}₹{pnl.toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}
                </div>
                <div className={clsx('text-[9px] font-black font-mono mt-0.5', pnl >= 0 ? 'text-emerald-500/40' : 'text-red-500/40')}>
                    {pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(2)}%
                </div>
            </div>
        </div>
    );
}
