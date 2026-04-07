import { create } from 'zustand';
import type { Position, RecentTrade } from '@/types/trade';
import type { Signal } from '@/types/strategy';
import type {
    WsPnlUpdate, WsTradeExecuted, WsPositionUpdate,
    WsSignalGenerated, WsRiskAlert, WsMarketStatus
} from '@/types/websocket';
import { useAppStore } from './useAppStore';
import {
    mockPaperSummary, mockLiveSummary, mockPositions,
    mockRecentTrades, mockSignals
} from '@/data/mock';

interface RealtimeStore {
    // P&L
    paperPnl: number;
    paperPnlPct: number;
    paperCapital: number;
    livePnl: number;
    livePnlPct: number;
    liveCapital: number;
    paperTrades: number;
    paperWins: number;
    paperLosses: number;
    liveTrades: number;
    liveWins: number;
    liveLosses: number;

    // Positions
    paperPositions: Position[];
    livePositions: Position[];

    // Feeds
    recentSignals: Signal[];
    recentTrades: RecentTrade[];

    // Actions
    handleWsMessage: (event: string, data: unknown) => void;
    loadDummyData: () => void;
}

export const useRealtimeStore = create<RealtimeStore>((set) => ({
    paperPnl: 0,
    paperPnlPct: 0,
    paperCapital: 10000,
    livePnl: 0,
    livePnlPct: 0,
    liveCapital: 10000,
    paperTrades: 0,
    paperWins: 0,
    paperLosses: 0,
    liveTrades: 0,
    liveWins: 0,
    liveLosses: 0,

    paperPositions: [],
    livePositions: [],
    recentSignals: [],
    recentTrades: [],

    loadDummyData: () => {
        set({
            paperPnl: mockPaperSummary.pnl,
            paperPnlPct: mockPaperSummary.pnl_pct,
            paperCapital: mockPaperSummary.capital,
            paperTrades: mockPaperSummary.trades_today,
            paperWins: mockPaperSummary.wins,
            paperLosses: mockPaperSummary.losses,
            livePnl: mockLiveSummary.pnl,
            livePnlPct: mockLiveSummary.pnl_pct,
            liveCapital: mockLiveSummary.capital,
            liveTrades: mockLiveSummary.trades_today,
            liveWins: mockLiveSummary.wins,
            liveLosses: mockLiveSummary.losses,
            paperPositions: mockPositions.filter(p => p.mode === 'paper'),
            livePositions: mockPositions.filter(p => p.mode === 'live'),
            recentSignals: mockSignals,
            recentTrades: mockRecentTrades,
        });
        // Simulate live updates when in dummy mode
        useAppStore.getState();
    },

    handleWsMessage: (event, data) => {
        switch (event) {
            case 'pnl_update': {
                const d = data as WsPnlUpdate;
                set({
                    paperPnl: d.paper_pnl,
                    paperPnlPct: d.paper_pnl_pct,
                    paperCapital: d.paper_capital,
                    livePnl: d.live_pnl,
                    livePnlPct: d.live_pnl_pct,
                    liveCapital: d.live_capital,
                });
                break;
            }
            case 'trade_executed': {
                const d = data as WsTradeExecuted;
                const newTrade: RecentTrade = {
                    id: d.trade_id,
                    time: new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }),
                    symbol: d.symbol,
                    side: d.side,
                    price: d.price,
                    strategy: d.strategy as 'orb' | 'vwap' | 'momentum' | 'scalp',
                    mode: d.mode,
                };
                set((s) => ({ recentTrades: [newTrade, ...s.recentTrades.slice(0, 4)] }));
                break;
            }
            case 'position_update': {
                const d = data as WsPositionUpdate;
                set((s) => {
                    const updatePos = (positions: Position[]) =>
                        positions.map(p =>
                            p.symbol === d.symbol && p.mode === d.mode
                                ? { ...p, current_price: d.current_price, pnl: d.pnl, pnl_pct: d.pnl_pct }
                                : p
                        );
                    return {
                        paperPositions: d.mode === 'paper' ? updatePos(s.paperPositions) : s.paperPositions,
                        livePositions: d.mode === 'live' ? updatePos(s.livePositions) : s.livePositions,
                    };
                });
                break;
            }
            case 'signal_generated': {
                const d = data as WsSignalGenerated;
                const sig: Signal = {
                    id: `sig_${Date.now()}`,
                    time: new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }),
                    symbol: d.symbol,
                    strategy: d.strategy as 'orb' | 'vwap' | 'momentum' | 'scalp',
                    action: d.action,
                    price: d.price,
                    confidence: d.confidence,
                    reason: d.reason,
                    mode: 'paper',
                };
                set((s) => ({ recentSignals: [sig, ...s.recentSignals.slice(0, 9)] }));
                break;
            }
            case 'risk_alert': {
                const d = data as WsRiskAlert;
                useAppStore.getState().setRiskAlert(d.message);
                break;
            }
            case 'market_status': {
                const d = data as WsMarketStatus;
                useAppStore.getState().setMarketStatus(d.status as 'pre-market' | 'open' | 'closed');
                break;
            }
        }
    },
}));
