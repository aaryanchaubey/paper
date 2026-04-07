import type { Trade, Position, DailyPnL, RecentTrade, PnLSummary } from '@/types/trade';
import type { Strategy, Signal } from '@/types/strategy';
import type { Goal, GoalMilestone, MonthlyProjection, CapitalHistory } from '@/types/goal';
import type { RiskSettings, CapitalSettings, DatabaseSettings, SystemSettings, LLMUsageStats } from '@/types/settings';
import type { DailyBriefing, LLMTradeReview } from '@/types/websocket';
import { subDays, format, addMonths } from 'date-fns';

const today = new Date();
const fmt = (d: Date) => format(d, 'yyyy-MM-dd');

// ── Daily P&L History (30 days) ──────────────────────────────────────────────
export const mockDailyPnL: DailyPnL[] = Array.from({ length: 30 }, (_, i) => {
    const d = subDays(today, 29 - i);
    const paperBase = (Math.random() - 0.35) * 0.6;
    const liveBase = (Math.random() - 0.38) * 0.4;
    return {
        date: fmt(d),
        paper_pnl_pct: Math.round(paperBase * 100) / 100,
        live_pnl_pct: Math.round(liveBase * 100) / 100,
        paper_capital: 10000 + i * 15 + Math.random() * 20,
        live_capital: 10000 + i * 10 + Math.random() * 15,
    };
});

// ── Paper + Live P&L Summary ─────────────────────────────────────────────────
export const mockPaperSummary: PnLSummary = {
    pnl: 45.50,
    pnl_pct: 0.45,
    capital: 10045.50,
    trades_today: 3,
    wins: 2,
    losses: 1,
    open_positions: 2,
};

export const mockLiveSummary: PnLSummary = {
    pnl: 23.00,
    pnl_pct: 0.23,
    capital: 10023.00,
    trades_today: 2,
    wins: 1,
    losses: 1,
    open_positions: 1,
};

// ── Positions ─────────────────────────────────────────────────────────────────
export const mockPositions: Position[] = [
    { symbol: 'RELIANCE', mode: 'paper', side: 'BUY', quantity: 2, entry_price: 2520.50, current_price: 2535.00, pnl: 29.00, pnl_pct: 0.58, stop_loss: 2490, target: 2580, strategy: 'orb', trade_id: 'TRD001' },
    { symbol: 'HDFCBANK', mode: 'paper', side: 'BUY', quantity: 3, entry_price: 1650.00, current_price: 1655.00, pnl: 15.00, pnl_pct: 0.30, stop_loss: 1630, target: 1690, strategy: 'vwap', trade_id: 'TRD002' },
    { symbol: 'INFY', mode: 'live', side: 'BUY', quantity: 5, entry_price: 1450.00, current_price: 1448.00, pnl: -10.00, pnl_pct: -0.14, stop_loss: 1430, target: 1480, strategy: 'momentum', trade_id: 'TRD003' },
];

// ── Recent Trades feed ────────────────────────────────────────────────────────
export const mockRecentTrades: RecentTrade[] = [
    { id: 'T1', time: '09:42', symbol: 'RELIANCE', side: 'BUY', price: 2520.50, strategy: 'orb', mode: 'paper' },
    { id: 'T2', time: '09:38', symbol: 'INFY', side: 'SELL', price: 1450.00, strategy: 'vwap', mode: 'paper', pnl: 18 },
    { id: 'T3', time: '09:31', symbol: 'HDFCBANK', side: 'BUY', price: 1650.00, strategy: 'vwap', mode: 'paper' },
    { id: 'T4', time: '09:21', symbol: 'TCS', side: 'SELL', price: 3850.00, strategy: 'orb', mode: 'live', pnl: -12 },
    { id: 'T5', time: '09:18', symbol: 'WIPRO', side: 'BUY', price: 580.00, strategy: 'momentum', mode: 'live' },
];

// ── Trades Table (50 records) ─────────────────────────────────────────────────
const symbols = ['RELIANCE', 'HDFCBANK', 'INFY', 'TCS', 'WIPRO', 'ICICIBANK', 'SBI', 'AXISBANK', 'BAJFINANCE', 'MARUTI'];
const strategies = ['orb', 'vwap', 'momentum'] as const;
const sides = ['BUY', 'SELL'] as const;

