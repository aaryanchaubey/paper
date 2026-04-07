// Backtest POC 08 types

export interface BacktestReportResult {
    status: string;
    report: {
        strategy_name: string;
        period: string;
        total_trades: number;
        win_rate: number;
        total_return_pct: number;
        cagr_pct: number;
        alpha: number;
        sharpe_ratio: number;
        sortino_ratio: number;
        calmar_ratio: number;
        max_drawdown_pct: number;
        profit_factor: number;
        expectancy: number;
        win_loss_ratio: number;
        max_consecutive_losses: number;
        walk_forward_efficiency: number;
        parameter_sensitivity: string;
        monte_carlo: MonteCarloData | null;
        approved_for_live: boolean;
        rejection_reasons: string[];
        total_costs: number;
    };
}

export interface MonteCarloData {
    num_simulations: number;
    median_return: number;
    var_95: number;
    var_99: number;
    probability_loss: number;
    best_case: number;
    worst_case: number;
}

export interface MonteCarloResult {
    status: string;
    monte_carlo: MonteCarloData;
    drawdown_distribution: {
        median_dd: number;
        dd_95: number;
        worst_dd: number;
    };
}

export interface WalkForwardWindow {
    window_id: number;
    train_start: string;
    train_end: string;
    test_start: string;
    test_end: string;
}

export interface WalkForwardResult {
    status: string;
    windows: WalkForwardWindow[];
    total_windows: number;
}

export interface ApprovalCheck {
    metric: string;
    value: number;
    threshold: number;
    op: string;
    passed: boolean;
}

export interface ApprovalResult {
    status: string;
    approved: boolean;
    rejection_reasons: string[];
    checks: ApprovalCheck[];
}

export interface CostEstimateResult {
    status: string;
    brokerage: number;
    stt: number;
    exchange_charges: number;
    sebi_fees: number;
    gst: number;
    stamp_duty: number;
    total: number;
    cost_pct_of_turnover: number;
}

export interface OverfittingResult {
    status: string;
    overfitting_risk: string;
    dof_risk: string;
    dof_ratio: number;
    param_sensitivity: string;
    param_cv: number;
    combined_score: string;
    wfe: number;
}
