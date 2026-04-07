import { useQuery } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import type {
    PerformanceMetrics,
    StreakData,
    TimeAnalysis,
    SymbolBreakdown,
    StrategyComparison,
    ChargesResponse,
    TaxEstimate,
} from '@/types/analytics';

export function usePerformanceMetrics(mode?: string, strategy?: string, days = 90) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<PerformanceMetrics>({
        queryKey: ['analytics', 'performance', mode, strategy, days],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (mode) params.set('mode', mode);
            if (strategy) params.set('strategy', strategy);
            params.set('days', String(days));
            const res = await api.get(`/analytics/performance?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 60000,
    });
}

export function useStreaks(mode?: string, days = 90) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<StreakData>({
        queryKey: ['analytics', 'streaks', mode, days],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (mode) params.set('mode', mode);
            params.set('days', String(days));
            const res = await api.get(`/analytics/streaks?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 30000,
    });
}

export function useTimeAnalysis(mode?: string, days = 90) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<TimeAnalysis>({
        queryKey: ['analytics', 'time-analysis', mode, days],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (mode) params.set('mode', mode);
            params.set('days', String(days));
            const res = await api.get(`/analytics/time-analysis?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 60000,
    });
}

export function useSymbolBreakdown(mode?: string, days = 90) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<SymbolBreakdown>({
        queryKey: ['analytics', 'symbol-breakdown', mode, days],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (mode) params.set('mode', mode);
            params.set('days', String(days));
            const res = await api.get(`/analytics/symbol-breakdown?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 60000,
    });
}

export function useStrategyComparison(mode?: string, days = 90) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<StrategyComparison>({
        queryKey: ['analytics', 'strategy-comparison', mode, days],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (mode) params.set('mode', mode);
            params.set('days', String(days));
            const res = await api.get(`/analytics/strategy-comparison?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 60000,
    });
}

export function useCharges(mode?: string, period = 'month') {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<ChargesResponse>({
        queryKey: ['analytics', 'charges', mode, period],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (mode) params.set('mode', mode);
            params.set('period', period);
            const res = await api.get(`/analytics/charges?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 60000,
    });
}

export function useTaxEstimate(fy?: string) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<TaxEstimate>({
        queryKey: ['analytics', 'tax-estimate', fy],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (fy) params.set('fy', fy);
            const res = await api.get(`/analytics/tax-estimate?${params}`);
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 300000,
    });
}
