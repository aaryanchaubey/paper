import { useAppStore } from '@/store/useAppStore';
import { clsx } from 'clsx';
import { AlertTriangle, X, Database, Sun, Moon, LogOut } from 'lucide-react';

const colors = [
    { key: 'blue', hex: '#3B82F6', label: 'Default' },
    { key: 'emerald', hex: '#10B981', label: 'Forest' },
    { key: 'rose', hex: '#F43F5E', label: 'Neon' },
    { key: 'amber', hex: '#F59E0B', label: 'Amber' },
] as const;

export default function Header() {
    // C3: Use individual selectors to prevent unnecessary re-renders
    const isDummyData = useAppStore((s) => s.isDummyData);
    const setDummyData = useAppStore((s) => s.setDummyData);
    const marketStatus = useAppStore((s) => s.marketStatus);
    const isConnected = useAppStore((s) => s.isConnected);
    const riskAlertMessage = useAppStore((s) => s.riskAlertMessage);
    const setRiskAlert = useAppStore((s) => s.setRiskAlert);
    const themeMode = useAppStore((s) => s.themeMode);
    const setThemeMode = useAppStore((s) => s.setThemeMode);
    const themeColor = useAppStore((s) => s.themeColor);
    const setThemeColor = useAppStore((s) => s.setThemeColor);

    const now = new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' });

    return (
        <header className="h-16 bg-surface border-b border-border flex items-center px-5 gap-4 flex-shrink-0 z-10">

            {/* Risk Alert Banner */}
            {riskAlertMessage && (
                <div className="absolute top-16 left-0 right-0 z-50 bg-red-400 text-white text-[10px] font-black uppercase tracking-widest px-4 py-2 flex items-center justify-between animate-slide-in shadow-lg">
                    <span className="flex items-center gap-2"><AlertTriangle size={14} /> {riskAlertMessage}</span>
                    <button onClick={() => setRiskAlert(null)} className="hover:rotate-90 transition-transform"><X size={14} /></button>
                </div>
            )}

            {/* Market status */}
            <div className="flex items-center gap-3">
                <div className="relative">
                    <span className={clsx(
                        'w-2 h-2 rounded-full flex-shrink-0 block transition-all duration-500',
                        marketStatus === 'open' ? 'bg-emerald-400' : marketStatus === 'pre-market' ? 'bg-amber-400' : 'bg-text-muted',
                        marketStatus === 'open' && 'animate-pulse'
                    )} />
                    {marketStatus === 'open' && (
                        <span className="absolute -top-1 -right-1 w-4 h-4 bg-emerald-400 rounded-full animate-ping opacity-20" />
                    )}
                </div>
                <span className={clsx(
                    'text-[10px] font-black tracking-widest uppercase transition-colors',
                    marketStatus === 'open' ? 'text-emerald-400' : marketStatus === 'pre-market' ? 'text-amber-400' : 'text-text-muted'
                )}>
                    {marketStatus === 'open' ? 'Protocol Live' : marketStatus === 'pre-market' ? 'Pre-Market Cycle' : 'Market Closed'}
                </span>
                <span className="text-border text-xs hidden sm:inline opacity-30">|</span>
                <span className="text-text-muted text-[10px] hidden sm:inline font-mono font-bold">{now} IST</span>
            </div>

            <div className="flex-1" />

            {/* Theme & Mode Toggles */}
            <div className="flex items-center gap-4 mr-4 pr-5 border-r border-border/60">
                {/* Mode Toggle */}
                <button
                    onClick={() => setThemeMode(themeMode === 'dark' ? 'light' : 'dark')}
                    className="p-2 bg-surface-2/50 hover:bg-surface-2 rounded-xl text-text-secondary hover:text-text-primary transition-all active:scale-90 border border-border/40"
                    title={`Switch to ${themeMode === 'dark' ? 'light' : 'dark'} mode`}
                >
                    {themeMode === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
                </button>

                {/* Color chips */}
                <div className="flex items-center gap-2 px-2.5 py-1.5 bg-surface-2/50 rounded-xl border border-border/40">
                    {colors.map(c => (
                        <button
                            key={c.key}
                            onClick={() => setThemeColor(c.key)}
                            className={clsx(
                                'w-4 h-4 rounded-full transition-all border-2 flex-shrink-0 relative group shadow-sm',
                                themeColor === c.key ? 'border-text-primary scale-110 shadow-lg' : 'border-transparent opacity-40 hover:opacity-100'
                            )}
                            style={{ backgroundColor: c.hex }}
                        >
                            <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 bg-surface-2 border border-border rounded text-[8px] font-black whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none uppercase tracking-widest shadow-xl">
                                {c.label}
                            </span>
                            {themeColor === c.key && (
                                <span className="absolute inset-0 rounded-full animate-ping opacity-10 bg-inherit" />
                            )}
                        </button>
                    ))}
                </div>
            </div>

            {/* WS connection dot (only when not dummy) */}
            {!isDummyData && (
                <div className="flex items-center gap-1.5 px-3 py-1.5 bg-surface-2/30 rounded-xl border border-border/40 mr-2">
                    {isConnected
                        ? <div className="w-1.5 h-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(16,185,129,0.5)]" />
                        : <div className="w-1.5 h-1.5 rounded-full bg-red-400 shadow-[0_0_8px_rgba(239,68,68,0.5)]" />
                    }
                    <span className={clsx('text-[10px] font-black tracking-widest uppercase transition-colors', isConnected ? 'text-emerald-400' : 'text-red-400')}>
                        {isConnected ? 'Syncing' : 'Disconnected'}
                    </span>
                </div>
            )}

            {/* Dummy Data Toggle */}
            <div className="flex items-center gap-3 bg-surface-2/30 border border-border/40 rounded-xl px-4 py-1.5 shadow-sm group hover:border-border transition-all">
                <Database size={13} className={clsx('transition-colors', isDummyData ? 'text-amber-400' : 'text-text-muted')} />
                <span className="text-[10px] font-black text-text-muted group-hover:text-text-secondary hidden sm:inline uppercase tracking-widest transition-colors">
                    {isDummyData ? 'Simulation' : 'Terminal'}
                </span>
                <button
                    onClick={() => setDummyData(!isDummyData)}
                    className={clsx(
                        'relative inline-flex h-4.5 w-8 items-center rounded-full transition-all duration-300 focus:outline-none ring-offset-2 ring-primary/20 focus:ring-2',
                        isDummyData ? 'bg-amber-400' : 'bg-primary'
                    )}
                >
                    <span
                        className={clsx(
                            'inline-block h-3 w-3 transform rounded-full bg-white shadow-md transition-transform duration-300',
                            isDummyData ? 'translate-x-1' : 'translate-x-4'
                        )}
                    />
                </button>
            </div>

            {/* C6: Logout button */}
            <button
                onClick={() => {
                    localStorage.removeItem('ag_token');
                    window.location.href = '/login';
                }}
                className="p-2 bg-surface-2/30 hover:bg-red-500/10 rounded-xl text-text-muted hover:text-red-400 transition-all border border-border/40 hover:border-red-500/20"
                title="Logout"
            >
                <LogOut size={14} />
            </button>
        </header>
    );
}
