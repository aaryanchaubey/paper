// Quant Research module types

export interface FactorRanking {
    symbol: string;
    score: number;
}

export interface FactorRankingsResult {
    status: string;
    factor: string;
    rankings: FactorRanking[];
    total: number;
}

export interface CompositeScore {
    symbol: string;
    score: number;
}

export interface CompositePortfolioResult {
    status: string;
    portfolio: string[];
    scores: CompositeScore[];
    total_universe: number;
}

export interface PairResult {
    symbol_a: string;
    symbol_b: string;
    correlation: number;
    hedge_ratio: number;
    half_life: number;
    is_fast_reverting: boolean;
}

export interface FindPairsResult {
    status: string;
    pairs: PairResult[];
    total_found: number;
}

export interface PairSignalResult {
    status: string;
    zscore: number;
    signal: string;
    hedge_ratio: number;
}

export interface RegimeFactorsResult {
    status: string;
    regime: string;
    vix: number;
    factors: string[];
    weights: Record<string, number>;
}

export interface RebalanceCheckResult {
    status: string;
    rebalance_needed: boolean;
}

export interface MLFeaturesResult {
    status: string;
    features: Record<string, number>;
}

export interface MLScoreResult {
    status: string;
    score: number;
    actionable: boolean;
    bias: string;
}

export interface RSISignalResult {
    status: string;
    signal: boolean;
    reason: string;
    side: string;
}

export interface BollingerSignalResult {
    status: string;
    signal: boolean;
    reason: string;
}

export interface GapFillResult {
    status: string;
    signal: boolean;
    details: {
        gap_pct?: number;
        target_50pct?: number;
        target_100pct?: number;
        reason?: string;
    };
}
