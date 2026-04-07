export type PaperProvider = 'internal' | 'dhan_paper' | 'kite_free';
export type LiveProvider = 'dhan' | 'shoonya' | 'zerodha';
export type LLMProvider = 'litellm' | 'anthropic' | 'openai' | 'deepseek' | 'gemini' | 'mistral';
export type DatabaseType = 'postgresql' | 'sqlite' | 'mysql';
export type MarketStatus = 'pre-market' | 'open' | 'closed';

export interface BrokerCredential {
    provider: string;
    mode: 'paper' | 'live';
    client_id?: string;
    access_token?: string;
    api_key?: string;
    api_secret?: string;
    connected?: boolean;
}

export interface LLMProviderConfig {
    provider: LLMProvider;
    model: string;
    api_key?: string;
    is_active: boolean;
    fallback_order: number;
}

export interface LLMUsageStats {
    tokens_today: number;
    cost_today: number;
    tokens_month: number;
    cost_month: number;
    provider: string;
    model: string;
}

export interface RiskSettings {
    daily_loss_limit_pct: number;
    max_positions: number;
    risk_per_trade_pct: number;
    max_capital_per_trade_pct: number;
    min_signal_confidence: number;
    daily_profit_target_pct: number;
    auto_close_eod: boolean;
}

export interface CapitalSettings {
    paper_capital: number;
    live_capital: number;
    monthly_topup: number;
    goal_target: number;
    goal_start_date: string;
}

export interface DatabaseSettings {
    db_type: DatabaseType;
    host: string;
    port: number;
    user: string;
    password: string;
    database: string;
    connection_string?: string;
}

export interface SystemSettings {
    scheduler_enabled: boolean;
    notifications_enabled: boolean;
    debug_mode: boolean;
    log_level: 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR';
    paper_provider: PaperProvider;
    live_provider: LiveProvider;
}

export interface Setting {
    key: string;
    value: string;
    type: 'string' | 'number' | 'boolean' | 'json';
    description?: string;
}
