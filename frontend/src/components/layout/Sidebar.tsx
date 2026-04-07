import { NavLink, useLocation } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
    LayoutDashboard, Target, Cpu, List, Settings, Bot,
    TrendingUp, ChevronLeft, ChevronRight, BarChart3,
    Sigma, FlaskConical, TestTubes
} from 'lucide-react';
import { useState } from 'react';
import { useAppStore } from '@/store/useAppStore';
import { clsx } from 'clsx';

const navItems = [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard },
    { to: '/goals', label: 'Goal Tracker', icon: Target },
    { to: '/strategies', label: 'Strategies', icon: Cpu },
    { to: '/trades', label: 'Trades', icon: List },
    { to: '/analytics', label: 'Analytics', icon: BarChart3 },
    { to: '/fno', label: 'F&O', icon: Sigma },
    { to: '/backtest', label: 'Backtest', icon: FlaskConical },
    { to: '/quant', label: 'Quant Research', icon: TestTubes },
    { to: '/settings', label: 'Settings', icon: Settings },
    { to: '/llm', label: 'LLM Console', icon: Bot },
];

export default function Sidebar() {
    const [collapsed, setCollapsed] = useState(false);
    const location = useLocation();
    const isConnected = useAppStore((s) => s.isConnected);
    const isDummyData = useAppStore((s) => s.isDummyData);

    return (
        <motion.aside
            animate={{ width: collapsed ? 72 : 240 }}
            transition={{ duration: 0.3, ease: 'circOut' }}
            className="relative flex flex-col h-screen bg-surface border-r border-border flex-shrink-0 overflow-hidden z-20 shadow-2xl"
        >
            {/* Logo */}
            <div className="flex items-center gap-4 px-5 h-16 border-b border-border bg-surface-2/20">
                <div className="w-8 h-8 rounded-xl bg-primary flex items-center justify-center flex-shrink-0 shadow-lg shadow-primary/30">
                    <TrendingUp size={16} className="text-white" />
                </div>
                <AnimatePresence>
                    {!collapsed && (
                        <motion.span
                            initial={{ opacity: 0, x: -10 }}
                            animate={{ opacity: 1, x: 0 }}
                            exit={{ opacity: 0, x: -10 }}
                            className="font-black text-text-primary text-lg tracking-tighter whitespace-nowrap uppercase"
                        >
                            Antigravity
                        </motion.span>
                    )}
                </AnimatePresence>
            </div>

            {/* Nav */}
            <nav className="flex-1 py-6 space-y-1.5 px-3 overflow-y-auto custom-scrollbar">
                {navItems.map(({ to, label, icon: Icon }) => {
                    const isActive = to === '/' ? location.pathname === '/' : location.pathname.startsWith(to);
                    return (
                        <NavLink
                            key={to}
                            to={to}
                            className={clsx(
                                'flex items-center gap-3.5 px-3 py-3 rounded-xl transition-all duration-200 group relative',
                                isActive
                                    ? 'bg-primary text-white shadow-lg shadow-primary/20 scale-[1.02]'
                                    : 'text-text-muted hover:bg-surface-2 hover:text-text-primary'
                            )}
                            title={collapsed ? label : undefined}
                        >
                            <Icon size={18} className={clsx('flex-shrink-0 transition-transform duration-200', isActive ? 'scale-110' : 'group-hover:scale-110')} />
                            <AnimatePresence>
                                {!collapsed && (
                                    <motion.span
                                        initial={{ opacity: 0, x: -5 }}
                                        animate={{ opacity: 1, x: 0 }}
                                        exit={{ opacity: 0, x: -5 }}
                                        className="text-[11px] font-black uppercase tracking-widest whitespace-nowrap"
                                    >
                                        {label}
                                    </motion.span>
                                )}
                            </AnimatePresence>

                            {/* Glow bar for inactive hover */}
                            {!isActive && (
                                <div className="absolute left-0 w-1 h-0 bg-primary/40 rounded-r-full transition-all group-hover:h-4" />
                            )}
                        </NavLink>
                    );
                })}
            </nav>

            {/* Bottom: connection + version */}
            <div className="px-4 py-5 border-t border-border space-y-3 bg-surface-2/10">
                <div className="flex items-center gap-3 px-2 py-2 rounded-xl bg-surface-2/30 border border-border/40">
                    <div className="relative">
                        <div className={clsx(
                            'w-2 h-2 rounded-full flex-shrink-0 transition-all duration-500',
                            isDummyData ? 'bg-amber-400' : isConnected ? 'bg-emerald-400 animate-pulse' : 'bg-red-400'
                        )} />
                        {isConnected && !isDummyData && (
                            <div className="absolute inset-0 bg-emerald-400 rounded-full animate-ping opacity-25" />
                        )}
                    </div>

                    {!collapsed && (
                        <div className="flex flex-col">
                            <span className="text-[10px] font-black text-text-primary uppercase tracking-tight leading-none">
                                {isDummyData ? 'Mock Protocol' : isConnected ? 'Sync Active' : 'Offline'}
                            </span>
                            <span className="text-[8px] font-bold text-text-muted uppercase tracking-widest mt-0.5">System Status</span>
                        </div>
                    )}
                </div>

                {!collapsed && (
                    <div className="flex items-center justify-between px-2 opacity-30 group hover:opacity-100 transition-opacity">
                        <span className="text-[9px] font-black text-text-muted uppercase tracking-widest">Protocol v2.4.0</span>
                        <div className="flex gap-1">
                            <div className="w-1 h-1 rounded-full bg-text-muted" />
                            <div className="w-1 h-1 rounded-full bg-text-muted" />
                        </div>
                    </div>
                )}
            </div>

            {/* Collapse toggle */}
            <button
                onClick={() => setCollapsed(c => !c)}
                className="absolute -right-3 top-24 w-6 h-6 rounded-full bg-surface border border-border flex items-center justify-center text-text-muted hover:text-text-primary hover:bg-surface-2 transition-all z-30 shadow-xl opacity-0 group-hover:opacity-100"
            >
                {collapsed ? <ChevronRight size={10} /> : <ChevronLeft size={10} />}
            </button>
        </motion.aside>
    );
}
