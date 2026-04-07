import { clsx } from 'clsx';
import { useAppStore } from '@/store/useAppStore';

type Status = 'live' | 'mock' | 'offline' | 'warning';

export default function StatusDot({ status, size = 8 }: { status: Status; size?: number }) {
    const themeMode = useAppStore(s => s.themeMode);
    const isDark = themeMode === 'dark';

    const config: Record<Status, { color: string; glow: string; pulse: boolean }> = {
        live: {
            color: 'bg-emerald-400',
            glow: isDark ? '0 0 10px rgba(16, 185, 129, 0.6)' : '0 0 6px rgba(16, 185, 129, 0.4)',
            pulse: true
        },
        mock: {
            color: 'bg-amber-400',
            glow: isDark ? '0 0 10px rgba(245, 158, 11, 0.5)' : '0 0 6px rgba(245, 158, 11, 0.3)',
            pulse: false
        },
        offline: {
            color: 'bg-text-muted',
            glow: 'none',
            pulse: false
        },
        warning: {
            color: 'bg-red-400',
            glow: isDark ? '0 0 10px rgba(239, 68, 68, 0.5)' : '0 0 6px rgba(239, 68, 68, 0.3)',
            pulse: true
        },
    };

    const c = config[status];
    return (
        <span
            className={clsx('rounded-full inline-block transition-all duration-500', c.color, c.pulse && 'animate-pulse')}
            style={{ width: size, height: size, flexShrink: 0, boxShadow: c.glow }}
        />
    );
}
