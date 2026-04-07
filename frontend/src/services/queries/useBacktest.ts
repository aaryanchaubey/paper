import { useQuery, useMutation } from '@tanstack/react-query';
import api from '@/services/api';
import type { BacktestResult } from '@/types/strategy';
import type {
    BacktestReportResult,
    MonteCarloResult,
    WalkForwardResult,
    ApprovalResult,
    CostEstimateResult,
    OverfittingResult,
} from '@/types/backtest';

export interface BacktestRequest {
    strategy: string;
    symbols: string[];
    start_date?: string;
    end_date?: string;
    initial_capital?: number;
    slippage_pct?: number;
    params?: Record<string, unknown>;
}

export interface BacktestRunResult extends BacktestResult {
    id: string;
    symbols: string[];
    initial_capital: number;
    final_capital: number;
    avg_pnl: number;
    profit_factor: number | null;
    equity_curve: Array<{ date: string; equity: number }>;
    monthly_returns: Array<{ month: string; pnl: number }>;
}

export function useRunBacktest() {
    return useMutation<BacktestRunResult, Error, BacktestRequest>({
        mutationFn: async (body) => {
            const res = await api.post('/backtest/run', body);
            return res.data;
        },
    });
}

export function useBacktestResult(resultId: string) {
    return useQuery<BacktestRunResult>({
        queryKey: ['backtest', 'result', resultId],
        queryFn: async () => {
            const res = await api.get(`/backtest/results/${resultId}`);
            return res.data;
        },
        enabled: !!resultId,
        staleTime: Infinity,
    });
}

export function useBacktestHistory() {
    return useQuery<Array<{
        id: string;
        strategy: string;
        symbols: string[];
        period: string;
        total_trades: number;
        total_pnl: number;
        win_rate: number;
        sharpe_ratio: number;
        max_drawdown_pct: number;
    }>>({
        queryKey: ['backtest', 'history'],
        queryFn: async () => {
            const res = await api.get('/backtest/history');
            return res.data;
        },
        staleTime: 10000,
    });
}

// ---------------------------------------------------------------------------
// POC 08 — Advanced Backtest Hooks
// ---------------------------------------------------------------------------
export function useGenerateReport() {
    return useMutation<BacktestReportResult, Error, {
        strategy_name: string; trades: Record<string, unknown>[];
        initial_capital?: number; mc_simulations?: number;
        benchmark_return_pct?: number; num_params?: number;
        sharpe_grid?: number[];
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/backtest/report', body);
            return res.data;
        },
    });
}

export function useMonteCarlo() {
    return useMutation<MonteCarloResult, Error, {
        trade_returns: number[]; num_simulations?: number;
        num_trades?: number; starting_capital?: number; seed?: number;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/backtest/monte-carlo', body);
            return res.data;
        },
    });
}

export function useWalkForward() {
    return useMutation<WalkForwardResult, Error, {
        data_start: string; data_end: string;
        train_months?: number; test_months?: number; step_months?: number;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/backtest/walk-forward', body);
            return res.data;
        },
    });
}

export function useApprovalGate() {
    return useMutation<ApprovalResult, Error, { metrics: Record<string, number> }>({
        mutationFn: async (body) => {
            const res = await api.post('/backtest/approval', body);
            return res.data;
        },
    });
}

export function useCostEstimate(entryPrice?: number, exitPrice?: number, quantity?: number, tradeType?: string) {
    return useQuery<CostEstimateResult>({
        queryKey: ['backtest', 'cost-estimate', entryPrice, exitPrice, quantity, tradeType],
        queryFn: async () => {
            const params = new URLSearchParams();
            params.set('entry_price', String(entryPrice));
            params.set('exit_price', String(exitPrice));
            if (quantity) params.set('quantity', String(quantity));
            if (tradeType) params.set('trade_type', tradeType);
            const res = await api.get(`/backtest/cost-estimate?${params}`);
            return res.data;
        },
        enabled: entryPrice !== undefined && exitPrice !== undefined,
        staleTime: 30000,
    });
}

export function useOverfittingCheck() {
    return useMutation<OverfittingResult, Error, {
        is_sharpe: number; oos_sharpe: number;
        num_params?: number; num_trades?: number; sharpe_grid?: number[];
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/backtest/overfitting-check', body);
            return res.data;
        },
    });
}
