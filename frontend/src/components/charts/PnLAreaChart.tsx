import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts';
import { format, parseISO } from 'date-fns';
import type { DailyPnL } from '@/types/trade';
import { useAppStore } from '@/store/useAppStore';

interface PnLAreaChartProps {
    data: DailyPnL[];
}

export default function PnLAreaChart({ data }: PnLAreaChartProps) {
    const themeMode = useAppStore(s => s.themeMode);
    const isDark = themeMode === 'dark';

    // Theme-driven colors for Recharts
    const gridColor = isDark ? 'rgba(51, 65, 85, 0.5)' : 'rgba(226, 232, 240, 0.8)';
    const textColor = isDark ? '#475569' : '#64748B';
    const tooltipBg = isDark ? '#1E293B' : '#FFFFFF';
    const tooltipBorder = isDark ? '#334155' : '#E2E8F0';

    const chartData = data.map(d => ({
        date: format(parseISO(d.date), 'dd MMM'),
        paper: d.paper_pnl_pct,
        live: d.live_pnl_pct,
    }));

    return (
        <div className="w-full h-full min-h-[220px]">
            <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
                    <defs>
                        <linearGradient id="paperGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.2} />
                            <stop offset="95%" stopColor="#3B82F6" stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="liveGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#10B981" stopOpacity={0.2} />
                            <stop offset="95%" stopColor="#10B981" stopOpacity={0} />
                        </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                    <XAxis
                        dataKey="date"
                        tick={{ fill: textColor, fontSize: 10 }}
                        axisLine={false}
                        tickLine={false}
                        minTickGap={30}
                    />
                    <YAxis
                        tick={{ fill: textColor, fontSize: 10 }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={v => `${v >= 0 ? '+' : ''}${v}%`}
                    />
                    <Tooltip
                        contentStyle={{
                            backgroundColor: tooltipBg,
                            border: `1px solid ${tooltipBorder}`,
                            borderRadius: '8px',
                            fontSize: '11px',
                            color: isDark ? '#F1F5F9' : '#0F172A',
                            boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)'
                        }}
                    />
                    <Area
                        type="monotone"
                        dataKey="paper"
                        name="Paper P&L"
                        stroke="#3B82F6"
                        strokeWidth={1.5}
                        strokeDasharray="4 2"
                        fill="url(#paperGrad)"
                        dot={false}
                        activeDot={{ r: 4, fill: '#3B82F6' }}
                    />
                    <Area
                        type="monotone"
                        dataKey="live"
                        name="Live P&L"
                        stroke="#10B981"
                        strokeWidth={2}
                        fill="url(#liveGrad)"
                        dot={false}
                        activeDot={{ r: 4, fill: '#10B981' }}
                    />
                </AreaChart>
            </ResponsiveContainer>
        </div>
    );
}
