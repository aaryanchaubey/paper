import { useQuery } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import { mockDailyPnL, mockPaperSummary, mockLiveSummary } from '@/data/mock';

export function useDashboardSummary() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['dashboard', 'summary'],
        queryFn: async () => {
            if (isDummyData) return { paper: mockPaperSummary, live: mockLiveSummary };
            const res = await api.get('/dashboard/summary');
            return res.data;
        },
        refetchInterval: isDummyData ? false : 5000,
        staleTime: isDummyData ? Infinity : 4000,
    });
}

export function useDailyPnLHistory() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['dashboard', 'daily-history'],
        queryFn: async () => {
            if (isDummyData) return mockDailyPnL;
            const res = await api.get('/dashboard/daily-history');
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 30000,
    });
}
