// Analytics API response types

export interface PerformanceMetrics {
    total_trades: number;
    win_count: number;
    loss_count: number;
    win_rate: number;
    gross_profit: number;
    gross_loss: number;
    net_pnl: number;
    avg_win: number;
    avg_loss: number;
    risk_reward_ratio: number;
    profit_factor: number | null;
    expectancy: number;
    sharpe_ratio: number;
    sortino_ratio: number;
    calmar_ratio: number;
    max_drawdown_pct: number;
    max_drawdown_duration_days: number;
    recovery_factor: number;
}

export interface StreakData {
    total_trades: number;
    current_streak: 'W' | 'L' | '';
    current_streak_length: number;
    longest_win_streak: number;
    longest_loss_streak: number;
    tilt_detected: boolean;
    strategy_streaks: Record<string, {
        longest_win: number;
        longest_loss: number;
        current: string;
        current_length: number;
    }>;
}

export interface HourlyBucket {
    hour: string;
    pnl: number;
    trades: number;
    wins: number;
    avg_pnl: number;
}

export interface DailyBucket {
    day: string;
    pnl: number;
    trades: number;
    wins: number;
    avg_pnl: number;
}

export interface TimeAnalysis {
    total_trades: number;
    hourly: HourlyBucket[];
    daily: DailyBucket[];
    best_hour: string | null;
    worst_hour: string | null;
    best_day: string | null;
    worst_day: string | null;
}

export interface SymbolStats {
    symbol: string;
    sector: string;
    pnl: number;
    trades: number;
    wins: number;
    losses: number;
    win_rate: number;
}

export interface SectorStats {
    sector: string;
    pnl: number;
    trades: number;
    win_rate: number;
}

export interface SymbolBreakdown {
    total_trades: number;
    symbols: SymbolStats[];
    sectors: SectorStats[];
    best_symbol: string | null;
    worst_symbol: string | null;
}

export interface StrategyMetrics {
    strategy: string;
    total_trades: number;
    win_rate: number;
    net_pnl: number;
    avg_pnl: number;
    profit_factor: number | null;
    sharpe_ratio: number;
    max_drawdown_pct: number;
    avg_win: number;
    avg_loss: number;
}

export interface StrategyComparison {
    strategies: StrategyMetrics[];
    correlation: Record<string, Record<string, number>>;
}

export interface ChargesBreakdown {
    brokerage: number;
    stt: number;
    exchange_charges: number;
    gst: number;
    sebi_fee: number;
    stamp_duty: number;
    total_charges: number;
}

export interface ChargesResponse {
    period: string;
    total_trades: number;
    total_turnover: number;
    gross_pnl: number;
    net_after_charges: number;
    charges: ChargesBreakdown;
    charges_as_pct_of_turnover: number;
    charges_as_pct_of_profit: number | null;
}

export interface TaxEstimate {
    fy: string;
    total_trades: number;
    intraday_pnl: number;
    intraday_turnover: number;
    turnover_crore: number;
    profit_pct_of_turnover: number;
    classification: string;
    tax_audit_required: boolean;
    tax_audit_reason: string;
    estimated_tax_at_30pct: number;
    advance_tax_schedule: Array<{
        date: string;
        pct: number;
        cumulative: number;
    }>;
    note: string;
}
