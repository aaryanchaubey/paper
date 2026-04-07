export interface Goal {
    target_amount: number;
    start_date: string;
    paper_capital: number;
    live_capital: number;
    paper_progress_pct: number;
    live_progress_pct: number;
    days_trading: number;
    daily_avg_return: number;
    monthly_topup: number;
    projected_completion_date: string;
}

export interface GoalMilestone {
    amount: number;
    label: string;
    achieved: boolean;
    achieved_date?: string;
}

export interface MonthlyProjection {
    month: number;
    date: string;
    conservative: number;   // 0.10% daily
    target: number;         // 0.15% daily
    optimistic: number;     // 0.20% daily
}

export interface CapitalHistory {
    date: string;
    paper_capital: number;
    live_capital: number;
    combined_capital: number;
}
