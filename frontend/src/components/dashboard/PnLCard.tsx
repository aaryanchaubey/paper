import { useEffect, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { TrendingUp, TrendingDown } from 'lucide-react';
import { clsx } from 'clsx';

interface Props {
    label: string;
    value: number;
    subLabel?: string;
    isPositive?: boolean;
    isCurrency?: boolean;
    suffix?: string;
    highlight?: boolean;
}

export default function PnLCard({ label, value, subLabel, isPositive, isCurrency = true, suffix, highlight }: Props) {
    const [flash, setFlash] = useState<'green' | 'red' | null>(null);
    const prevValue = useRef(value);

    useEffect(() => {
        if (prevValue.current !== value) {
            setFlash(value > prevValue.current ? 'green' : 'red');
            const t = setTimeout(() => setFlash(null), 800);
            prevValue.current = value;
            return () => clearTimeout(t);
        }
    }, [value]);

    const pos = isPositive ?? value >= 0;
    const displayValue = isCurrency
        ? `₹${Math.abs(value).toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`
        : `${Math.abs(value)}${suffix ?? ''}`;

    return (
        <div className={clsx(
            'card relative overflow-hidden transition-all duration-300 border-border/60 group hover:shadow-xl',
            flash === 'green' && 'bg-emerald-500/5',
            flash === 'red' && 'bg-red-500/5',
            highlight && 'border-primary ring-1 ring-primary/20',
        )}>
            {/* Minimal accent line */}
            <div className={clsx(
                'absolute top-0 left-0 w-full h-0.5 opacity-40',
                pos ? 'bg-emerald-500' : 'bg-red-500'
            )} />

            <p className="text-[10px] font-black text-text-muted uppercase tracking-widest mb-3">{label}</p>

            <div className="flex items-end justify-between gap-2">
                <AnimatePresence mode="wait">
                    <motion.span
                        key={value}
                        initial={{ opacity: 0, x: -10 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: 10 }}
                        transition={{ duration: 0.2 }}
                        className={clsx(
                            'font-mono text-xl font-black tabular-nums transition-colors',
                            pos ? 'text-emerald-400' : 'text-red-400',
                            !isCurrency && 'text-text-primary'
                        )}
                    >
                        {!isCurrency || value === 0 ? '' : pos ? '+' : '-'}{displayValue}
                    </motion.span>
                </AnimatePresence>

                <div className={clsx(
                    'p-1.5 rounded-lg bg-surface-2 transition-colors duration-500',
                    pos ? 'text-emerald-500 group-hover:bg-emerald-500/10' : 'text-red-500 group-hover:bg-red-500/10'
                )}>
                    {pos ? <TrendingUp size={14} /> : <TrendingDown size={14} />}
                </div>
            </div>

            {subLabel && (
                <div className="mt-3 pt-2 border-t border-border/40">
                    <p className="text-[10px] font-bold text-text-muted flex items-center justify-between">
                        {subLabel}
                        <span className="w-1 h-1 rounded-full bg-border" />
                    </p>
                </div>
            )}
        </div>
    );
}
