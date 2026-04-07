import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface AppState {
    isDummyData: boolean;
    marketStatus: 'pre-market' | 'open' | 'closed';
    isConnected: boolean;
    riskAlertMessage: string | null;
    themeMode: 'light' | 'dark';
    themeColor: 'blue' | 'emerald' | 'rose' | 'amber';
    setDummyData: (val: boolean) => void;
    setMarketStatus: (status: 'pre-market' | 'open' | 'closed') => void;
    setConnected: (val: boolean) => void;
    setRiskAlert: (msg: string | null) => void;
    setThemeMode: (mode: 'light' | 'dark') => void;
    setThemeColor: (color: 'blue' | 'emerald' | 'rose' | 'amber') => void;
}

export const useAppStore = create<AppState>()(
    persist(
        (set) => ({
            isDummyData: true,
            marketStatus: 'open',
            isConnected: false,
            riskAlertMessage: null,
            themeMode: 'dark',
            themeColor: 'blue',
            setDummyData: (val) => set({ isDummyData: val }),
            setMarketStatus: (status) => set({ marketStatus: status }),
            setConnected: (val) => set({ isConnected: val }),
            setRiskAlert: (msg) => set({ riskAlertMessage: msg }),
            setThemeMode: (mode) => set({ themeMode: mode }),
            setThemeColor: (color) => set({ themeColor: color }),
        }),
        {
            name: 'antigravity-settings',
            partialize: (s) => ({
                isDummyData: s.isDummyData,
                themeMode: s.themeMode,
                themeColor: s.themeColor,
            }),
        }
    )
);
