import { useQuery, useMutation } from '@tanstack/react-query';
import api from '@/services/api';
import type {
    FactorRankingsResult,
    CompositePortfolioResult,
    FindPairsResult,
    PairSignalResult,
    RegimeFactorsResult,
    RebalanceCheckResult,
    MLFeaturesResult,
    MLScoreResult,
    RSISignalResult,
    BollingerSignalResult,
    GapFillResult,
} from '@/types/quant';

// Factor hooks
export function useFactorRankings() {
    return useMutation<FactorRankingsResult, Error, {
        factor: string; stocks: string[]; scores: number[]; top_n?: number;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/quant/factor-rankings', body);
            return res.data;
        },
    });
}

export function useCompositePortfolio() {
    return useMutation<CompositePortfolioResult, Error, {
        stocks: string[]; factor_scores: Record<string, number[]>;
        factor_weights: Record<string, number>; top_n?: number;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/quant/composite-portfolio', body);
            return res.data;
        },
    });
}

// Stat-arb hooks
export function useFindPairs() {
    return useMutation<FindPairsResult, Error, {
        symbols: string[]; prices: Record<string, number[]>;
        min_correlation?: number; max_half_life?: number;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/quant/find-pairs', body);
            return res.data;
        },
    });
}

export function usePairSignal() {
    return useMutation<PairSignalResult, Error, {
        prices_a: number[]; prices_b: number[];
        hedge_ratio?: number; z_entry?: number; z_exit?: number; lookback?: number;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/quant/pair-signal', body);
            return res.data;
        },
    });
}

// Regime hooks
export function useRegimeFactors(regime?: string, vix?: number) {
    return useQuery<RegimeFactorsResult>({
        queryKey: ['quant', 'regime-factors', regime, vix],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (regime) params.set('regime', regime);
            if (vix !== undefined) params.set('vix', String(vix));
            const res = await api.get(`/quant/regime-factors?${params}`);
            return res.data;
        },
        enabled: !!regime,
        staleTime: 30000,
    });
}

export function useRebalanceCheck(params: {
    current_regime?: string; previous_regime?: string;
    current_vix?: number; previous_vix?: number;
}) {
    return useQuery<RebalanceCheckResult>({
        queryKey: ['quant', 'rebalance-check', params],
        queryFn: async () => {
            const qp = new URLSearchParams();
            qp.set('current_regime', params.current_regime || '');
            qp.set('previous_regime', params.previous_regime || '');
            qp.set('current_vix', String(params.current_vix));
            qp.set('previous_vix', String(params.previous_vix));
            const res = await api.get(`/quant/rebalance-check?${qp}`);
            return res.data;
        },
        enabled: !!(params.current_regime && params.previous_regime),
        staleTime: 30000,
    });
}

// ML hooks
export function useMLFeatures() {
    return useMutation<MLFeaturesResult, Error, { prices: number[]; volumes?: number[] }>({
        mutationFn: async (body) => {
            const res = await api.post('/quant/ml-features', body);
            return res.data;
        },
    });
}

export function useMLScore() {
    return useMutation<MLScoreResult, Error, { features: Record<string, number>; bias?: string }>({
        mutationFn: async (body) => {
            const res = await api.post('/quant/ml-score', body);
            return res.data;
        },
    });
}

// Mean reversion hooks
export function useRSISignal(rsi?: number, return52w?: number, side?: string) {
    return useQuery<RSISignalResult>({
        queryKey: ['quant', 'mean-reversion', 'rsi', rsi, return52w, side],
        queryFn: async () => {
            const params = new URLSearchParams();
            params.set('rsi', String(rsi));
            params.set('return_52w', String(return52w));
            if (side) params.set('side', side);
            const res = await api.get(`/quant/mean-reversion/rsi?${params}`);
            return res.data;
        },
        enabled: rsi !== undefined && return52w !== undefined,
        staleTime: 10000,
    });
}

export function useBollingerSignal(params: {
    price?: number; lower_bb?: number; middle_bb?: number;
    volume?: number; avg_volume?: number;
}) {
    return useQuery<BollingerSignalResult>({
        queryKey: ['quant', 'mean-reversion', 'bb', params],
        queryFn: async () => {
            const qp = new URLSearchParams();
            qp.set('price', String(params.price));
            qp.set('lower_bb', String(params.lower_bb));
            qp.set('middle_bb', String(params.middle_bb));
            qp.set('volume', String(params.volume));
            qp.set('avg_volume', String(params.avg_volume));
            const res = await api.get(`/quant/mean-reversion/bb?${qp}`);
            return res.data;
        },
        enabled: !!(params.price && params.lower_bb && params.middle_bb),
        staleTime: 10000,
    });
}

export function useGapFillSignal(currentPrice?: number, prevClose?: number, sectorChangePct?: number) {
    return useQuery<GapFillResult>({
        queryKey: ['quant', 'mean-reversion', 'gap', currentPrice, prevClose, sectorChangePct],
        queryFn: async () => {
            const params = new URLSearchParams();
            params.set('current_price', String(currentPrice));
            params.set('prev_close', String(prevClose));
            if (sectorChangePct !== undefined) params.set('sector_change_pct', String(sectorChangePct));
            const res = await api.get(`/quant/mean-reversion/gap?${params}`);
            return res.data;
        },
        enabled: currentPrice !== undefined && prevClose !== undefined,
        staleTime: 10000,
    });
}
