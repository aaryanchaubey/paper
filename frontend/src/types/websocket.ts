export interface WsPnlUpdate {
    paper_pnl: number;
    paper_pnl_pct: number;
    paper_capital: number;
    live_pnl: number;
    live_pnl_pct: number;
    live_capital: number;
}

export interface WsTradeExecuted {
    trade_id: string;
    mode: 'paper' | 'live';
    symbol: string;
    side: 'BUY' | 'SELL';
    price: number;
    quantity: number;
    strategy: string;
}

export interface WsPositionUpdate {
    symbol: string;
    mode: 'paper' | 'live';
    current_price: number;
    entry_price: number;
    pnl: number;
    pnl_pct: number;
}

export interface WsSignalGenerated {
    symbol: string;
    strategy: string;
    action: 'BUY' | 'SELL';
    price: number;
    confidence: number;
    reason: string;
}

export interface WsRiskAlert {
    type: string;
    message: string;
    severity: 'info' | 'warning' | 'critical';
}

export interface WsMarketStatus {
    status: 'pre-market' | 'open' | 'closed';
    time: string;
}

export type WsEventType =
    | 'pnl_update'
    | 'trade_executed'
    | 'position_update'
    | 'signal_generated'
    | 'risk_alert'
    | 'market_status';

export interface WsMessage {
    event: WsEventType;
    data: WsPnlUpdate | WsTradeExecuted | WsPositionUpdate | WsSignalGenerated | WsRiskAlert | WsMarketStatus;
}

export type { LLMTradeReview } from './trade';

export interface DailyBriefing {
    date: string;
    mood: 'Bullish' | 'Bearish' | 'Neutral';
    expected_range_low: number;
    expected_range_high: number;
    support_level: number;
    resistance_level: number;
    sectors_to_watch: string[];
    stocks_to_watch: string[];
    summary: string;
}

export interface SentimentResult {
    symbol: string;
    sentiment: 'Bullish' | 'Bearish' | 'Neutral';
    confidence: number;
    key_factors: string[];
}