export const mockTrades: Trade[] = Array.from({ length: 50 }, (_, i) => {
    const side = sides[Math.floor(Math.random() * 2)];
    const strategy = strategies[Math.floor(Math.random() * 3)];
    const symbol = symbols[Math.floor(Math.random() * symbols.length)];
    const entryPrice = 500 + Math.random() * 3000;
    const pnlPct = (Math.random() - 0.4) * 3;
    const exitPrice = entryPrice * (1 + pnlPct / 100);
    const qty = Math.floor(Math.random() * 10) + 1;
    const pnl = (exitPrice - entryPrice) * qty * (side === 'SELL' ? -1 : 1);
    const isOpen = i < 3;
    const mode: 'paper' | 'live' = Math.random() > 0.4 ? 'paper' : 'live';
    const entryday = subDays(today, Math.floor(Math.random() * 30));
    const review: LLMTradeReview = pnl > 0
        ? { verdict: 'GOOD', what_worked: 'Clean breakout with volume confirmation', improvement: 'Could tighten stop-loss', pattern: 'Momentum continuation', score: 8 }
        : { verdict: 'BAD', what_worked: 'Followed signal correctly', improvement: 'Wait for RSI confirmation before entry', pattern: 'Failed breakout', score: 4 };
    return {
        id: `TRD${String(i + 1).padStart(3, '0')}`,
        mode,
        symbol,
        strategy,
        side,
        quantity: qty,
        entry_price: Math.round(entryPrice * 100) / 100,
        exit_price: isOpen ? undefined : Math.round(exitPrice * 100) / 100,
        current_price: isOpen ? Math.round(exitPrice * 100) / 100 : undefined,
        pnl: isOpen ? Math.round(pnl * 100) / 100 : Math.round(pnl * 100) / 100,
        pnl_pct: Math.round(pnlPct * 100) / 100,
        net_pnl: Math.round((pnl - 20) * 100) / 100,
        brokerage: 20,
        status: isOpen ? 'OPEN' : pnlPct > 0 ? (pnlPct > 1.5 ? 'TARGET_HIT' : 'CLOSED') : 'SL_HIT',
        stop_loss: Math.round(entryPrice * 0.985 * 100) / 100,
        target: Math.round(entryPrice * 1.025 * 100) / 100,
        signal_reason: `${strategy.toUpperCase()} breakout signal at ${symbol}`,
        signal_confidence: Math.round(60 + Math.random() * 30),
        entry_time: format(entryday, "yyyy-MM-dd'T'HH:mm:ss"),
        exit_time: isOpen ? undefined : format(new Date(entryday.getTime() + 7200000), "yyyy-MM-dd'T'HH:mm:ss"),
        llm_review: review,
    };
});

// ── Strategies ────────────────────────────────────────────────────────────────
export const mockStrategies: Strategy[] = [
    {
        name: 'orb',
        display_name: 'Opening Range Breakout',
        description: 'Trades breakouts from the first 15-minute candle range at market open',
        paper_enabled: true,
        live_enabled: false,
        params: { min_range_pct: 0.3, max_range_pct: 2.0, volume_multiplier: 1.5, target_multiplier: 2.0, orb_duration_min: 15 },
        stats: { total_trades: 23, wins: 13, losses: 10, win_rate: 0.565, paper_pnl: 234, live_pnl: 89, avg_pnl_pct: 0.42 },
    },
    {
        name: 'vwap',
        display_name: 'VWAP Reversion',
        description: 'Mean-reversion trades around the Volume Weighted Average Price',
        paper_enabled: true,
        live_enabled: true,
        params: { deviation_threshold: 0.5, rsi_period: 14, rsi_oversold: 35, rsi_overbought: 65, volume_confirm: true },
        stats: { total_trades: 31, wins: 18, losses: 13, win_rate: 0.581, paper_pnl: 312, live_pnl: 156, avg_pnl_pct: 0.35 },
    },
    {
        name: 'momentum',
        display_name: 'Momentum Scalper',
        description: 'High-frequency scalping based on price momentum and volume spikes',
        paper_enabled: false,
        live_enabled: false,
        params: { lookback_period: 5, momentum_threshold: 0.3, volume_spike_multiplier: 2.0, max_hold_min: 30, trailing_stop_pct: 0.25 },
        stats: { total_trades: 45, wins: 22, losses: 23, win_rate: 0.489, paper_pnl: 156, live_pnl: 0, avg_pnl_pct: 0.18 },
    },
];

// ── Live Signals ──────────────────────────────────────────────────────────────
export const mockSignals: Signal[] = [
    { id: 'SIG001', time: '09:42', symbol: 'RELIANCE', strategy: 'orb', action: 'BUY', price: 2520, confidence: 0.78, reason: 'ORB breakout above 2515. Range=0.8%. Volume 2.3x avg', stop_loss: 2490, target: 2580, mode: 'paper' },
    { id: 'SIG002', time: '09:38', symbol: 'HDFCBANK', strategy: 'vwap', action: 'SELL', price: 1650, confidence: 0.72, reason: 'Price 0.7% above VWAP, RSI 68 - overbought', stop_loss: 1665, target: 1625, mode: 'paper' },
    { id: 'SIG003', time: '09:31', symbol: 'INFY', strategy: 'momentum', action: 'BUY', price: 1448, confidence: 0.65, reason: 'Strong momentum +0.4% in 2min, volume spike 2.1x', stop_loss: 1430, target: 1475, mode: 'paper' },
    { id: 'SIG004', time: '09:18', symbol: 'TCS', strategy: 'orb', action: 'BUY', price: 3855, confidence: 0.81, reason: 'ORB breakout confirmed, volume 1.8x. Nifty IT strong', stop_loss: 3820, target: 3920, mode: 'live' },
];

