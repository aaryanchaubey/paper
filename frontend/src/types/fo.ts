// F&O module types

export interface StrategySpec {
    legs: [string, string, string][];
    rationale: string;
    max_loss: string;
    max_gain: string;
    delta_target: number;
    iv_condition: string | null;
    exit_rule: string;
}

export interface StrategyPickerResult {
    status: string;
    strategy: string | null;
    spec: StrategySpec | null;
    message?: string;
}

export interface GreeksResult {
    status: string;
    greeks: {
        delta: number;
        gamma: number;
        theta: number;
        vega: number;
    };
}

export interface PortfolioGreeksResult {
    status: string;
    per_leg: { delta: number; gamma: number; theta: number; vega: number }[];
    portfolio: { delta: number; gamma: number; theta: number; vega: number };
}

export interface IVAnalysisResult {
    status: string;
    iv_rank: number;
    regime: string;
    bias: string;
    current_iv: number;
    iv_high_52w: number;
    iv_low_52w: number;
}

export interface StrikeResult {
    status: string;
    strike: number;
    position: string;
    symbol: string;
}

export interface StrikeRangeResult {
    status: string;
    atm: number;
    strikes: number[];
    symbol: string;
}

export interface ExpiryResult {
    status: string;
    weekly_expiry: string;
    weekly_dte: number;
    monthly_expiry: string;
    monthly_dte: number;
    symbol: string;
}

export interface FuturesSizeResult {
    status: string;
    lots: number;
    lot_size: number;
    quantity: number;
    margin_required: number;
    contract_value: number;
}

export interface BasisResult {
    status: string;
    basis_absolute: number;
    basis_pct: number;
    is_contango: boolean;
}

export interface RiskValidateResult {
    status: string;
    approved: boolean;
    reason: string;
    alerts: string[] | null;
}

export interface ChainAnalysisResult {
    status: string;
    pcr: number;
    max_pain: number;
    support: number[];
    resistance: number[];
    iv_skew: number;
    total_ce_oi: number;
    total_pe_oi: number;
}
