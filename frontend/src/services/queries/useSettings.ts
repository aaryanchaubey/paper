import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '@/services/api';
import { useAppStore } from '@/store/useAppStore';
import type { Setting } from '@/types/settings';

export function useSettings() {
    const isDummyData = useAppStore((s) => s.isDummyData);
    return useQuery<Setting[]>({
        queryKey: ['settings'],
        queryFn: async () => {
            const res = await api.get('/settings');
            return res.data;
        },
        enabled: !isDummyData,
        staleTime: 30000,
    });
}

export function useUpdateSetting() {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async ({ key, value }: { key: string; value: string }) => {
            const res = await api.put(`/settings/${key}`, { value });
            return res.data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
        onError: (err: Error) => {
            import('@/store/useAppStore').then(m => m.useAppStore.getState().setRiskAlert(`Setting update failed: ${err.message}`));
        },
    });
}

export function useUpdateBrokerConfig() {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async ({ mode, provider, credentials }: {
            mode: 'paper' | 'live';
            provider: string;
            credentials: Record<string, string>;
        }) => {
            const res = await api.put(`/settings/broker/${mode}`, { provider, credentials });
            return res.data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
        onError: (err: Error) => {
            import('@/store/useAppStore').then(m => m.useAppStore.getState().setRiskAlert(`Broker config failed: ${err.message}`));
        },
    });
}

export function useTestBrokerConnection() {
    return useMutation({
        mutationFn: async ({ mode, provider }: { mode: string; provider: string }) => {
            const res = await api.post('/settings/broker/test', { mode, provider });
            return res.data;
        },
    });
}

export function useUpdateTelegramConfig() {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async (config: { bot_token: string; chat_id: string; enabled: boolean }) => {
            const res = await api.put('/settings/telegram', config);
            return res.data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
    });
}

export function useTestTelegram() {
    return useMutation({
        mutationFn: async () => {
            const res = await api.post('/settings/telegram/test');
            return res.data;
        },
    });
}
