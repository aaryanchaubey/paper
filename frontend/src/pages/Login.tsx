import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { TrendingUp, LogIn, AlertCircle, Loader2 } from 'lucide-react';
import api from '@/services/api';

export default function Login() {
    const [username, setUsername] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);

    const handleLogin = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');
        setLoading(true);

        try {
            const res = await api.post('/auth/login', { username, password });
            localStorage.setItem('ag_token', res.data.access_token);
            window.location.href = '/';
        } catch (err: any) {
            setError(err.response?.data?.detail || 'Login failed. Check credentials.');
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="min-h-screen bg-background flex items-center justify-center p-4" data-theme-mode="dark">
            <motion.div
                initial={{ opacity: 0, y: 20, scale: 0.95 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                transition={{ duration: 0.5, ease: [0.4, 0, 0.2, 1] }}
                className="w-full max-w-sm"
            >
                {/* Logo */}
                <motion.div
                    initial={{ opacity: 0, scale: 0.8 }}
                    animate={{ opacity: 1, scale: 1 }}
                    transition={{ duration: 0.6, delay: 0.1, type: 'spring', stiffness: 200 }}
                    className="flex flex-col items-center mb-8"
                >
                    <div className="w-14 h-14 rounded-2xl bg-primary flex items-center justify-center shadow-2xl shadow-primary/30 mb-4">
                        <TrendingUp size={28} className="text-white" />
                    </div>
                    <h1 className="text-2xl font-black text-text-primary uppercase tracking-tighter">Antigravity</h1>
                    <p className="text-[10px] text-text-muted uppercase tracking-[0.2em] mt-1">Algo Trading Platform</p>
                </motion.div>

                {/* Form */}
                <motion.form
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.4, delay: 0.25 }}
                    onSubmit={handleLogin}
                    className="card p-6 space-y-5"
                >
                    <AnimatePresence>
                        {error && (
                            <motion.div
                                initial={{ opacity: 0, height: 0, y: -10 }}
                                animate={{ opacity: 1, height: 'auto', y: 0 }}
                                exit={{ opacity: 0, height: 0, y: -10 }}
                                transition={{ duration: 0.2 }}
                                className="flex items-center gap-2 bg-red-500/10 border border-red-500/20 rounded-xl px-3 py-2.5 overflow-hidden"
                            >
                                <AlertCircle size={14} className="text-red-400 flex-shrink-0" />
                                <span className="text-[11px] text-red-400 font-bold">{error}</span>
                            </motion.div>
                        )}
                    </AnimatePresence>

                    <div>
                        <label className="block text-[10px] font-black text-text-muted uppercase tracking-widest mb-1.5">Username</label>
                        <input
                            type="text"
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                            className="w-full bg-surface-2 border border-border text-text-primary text-sm rounded-xl px-4 py-3 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary/20 transition-all duration-200"
                            placeholder="admin"
                            autoFocus
                            required
                        />
                    </div>

                    <div>
                        <label className="block text-[10px] font-black text-text-muted uppercase tracking-widest mb-1.5">Password</label>
                        <input
                            type="password"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            className="w-full bg-surface-2 border border-border text-text-primary text-sm rounded-xl px-4 py-3 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary/20 transition-all duration-200"
                            placeholder="••••••••"
                            required
                        />
                    </div>

                    <motion.button
                        type="submit"
                        disabled={loading}
                        whileHover={{ scale: 1.02 }}
                        whileTap={{ scale: 0.98 }}
                        className="w-full flex items-center justify-center gap-2 bg-primary text-white font-black text-[11px] uppercase tracking-widest py-3.5 rounded-xl hover:shadow-lg hover:shadow-primary/25 transition-shadow disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        {loading ? (
                            <Loader2 size={16} className="animate-spin" />
                        ) : (
                            <LogIn size={14} />
                        )}
                        {loading ? 'Authenticating...' : 'Login'}
                    </motion.button>

                    <p className="text-[10px] text-text-muted text-center pt-1">
                        Default: <span className="text-text-secondary font-bold">admin</span> / <span className="text-text-secondary font-bold">admin123</span>
                    </p>
                </motion.form>
            </motion.div>
        </div>
    );
}