// ── Goal Data ─────────────────────────────────────────────────────────────────
export const mockGoal: Goal = {
    target_amount: 10000000,
    start_date: '2026-02-24',
    paper_capital: 10045.50,
    live_capital: 10023.00,
    paper_progress_pct: 0.10,
    live_progress_pct: 0.10,
    days_trading: 1,
    daily_avg_return: 0.34,
    monthly_topup: 1000,
    projected_completion_date: '2034-06-15',
};

export const mockMilestones: GoalMilestone[] = [
    { amount: 50000, label: '₹50K', achieved: false },
    { amount: 100000, label: '₹1L', achieved: false },
    { amount: 500000, label: '₹5L', achieved: false },
    { amount: 1000000, label: '₹10L', achieved: false },
    { amount: 2500000, label: '₹25L', achieved: false },
    { amount: 5000000, label: '₹50L', achieved: false },
    { amount: 10000000, label: '₹1Cr', achieved: false },
    { amount: 50000000, label: '₹5Cr', achieved: false },
    { amount: 100000000, label: '₹10Cr', achieved: false },
];

export const mockProjections: MonthlyProjection[] = Array.from({ length: 61 }, (_, i) => ({
    month: i,
    date: format(addMonths(today, i), 'MMM yyyy'),
    conservative: Math.round(10000 * Math.pow(1 + 0.001 * 22, i) * (1 + (i > 0 ? 1000 * i / 10000 : 0)) * 100) / 100,
    target: Math.round(10000 * Math.pow(1 + 0.0015 * 22, i) * 100) / 100,
    optimistic: Math.round(10000 * Math.pow(1 + 0.002 * 22, i) * 100) / 100,
}));

export const mockCapitalHistory: CapitalHistory[] = Array.from({ length: 30 }, (_, i) => ({
    date: fmt(subDays(today, 29 - i)),
    paper_capital: 10000 + i * 15 + Math.random() * 10,
    live_capital: 10000 + i * 10 + Math.random() * 8,
    combined_capital: 20000 + i * 25 + Math.random() * 15,
}));

// ── Settings defaults ──────────────────────────────────────────────────────────
export const mockRiskSettings: RiskSettings = {
    daily_loss_limit_pct: 0.5,
    max_positions: 3,
    risk_per_trade_pct: 1.0,
    max_capital_per_trade_pct: 20,
    min_signal_confidence: 60,
    daily_profit_target_pct: 0.15,
    auto_close_eod: true,
};

export const mockCapitalSettings: CapitalSettings = {
    paper_capital: 10000,
    live_capital: 10000,
    monthly_topup: 1000,
    goal_target: 10000000,
    goal_start_date: '2026-02-24',
};

export const mockDatabaseSettings: DatabaseSettings = {
    db_type: 'postgresql',
    host: 'localhost',
    port: 5432,
    user: 'postgres',
    password: 'password',
    database: 'algo_trading',
};

export const mockSystemSettings: SystemSettings = {
    scheduler_enabled: true,
    notifications_enabled: false,
    debug_mode: false,
    log_level: 'INFO',
    paper_provider: 'internal',
    live_provider: 'dhan',
};

// ── LLM Data ──────────────────────────────────────────────────────────────────
export const mockDailyBriefing: DailyBriefing = {
    date: fmt(today),
    mood: 'Bullish',
    expected_range_low: 22400,
    expected_range_high: 22800,
    support_level: 22350,
    resistance_level: 22800,
    sectors_to_watch: ['IT', 'Banking', 'FMCG'],
    stocks_to_watch: ['RELIANCE', 'INFY', 'HDFCBANK'],
    summary: 'Strong global cues with US markets closing positive. Nifty IT index showing strong momentum. Banking sector expected to trade range-bound with key support at 22,350. Watch RELIANCE for breakout above 2,530.',
};

export const mockLLMUsage: LLMUsageStats = {
    tokens_today: 523,
    cost_today: 0.003,
    tokens_month: 45231,
    cost_month: 0.23,
    provider: 'LiteLLM',
    model: 'claude-opus-4-6',
};
