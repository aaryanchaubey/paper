import { clsx } from 'clsx';

interface Props {
    value: number;
    compact?: boolean;
    className?: string;
    colorize?: boolean;
}

const INR = (v: number, compact: boolean) => {
    const absV = Math.abs(v);
    if (!compact) return `₹${absV.toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`;
    if (absV >= 10000000) return `₹${(absV / 10000000).toFixed(2)}Cr`;
    if (absV >= 100000) return `₹${(absV / 100000).toFixed(2)}L`;
    if (absV >= 1000) return `₹${(absV / 1000).toFixed(2)}K`;
    return `₹${absV.toFixed(1)}`;
};

export default function CurrencyDisplay({ value, compact = false, className, colorize = false }: Props) {
    return (
        <span className={clsx(
            'font-mono tabular-nums',
            colorize && value > 0 && 'text-emerald-400',
            colorize && value < 0 && 'text-red-400',
            colorize && value === 0 && 'text-text-muted',
            className
        )}>
            {value < 0 ? '-' : ''}{INR(value, compact)}
        </span>
    );
}
