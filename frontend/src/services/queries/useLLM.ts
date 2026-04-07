import { useQuery, useMutation } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import { mockDailyBriefing, mockLLMUsage, mockTrades } from '@/data/mock';

export function useDailyBriefing() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['llm', 'briefing'],
        queryFn: async () => {
            if (isDummyData) return mockDailyBriefing;
            const res = await api.get('/llm/daily-briefing');
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 3600000, // 1 hour
    });
}

export function useLLMUsage() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['llm', 'usage'],
        queryFn: async () => {
            if (isDummyData) return mockLLMUsage;
            const res = await api.get('/llm/usage');
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 60000,
    });
}

export function useTradeReviews() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['llm', 'trade-reviews'],
        queryFn: async () => {
            if (isDummyData) return mockTrades.filter(t => t.llm_review).slice(0, 5);
            const res = await api.get('/llm/trade-reviews');
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 60000,
    });
}

export function useAnalyzeSentiment() {
    return useMutation({
        mutationFn: async ({ symbol, news }: { symbol: string; news: string[] }) => {
            const isDummyData = useAppStore.getState().isDummyData;
            if (isDummyData) {
                await new Promise(r => setTimeout(r, 1200));
                return {
                    symbol,
                    sentiment: Math.random() > 0.4 ? 'Bullish' : 'Bearish',
                    confidence: Math.round(60 + Math.random() * 30),
                    key_factors: ['Earnings beat expectations', 'Strong volume on breakout', 'Positive sector momentum'],
                };
            }
            const res = await api.post('/llm/sentiment', { symbol, news });
            return res.data;
        },
    });
}
