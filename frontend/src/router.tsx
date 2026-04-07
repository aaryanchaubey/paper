import { lazy, Suspense } from 'react';
import { createBrowserRouter, RouterProvider, Navigate } from 'react-router-dom';
import Layout from '@/components/layout/Layout';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import Dashboard from '@/pages/Dashboard';
import Login from '@/pages/Login';

// Code-split heavy pages (C2)
const GoalTracker = lazy(() => import('@/pages/GoalTracker'));
const Strategies = lazy(() => import('@/pages/Strategies'));
const Trades = lazy(() => import('@/pages/Trades'));
const Analytics = lazy(() => import('@/pages/Analytics'));
const Settings = lazy(() => import('@/pages/Settings'));
const LLMConsole = lazy(() => import('@/pages/LLMConsole'));
const FnO = lazy(() => import('@/pages/FnO'));
const Backtest = lazy(() => import('@/pages/Backtest'));
const QuantResearch = lazy(() => import('@/pages/QuantResearch'));

function LazyPage({ children }: { children: React.ReactNode }) {
    return (
        <Suspense fallback={
            <div className="flex items-center justify-center h-[60vh]">
                <div className="flex flex-col items-center gap-3">
                    <div className="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin" />
                    <span className="text-[10px] text-text-muted font-bold uppercase tracking-widest">Loading module...</span>
                </div>
            </div>
        }>
            {children}
        </Suspense>
    );
}

const router = createBrowserRouter([
    {
        path: '/login',
        element: <Login />,
    },
    {
        path: '/',
        element: <ProtectedRoute><Layout /></ProtectedRoute>,
        children: [
            { index: true, element: <Dashboard /> },
            { path: 'goals', element: <LazyPage><GoalTracker /></LazyPage> },
            { path: 'strategies', element: <LazyPage><Strategies /></LazyPage> },
            { path: 'trades', element: <LazyPage><Trades /></LazyPage> },
            { path: 'analytics', element: <LazyPage><Analytics /></LazyPage> },
            { path: 'fno', element: <LazyPage><FnO /></LazyPage> },
            { path: 'backtest', element: <LazyPage><Backtest /></LazyPage> },
            { path: 'quant', element: <LazyPage><QuantResearch /></LazyPage> },
            { path: 'settings', element: <LazyPage><Settings /></LazyPage> },
            { path: 'llm', element: <LazyPage><LLMConsole /></LazyPage> },
            { path: '*', element: <Navigate to="/" replace /> },
        ],
    },
]);

export default function AppRouter() {
    return <RouterProvider router={router} />;
}
