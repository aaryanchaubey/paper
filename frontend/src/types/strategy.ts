import type { StrategyName, TradeMode } from './trade';

export interface StrategyParams {
    [key: string]: number | boolean | string;
}

export interface StrategyStats {
    total_trades: number;
    wins: number;
    losses: number;
    win_rate: number;
    paper_pnl: number;
    live_pnl: number;
    avg_pnl_pct: number;
}

export interface Strategy {
    name: StrategyName;
    display_name: string;
    description: string;
    paper_enabled: boolean;
    live_enabled: boolean;
    params: StrategyParams;
    stats: StrategyStats;
}

export interface Signal {
    id: string;
    time: string;
    symbol: string;
    strategy: StrategyName;
    action: 'BUY' | 'SELL';
    price: number;
    confidence: number;
    reason: string;
    stop_loss?: number;
    target?: number;
    mode: TradeMode;
}

export interface BacktestResult {
    strategy: StrategyName;
    period: string;
    total_trades: number;
    win_rate: number;
    total_pnl: number;
    max_drawdown: number;
    sharpe_ratio: number;
    trades: Array<{
        date: string;
        symbol: string;
        pnl: number;
        pnl_pct: number;
    }>;
}
