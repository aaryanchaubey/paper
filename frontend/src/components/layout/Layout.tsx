import { useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import Sidebar from './Sidebar';
import Header from './Header';
import { useAppStore } from '@/store/useAppStore';

export default function Layout() {
    const themeMode = useAppStore(s => s.themeMode);
    const themeColor = useAppStore(s => s.themeColor);

    useEffect(() => {
        const root = document.documentElement;
        root.setAttribute('data-theme-mode', themeMode);
        root.setAttribute('data-theme-color', themeColor);
    }, [themeMode, themeColor]);

    return (
        <div className="flex h-screen bg-background text-text-primary">
            <Sidebar />
            <div className="flex flex-col flex-1 overflow-hidden">
                <Header />
                <main className="flex-1 overflow-y-auto p-6">
                    <Outlet />
                </main>
            </div>
        </div>
    );
}
