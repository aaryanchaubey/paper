import { clsx } from 'clsx';
import PnLCard from './PnLCard';
import PositionCard from './PositionCard';
import TradesFeed from './TradesFeed';
import { useRealtimeStore } from '@/store/useRealtimeStore';
import type { TradeMode } from '@/types/trade';

interface TradingPanelProps {
    mode: TradeMode;
    provider: string;
}

export default function TradingPanel({ mode, provider }: TradingPanelProps) {
    const store = useRealtimeStore();

    // Correctly map fields based on mode
    const pnl = mode === 'paper' ? store.paperPnl : store.livePnl;
    const pnlPct = mode === 'paper' ? store.paperPnlPct : store.livePnlPct;
    const capital = mode === 'paper' ? store.paperCapital : store.liveCapital;
    const trades = mode === 'paper' ? store.paperTrades : store.liveTrades;
    const wins = mode === 'paper' ? store.paperWins : store.liveWins;
    const losses = mode === 'paper' ? store.paperLosses : store.liveLosses;
    const positions = mode === 'paper' ? store.paperPositions : store.livePositions;
    const recentTrades = store.recentTrades.filter(t => t.mode === mode);

    return (
        <div className="flex flex-col gap-4 bg-surface border border-border rounded-xl p-4 overflow-hidden shadow-sm">
            <div className="flex items-center justify-between pb-3 border-b border-border">
                <div className="flex items-center gap-2">
                    <span className={clsx(
                        'px-2 py-0.5 rounded-lg text-[10px] font-black uppercase tracking-widest',
                        mode === 'paper' ? 'bg-blue-500/10 text-blue-400 border border-blue-500/20' : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                    )}>
                        {mode}
                    </span>
                    <h3 className="text-sm font-black text-text-primary uppercase tracking-tight">
                        {mode === 'paper' ? 'Simulated Protocol' : 'Live Gateway'}
                    </h3>
                </div>
                <div className="flex items-center gap-2 px-3 py-1 bg-surface-2 rounded-lg border border-border">
                    <span className="text-[9px] font-black text-text-muted uppercase">Broker:</span>
                    <span className="text-[9px] font-black text-primary uppercase">{provider}</span>
                </div>
            </div>

            {/* Stats Grid */}
            <div className="grid grid-cols-2 gap-3">
                <PnLCard label="P&L Performance" value={pnl} subLabel={`${pnlPct >= 0 ? '+' : ''}${pnlPct.toFixed(2)}% Efficiency`} />
                <PnLCard label="Operational Equity" value={capital} subLabel="Current Pool" />
                <PnLCard label="Trade Volume" value={trades} isCurrency={false} subLabel={`${wins}W / ${losses}L Accuracy`} />
                <PnLCard label="Active Nodes" value={positions.length} isCurrency={false}
                    subLabel={positions.length > 0 ? positions.map(p => p.strategy.toUpperCase()).join(', ') : 'No Open Cycles'} />
            </div>

            {/* Open Positions */}
            {positions.length > 0 && (
                <div className="pt-2">
                    <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3 px-1">Active Positions</h3>
                    <div className="space-y-2 max-h-48 overflow-y-auto custom-scrollbar pr-1">
                        {positions.map(p => <PositionCard key={p.trade_id} position={p} />)}
                    </div>
                </div>
            )}

            {/* Live Trade Feed */}
            <div className="pt-2">
                <h3 className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3 px-1">Recent Executions</h3>
                <TradesFeed trades={recentTrades.slice(0, 5)} />
            </div>
        </div>
    );
}
