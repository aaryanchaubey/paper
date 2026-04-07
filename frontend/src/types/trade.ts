// LLM Review (kept here to avoid circular import)
export interface LLMTradeReview {
    verdict: 'GOOD' | 'BAD' | 'NEUTRAL';
    what_worked?: string;
    improvement?: string;
    pattern?: string;
    score?: number;
}

// Trade Types
export type TradeSide = 'BUY' | 'SELL';
export type TradeStatus = 'OPEN' | 'CLOSED' | 'SL_HIT' | 'TARGET_HIT' | 'CANCELLED';
export type TradeMode = 'paper' | 'live';
export type StrategyName = 'orb' | 'vwap' | 'momentum' | 'scalp';

export interface Trade {
    id: string;
    mode: TradeMode;
    symbol: string;
    strategy: StrategyName;
    side: TradeSide;
    quantity: number;
    entry_price: number;
    exit_price?: number;
    current_price?: number;
    pnl?: number;
    pnl_pct?: number;
    net_pnl?: number;
    brokerage?: number;
    status: TradeStatus;
    signal_reason?: string;
    signal_confidence?: number;
    stop_loss?: number;
    target?: number;
    entry_time: string;
    exit_time?: string;
    llm_review?: LLMTradeReview;
}

export interface Position {
    symbol: string;
    mode: TradeMode;
    side: TradeSide;
    quantity: number;
    entry_price: number;
    current_price: number;
    pnl: number;
    pnl_pct: number;
    stop_loss?: number;
    target?: number;
    strategy: StrategyName;
    trade_id: string;
}

export interface PnLSummary {
    pnl: number;
    pnl_pct: number;
    capital: number;
    trades_today: number;
    wins: number;
    losses: number;
    open_positions: number;
}

export interface DailyPnL {
    date: string;
    paper_pnl_pct: number;
    live_pnl_pct: number;
    paper_capital: number;
    live_capital: number;
}

export interface RecentTrade {
    id: string;
    time: string;
    symbol: string;
    side: TradeSide;
    price: number;
    strategy: StrategyName;
    mode: TradeMode;
    pnl?: number;
}
