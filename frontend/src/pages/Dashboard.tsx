import { useEffect } from 'react';
import { motion } from 'framer-motion';
import TradingPanel from '@/components/dashboard/TradingPanel';
import MarketStatusBar from '@/components/dashboard/MarketStatusBar';
import PnLAreaChart from '@/components/charts/PnLAreaChart';
import { useAppStore } from '@/store/useAppStore';
import { useRealtimeStore } from '@/store/useRealtimeStore';
import { useDailyPnLHistory } from '@/services/queries/useDashboard';
import { wsManager } from '@/services/websocket';
import { BarChart2 } from 'lucide-react';

export default function Dashboard() {
    const { isDummyData, marketStatus } = useAppStore();
    const { loadDummyData } = useRealtimeStore();
    const { data: pnlHistory = [] } = useDailyPnLHistory();

    useEffect(() => {
        if (isDummyData) {
            loadDummyData();
        } else {
            wsManager.connect();
            return () => wsManager.disconnect();
        }
    }, [isDummyData, loadDummyData]);

    // Simulate live dummy data updates
    useEffect(() => {
        if (!isDummyData) return;
        const interval = setInterval(() => {
            const store = useRealtimeStore.getState();
            const delta = (Math.random() - 0.48) * 2;
            useRealtimeStore.setState({
                paperPnl: Math.round((store.paperPnl + delta) * 100) / 100,
                livePnl: Math.round((store.livePnl + delta * 0.6) * 100) / 100,
            });
        }, 4000);
        return () => clearInterval(interval);
    }, [isDummyData]);

    return (
        <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="space-y-6"
        >
            <div className="flex items-center justify-between px-1">
                <h1 className="text-xl font-black text-text-primary uppercase tracking-tight flex items-center gap-2">
                    <BarChart2 size={24} className="text-primary" />
                    Command Dashboard
                </h1>
                <div className="flex items-center gap-3">
                    <span className="text-[10px] font-black text-text-muted uppercase tracking-widest">System Pulse</span>
                    <div className="flex gap-1">
                        <div className="w-1 h-3 bg-primary rounded-full animate-pulse" />
                        <div className="w-1 h-3 bg-primary rounded-full animate-pulse delay-75" />
                        <div className="w-1 h-3 bg-primary rounded-full animate-pulse delay-150" />
                    </div>
                </div>
            </div>

            {/* Market status bar */}
            <MarketStatusBar status={marketStatus} />

            {/* Two-column trading panels */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <TradingPanel mode="paper" provider="Internal" />
                <TradingPanel mode="live" provider="Dhan" />
            </div>

            {/* Full-width P&L chart */}
            <div className="card shadow-lg border-border/60">
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-8">
                    <div className="flex items-center gap-2">
                        <div className="p-1.5 bg-primary/10 rounded-lg">
                            <BarChart2 size={16} className="text-primary" />
                        </div>
                        <h2 className="text-xs font-black text-text-primary uppercase tracking-widest">Aggregate P&L History (30D)</h2>
                    </div>
                    <div className="flex items-center gap-4 px-4 py-2 bg-surface-2 rounded-xl border border-border">
                        <span className="flex items-center gap-2 text-[10px] font-black uppercase text-text-muted">
                            <span className="w-3 h-0.5 bg-primary rounded-full border border-primary/30" /> Paper
                        </span>
                        <span className="flex items-center gap-2 text-[10px] font-black uppercase text-text-muted">
                            <span className="w-3 h-0.5 bg-emerald-500 rounded-full" /> Live
                        </span>
                    </div>
                </div>
                <PnLAreaChart data={pnlHistory} />
            </div>
        </motion.div>
    );
}
