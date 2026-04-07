import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import { mockStrategies, mockSignals } from '@/data/mock';
import type { Strategy } from '@/types/strategy';

export function useStrategies() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['strategies'],
        queryFn: async () => {
            if (isDummyData) return mockStrategies;
            const res = await api.get('/strategies');
            return res.data as Strategy[];
        },
        staleTime: isDummyData ? Infinity : 30000,
    });
}

export function useStrategySignals(name: string) {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery({
        queryKey: ['strategies', name, 'signals'],
        queryFn: async () => {
            if (isDummyData) return mockSignals.filter(s => s.strategy === name);
            const res = await api.get(`/strategies/${name}/signals`);
            return res.data;
        },
        refetchInterval: isDummyData ? false : 10000,
        staleTime: isDummyData ? Infinity : 9000,
    });
}

export function useToggleStrategy() {
    const qc = useQueryClient();
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useMutation({
        mutationFn: async ({ name, mode, enabled }: { name: string; mode: 'paper' | 'live'; enabled: boolean }) => {
            if (isDummyData) return { [mode + '_enabled']: enabled };
            const res = await api.put(`/strategies/${name}/toggle`, { mode, enabled });
            return res.data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: ['strategies'] }),
        onError: (err: Error) => {
            console.error('Strategy toggle failed:', err.message);
            useAppStore.getState().setRiskAlert(`Failed to toggle strategy: ${err.message}`);
        },
    });
}

export function useUpdateStrategyParams() {
    const qc = useQueryClient();
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useMutation({
        mutationFn: async ({ name, params }: { name: string; params: Record<string, unknown> }) => {
            if (isDummyData) return { name, params };
            const res = await api.put(`/strategies/${name}/params`, { params });
            return res.data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: ['strategies'] }),
        onError: (err: Error) => {
            console.error('Strategy params update failed:', err.message);
            useAppStore.getState().setRiskAlert(`Failed to update params: ${err.message}`);
        },
    });
}
