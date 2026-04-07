import { useQuery, useMutation } from '@tanstack/react-query';
import api from '@/services/api';
import type {
    StrategyPickerResult,
    GreeksResult,
    PortfolioGreeksResult,
    IVAnalysisResult,
    StrikeResult,
    StrikeRangeResult,
    ExpiryResult,
    FuturesSizeResult,
    BasisResult,
    RiskValidateResult,
    ChainAnalysisResult,
} from '@/types/fo';

export function useStrategyPicker(regime?: string, vix?: number, bias?: string) {
    return useQuery<StrategyPickerResult>({
        queryKey: ['fo', 'strategy-picker', regime, vix, bias],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (regime) params.set('regime', regime);
            if (vix !== undefined) params.set('vix', String(vix));
            if (bias) params.set('bias', bias);
            const res = await api.get(`/fo/strategy-picker?${params}`);
            return res.data;
        },
        enabled: !!regime && vix !== undefined,
        staleTime: 30000,
    });
}

export function useStrategySpec(name?: string) {
    return useQuery({
        queryKey: ['fo', 'strategy-spec', name],
        queryFn: async () => {
            const res = await api.get(`/fo/strategy-spec/${name}`);
            return res.data;
        },
        enabled: !!name,
        staleTime: Infinity,
    });
}

export function useGreeks(params: {
    spot?: number; strike?: number; dte?: number; iv?: number;
    option_type?: string; lot_size?: number;
}) {
    return useQuery<GreeksResult>({
        queryKey: ['fo', 'greeks', params],
        queryFn: async () => {
            const qp = new URLSearchParams();
            qp.set('spot', String(params.spot));
            qp.set('strike', String(params.strike));
            qp.set('dte', String(params.dte));
            qp.set('iv', String(params.iv));
            if (params.option_type) qp.set('option_type', params.option_type);
            if (params.lot_size) qp.set('lot_size', String(params.lot_size));
            const res = await api.get(`/fo/greeks?${qp}`);
            return res.data;
        },
        enabled: !!(params.spot && params.strike && params.dte && params.iv),
        staleTime: 10000,
    });
}

export function usePortfolioGreeks() {
    return useMutation<PortfolioGreeksResult, Error, { positions: Record<string, unknown>[] }>({
        mutationFn: async (body) => {
            const res = await api.post('/fo/portfolio-greeks', body);
            return res.data;
        },
    });
}

export function useIVAnalysis(currentIv?: number, high52w?: number, low52w?: number) {
    return useQuery<IVAnalysisResult>({
        queryKey: ['fo', 'iv-analysis', currentIv, high52w, low52w],
        queryFn: async () => {
            const params = new URLSearchParams();
            params.set('current_iv', String(currentIv));
            params.set('iv_high_52w', String(high52w));
            params.set('iv_low_52w', String(low52w));
            const res = await api.get(`/fo/iv-analysis?${params}`);
            return res.data;
        },
        enabled: currentIv !== undefined && high52w !== undefined && low52w !== undefined,
        staleTime: 30000,
    });
}

export function useExpiry(symbol?: string) {
    return useQuery<ExpiryResult>({
        queryKey: ['fo', 'expiry', symbol],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (symbol) params.set('symbol', symbol);
            const res = await api.get(`/fo/expiry?${params}`);
            return res.data;
        },
        enabled: !!symbol,
        staleTime: 60000,
    });
}

export function useStrikeRange(spotPrice?: number, symbol?: string, numStrikes?: number) {
    return useQuery<StrikeRangeResult>({
        queryKey: ['fo', 'strike-range', spotPrice, symbol, numStrikes],
        queryFn: async () => {
            const params = new URLSearchParams();
            params.set('spot_price', String(spotPrice));
            if (symbol) params.set('symbol', symbol);
            if (numStrikes) params.set('num_strikes', String(numStrikes));
            const res = await api.get(`/fo/strike-range?${params}`);
            return res.data;
        },
        enabled: !!spotPrice,
        staleTime: 10000,
    });
}

export function useFuturesSize(params: {
    fo_capital?: number; spot_price?: number; symbol?: string;
}) {
    return useQuery<FuturesSizeResult>({
        queryKey: ['fo', 'futures-size', params],
        queryFn: async () => {
            const qp = new URLSearchParams();
            qp.set('fo_capital', String(params.fo_capital));
            qp.set('spot_price', String(params.spot_price));
            qp.set('symbol', params.symbol || '');
            const res = await api.get(`/fo/futures-size?${qp}`);
            return res.data;
        },
        enabled: !!(params.fo_capital && params.spot_price && params.symbol),
        staleTime: 10000,
    });
}

export function useBasis(spot?: number, futures?: number) {
    return useQuery<BasisResult>({
        queryKey: ['fo', 'basis', spot, futures],
        queryFn: async () => {
            const params = new URLSearchParams();
            params.set('spot', String(spot));
            params.set('futures', String(futures));
            const res = await api.get(`/fo/basis?${params}`);
            return res.data;
        },
        enabled: spot !== undefined && futures !== undefined,
        staleTime: 10000,
    });
}

export function useRiskValidate() {
    return useMutation<RiskValidateResult, Error, {
        strategy_name: string; symbol: string; expiry: string;
        iv_rank?: number; required_margin?: number; is_overnight?: boolean;
    }>({
        mutationFn: async (body) => {
            const res = await api.post('/fo/risk-validate', body);
            return res.data;
        },
    });
}

export function useChainAnalysis() {
    return useMutation<ChainAnalysisResult, Error, { chain: Record<string, unknown>[] }>({
        mutationFn: async (body) => {
            const res = await api.post('/fo/chain-analysis', body);
            return res.data;
        },
    });
}
