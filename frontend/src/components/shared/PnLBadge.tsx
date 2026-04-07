import { clsx } from 'clsx';
import { TrendingUp, TrendingDown } from 'lucide-react';

interface PnLBadgeProps {
    value: number;
    pct?: number;
    size?: 'sm' | 'md' | 'lg';
    className?: string;
}

export default function PnLBadge({ value, pct, size = 'md', className }: PnLBadgeProps) {
    const isPos = value >= 0;
    const sizes = {
        sm: 'text-[10px] px-1.5 py-0.5',
        md: 'text-xs px-2 py-1',
        lg: 'text-sm px-3 py-1.5'
    };

    return (
        <span className={clsx(
            'inline-flex items-center gap-1.5 rounded-lg font-bold font-mono tracking-tight transition-all',
            sizes[size],
            isPos
                ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                : 'bg-red-500/10 text-red-400 border border-red-500/20',
            className
        )}>
            {isPos ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
            {isPos ? '+' : '-'}₹{Math.abs(value).toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}
            {pct !== undefined && (
                <span className="opacity-60 text-[0.85em] font-black">
                    ({isPos ? '+' : '-'}{Math.abs(pct).toFixed(2)}%)
                </span>
            )}
        </span>
    );
}
