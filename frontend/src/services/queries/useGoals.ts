import { useQuery } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import { mockGoal, mockMilestones, mockProjections, mockCapitalHistory } from '@/data/mock';

export function useGoal() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['goals'],
        queryFn: async () => {
            if (isDummyData) return { goal: mockGoal, milestones: mockMilestones };
            const res = await api.get('/goals');
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 60000,
    });
}

export function useGoalProjection(dailyReturn = 0.15) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['goals', 'projection', dailyReturn],
        queryFn: async () => {
            if (isDummyData) return mockProjections;
            const res = await api.get(`/goals/projection?daily_return=${dailyReturn}`);
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 300000,
    });
}

export function useCapitalHistory() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['goals', 'capital-history'],
        queryFn: async () => {
            if (isDummyData) return mockCapitalHistory;
            const res = await api.get('/goals/capital-history');
            return res.data;
        },
        staleTime: isDummyData ? Infinity : 60000,
    });
}
