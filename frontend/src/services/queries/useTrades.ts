import { useQuery, useInfiniteQuery } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import { mockTrades } from '@/data/mock';
import type { Trade, TradeMode, TradeStatus } from '@/types/trade';
import type { StrategyName } from '@/types/trade';

interface TradeFilters {
    mode?: TradeMode | 'all';
    strategy?: StrategyName | 'all';
    status?: TradeStatus | 'all';
    from?: string;
    to?: string;
    symbol?: string;
}

export function useTrades(filters: TradeFilters = {}) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['trades', filters],
        queryFn: async () => {
            if (isDummyData) {
                let trades = [...mockTrades];
                if (filters.mode && filters.mode !== 'all') trades = trades.filter(t => t.mode === filters.mode);
                if (filters.strategy && filters.strategy !== 'all') trades = trades.filter(t => t.strategy === filters.strategy);
                if (filters.status && filters.status !== 'all') trades = trades.filter(t => t.status === filters.status);
                if (filters.symbol) trades = trades.filter(t => t.symbol.toLowerCase().includes(filters.symbol!.toLowerCase()));
                return { items: trades, total: trades.length, page: 1, pages: 1 };
            }
            const params = new URLSearchParams();
            if (filters.mode && filters.mode !== 'all') params.set('mode', filters.mode);
            if (filters.strategy && filters.strategy !== 'all') params.set('strategy', filters.strategy);
            if (filters.status && filters.status !== 'all') params.set('status', filters.status);
            if (filters.from) params.set('from', filters.from);
            if (filters.to) params.set('to', filters.to);
            if (filters.symbol) params.set('symbol', filters.symbol);
            const res = await api.get(`/trades?${params}`);
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 10000,
    });
}

export function useTradeDetail(id: string) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['trade', id],
        queryFn: async () => {
            if (isDummyData) return mockTrades.find(t => t.id === id) as Trade;
            const res = await api.get(`/trades/${id}`);
            return res.data as Trade;
        },
        enabled: !!id,
        staleTime: 60000,
    });
}
