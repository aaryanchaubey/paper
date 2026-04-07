import { useState } from 'react';
import { clsx } from 'clsx';
import { CheckCircle, XCircle, Loader2, Zap } from 'lucide-react';

interface Props {
    onTest: () => Promise<{ success: boolean; message: string }>;
    className?: string;
}

type State = 'idle' | 'loading' | 'success' | 'error';

export default function ConnectionTest({ onTest, className }: Props) {
    const [state, setState] = useState<State>('idle');
    const [msg, setMsg] = useState('');

    const run = async () => {
        if (state === 'loading') return;
        setState('loading');
        try {
            const res = await onTest();
            setState(res.success ? 'success' : 'error');
            setMsg(res.message);
        } catch {
            setState('error');
            setMsg('Protocol Error: Connection Handshake Failed');
        }
    };

    return (
        <div className={clsx('flex flex-col gap-3', className)}>
            <div className="flex items-center gap-3">
                <button
                    onClick={run}
                    disabled={state === 'loading'}
                    className={clsx(
                        'flex items-center gap-2 px-5 py-2 rounded-xl text-[11px] font-black uppercase tracking-widest transition-all shadow-md active:scale-95',
                        state === 'loading'
                            ? 'bg-surface-2 text-text-muted cursor-not-allowed border border-border'
                            : 'bg-primary text-white hover:opacity-90 shadow-primary/20'
                    )}
                >
                    {state === 'loading' ? <Loader2 size={13} className="animate-spin" /> : <Zap size={13} />}
                    Initialize Test
                </button>

                {state === 'idle' && !msg && (
                    <span className="text-[10px] font-bold text-text-muted italic opacity-60">Ready for diagnostic cycle</span>
                )}

                <AnimatePresence>
                    {state === 'success' && (
                        <motion.span initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} className="flex items-center gap-2 text-[11px] font-black text-emerald-400 uppercase tracking-tight">
                            <CheckCircle size={14} /> Link Established
                        </motion.span>
                    )}
                    {state === 'error' && (
                        <motion.span initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} className="flex items-center gap-2 text-[11px] font-black text-red-500 uppercase tracking-tight">
                            <XCircle size={14} /> Link Severed
                        </motion.span>
                    )}
                </AnimatePresence>
            </div>

            {msg && (
                <div className={clsx(
                    'px-4 py-2 rounded-lg border text-[10px] font-bold uppercase tracking-tighter',
                    state === 'success' ? 'bg-emerald-500/5 border-emerald-500/20 text-emerald-500/70' : 'bg-red-500/5 border-red-500/20 text-red-500/70'
                )}>
                    {msg}
                </div>
            )}
        </div>
    );
}

import { AnimatePresence, motion } from 'framer-motion';
