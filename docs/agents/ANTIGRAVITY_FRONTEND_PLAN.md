# FRONTEND IMPLEMENTATION SPEC
## For Antigravity Agent (Gemini 3.1 Pro)

**Role**: Build the complete React frontend
**Backend**: Claude instances build FastAPI backend (API base: http://localhost:8000)
**Sync**: Backend exposes OpenAPI at http://localhost:8000/docs — always reference this

---

## Tech Stack (Mandatory)

```
Framework:       React 18 + TypeScript
Build:           Vite 5
UI Components:   Shadcn/UI (https://ui.shadcn.com)
Styling:         Tailwind CSS v4
Charts:          TradingView Lightweight Charts v4 (candlestick, area, line)
Alt Charts:      Recharts (goal projection, P&L area — simpler API)
State:           Zustand
Server State:    TanStack Query v5
Tables:          TanStack Table v8
Forms:           React Hook Form + Zod
HTTP:            Axios
Routing:         React Router v6
Icons:           Lucide React
Fonts:           Inter (UI), JetBrains Mono (prices/numbers)
```

---

## Design System

```
Theme: Dark mode ONLY (trading platform convention)

Colors:
  Background:        #0F172A  (slate-900)
  Card/Surface:      #1E293B  (slate-800)
  Border:            #334155  (slate-700)
  Primary:           #3B82F6  (blue-500)
  Primary Hover:     #2563EB  (blue-600)
  Success/Green:     #10B981  (emerald-500)
  Danger/Red:        #EF4444  (red-500)
  Warning:           #F59E0B  (amber-500)
  Text Primary:      #F1F5F9  (slate-100)
  Text Secondary:    #94A3B8  (slate-400)
  Text Muted:        #475569  (slate-600)

Typography:
  UI Font:           Inter (400, 500, 600, 700)
  Numbers/Prices:    JetBrains Mono (tabular-nums class)

Spacing:             Tailwind default scale
Border Radius:       rounded-lg (8px) for cards, rounded-md for inputs
Shadow:              shadow-lg on cards
```

---

## Project Setup

```bash
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install

# Core
npm install react-router-dom axios @tanstack/react-query zustand

# UI
npx shadcn@latest init   # choose slate theme, dark mode
npx shadcn@latest add button card input label select switch tabs badge
npx shadcn@latest add dialog dropdown-menu separator progress slider
npx shadcn@latest add table toast tooltip scroll-area

# Charts
npm install lightweight-charts recharts

# Tables + Forms
npm install @tanstack/react-table react-hook-form @hookform/resolvers zod

# Utilities
npm install lucide-react date-fns clsx tailwind-merge
npm install @tanstack/react-query-devtools   # dev only
```

### tailwind.config.ts
```typescript
import type { Config } from "tailwindcss";

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Courier New", "monospace"],
      },
      colors: {
        background: "#0F172A",
        surface: "#1E293B",
        border: "#334155",
        profit: "#10B981",
        loss: "#EF4444",
      },
    },
  },
} satisfies Config;
```

---

## File Structure

```
frontend/src/
├── main.tsx                    # React entry, QueryClient, Router
├── App.tsx                     # Root with dark mode class
├── router.tsx                  # All routes defined here
│
├── pages/
│   ├── Dashboard.tsx           # Main trading dashboard (paper + live side by side)
│   ├── GoalTracker.tsx         # 10 Crore goal progress
│   ├── Strategies.tsx          # Manage and monitor strategies
│   ├── Trades.tsx              # Full trade log + filters
│   ├── Settings.tsx            # All pluggable settings (6 tabs)
│   └── LLMConsole.tsx          # AI insights and usage
│
├── components/
│   ├── layout/
│   │   ├── Sidebar.tsx         # Left nav
│   │   ├── Header.tsx          # Top bar with status indicators
│   │   └── Layout.tsx          # Wrapper with sidebar + content
│   │
│   ├── dashboard/
│   │   ├── TradingPanel.tsx    # Single mode panel (paper or live)
│   │   ├── PnLCard.tsx         # Big P&L number with ±% indicator
│   │   ├── PositionCard.tsx    # Open position item
│   │   ├── TradesFeed.tsx      # Live trades rolling feed
│   │   └── MarketStatusBar.tsx # Open/closed/pre-market badge
│   │
│   ├── charts/
│   │   ├── PnLAreaChart.tsx    # Recharts area chart for daily P&L history
│   │   ├── CapitalGrowthChart.tsx  # Capital over time
│   │   └── GoalProjectionChart.tsx # Projection at different daily returns
│   │
│   ├── goals/
│   │   ├── GoalProgressMeter.tsx   # SVG circular progress
│   │   ├── MilestoneTimeline.tsx   # Horizontal milestone cards
│   │   └── ProjectionTable.tsx     # Month-by-month table
│   │
│   ├── strategies/
│   │   ├── StrategyCard.tsx        # Strategy info + paper/live toggle
│   │   ├── SignalFeed.tsx          # Live signals from active strategies
│   │   └── ParamsEditor.tsx        # JSON/form editor for strategy params
│   │
│   ├── trades/
│   │   ├── TradeTable.tsx          # TanStack Table with all columns
│   │   ├── TradeFilters.tsx        # Filter bar (mode, strategy, date, status)
│   │   ├── TradeDetailModal.tsx    # Full trade detail with LLM review
│   │   └── ExportButton.tsx        # CSV export
│   │
│   ├── settings/
│   │   ├── BrokerSettings.tsx      # Paper + live broker config
│   │   ├── LLMSettings.tsx         # Provider, model, key, test button
│   │   ├── RiskSettings.tsx        # All risk sliders and inputs
│   │   ├── CapitalSettings.tsx     # Capital amounts + goal target
│   │   ├── DatabaseSettings.tsx    # DB type + connection string
│   │   └── SystemSettings.tsx      # Scheduler, notifications
│   │
│   └── shared/
│       ├── PnLBadge.tsx        # Green/red ± badge for any P&L number
│       ├── StatusDot.tsx       # Animated status dot (green=live, grey=off)
│       ├── CurrencyDisplay.tsx # Format ₹ amounts with JetBrains Mono
│       ├── ConnectionTest.tsx  # Reusable "Test Connection" button + result
│       └── LoadingSpinner.tsx
│
├── store/
│   ├── useAppStore.ts          # Global: market status, connection, dark mode
│   ├── useRealtimeStore.ts     # WebSocket data: live P&L, positions, signals
│   └── useSettingsStore.ts     # Cached settings from backend
│
├── services/
│   ├── api.ts                  # Axios instance with base URL + auth headers
│   ├── websocket.ts            # WebSocket manager + event handlers
│   └── queries/
│       ├── useDashboard.ts     # useQuery hooks for dashboard data
│       ├── useTrades.ts        # useQuery + useInfiniteQuery for trades
│       ├── useStrategies.ts    # useQuery + useMutation for strategies
│       ├── useSettings.ts      # useQuery + useMutation for all settings
│       ├── useGoals.ts         # useQuery for goal data
│       └── useLLM.ts           # useMutation for LLM operations
│
└── types/
    ├── trade.ts
    ├── strategy.ts
    ├── settings.ts
    ├── goal.ts
    ├── broker.ts
    └── websocket.ts
```

---

## API Reference (Backend Endpoints)

```
Base URL: http://localhost:8000/api
Auth: Bearer {jwt_token} in Authorization header

DASHBOARD:
  GET  /dashboard/summary          → { paper: PnLSummary, live: PnLSummary }
  GET  /dashboard/paper            → PaperDashboardData
  GET  /dashboard/live             → LiveDashboardData
  GET  /dashboard/daily-history    → DailyPnL[] (last 30 days)

TRADES:
  GET  /trades                     → { items: Trade[], total, page, pages }
       ?mode=paper|live
       ?strategy=orb|vwap|momentum
       ?status=OPEN|CLOSED
       ?from=YYYY-MM-DD&to=YYYY-MM-DD
       &page=1&limit=50
  GET  /trades/{id}                → Trade (with llm_review)
  GET  /trades/export/csv          → CSV file download

STRATEGIES:
  GET  /strategies                 → Strategy[]
  PUT  /strategies/{name}/toggle   → { paper_enabled, live_enabled }
       body: { mode: "paper"|"live", enabled: boolean }
  PUT  /strategies/{name}/params   → Updated Strategy
       body: { params: object }
  GET  /strategies/{name}/signals  → Signal[] (last 20)
  POST /strategies/{name}/backtest → BacktestResult

SETTINGS:
  GET  /settings                   → Record<string, Setting>
  PUT  /settings/{key}             → Updated Setting
       body: { value: string }
  GET  /settings/broker/{broker}/{mode}  → BrokerCredential
  PUT  /settings/broker/{broker}/{mode}  → Updated BrokerCredential
       body: { credentials: object }
  POST /settings/broker/{broker}/test   → { success: boolean, message: string }
  GET  /settings/llm               → LLMProvider[]
  PUT  /settings/llm/{provider}    → Updated LLMProvider
  POST /settings/llm/{provider}/test → { success: boolean, response: string }

GOALS:
  GET  /goals                      → Goal + GoalMilestone[]
  GET  /goals/projection           → MonthlyProjection[]
       ?daily_return=0.15
  GET  /goals/capital-history      → CapitalHistory[]

LLM:
  GET  /llm/daily-briefing         → DailyBriefing
  POST /llm/sentiment              → SentimentResult
       body: { symbol: string, news: string[] }
  GET  /llm/trade-reviews          → TradeReview[] (recent)
  GET  /llm/usage                  → LLMUsageStats

AUTH:
  POST /auth/login                 → { access_token, token_type }
  POST /auth/refresh               → { access_token }
```

---

## WebSocket Events

```
URL: ws://localhost:8000/ws

Events received FROM server (JSON):

{ "event": "pnl_update", "data": {
    "paper_pnl": 45.50,
    "paper_pnl_pct": 0.45,
    "paper_capital": 10045.50,
    "live_pnl": 23.00,
    "live_pnl_pct": 0.23,
    "live_capital": 10023.00
}}

{ "event": "trade_executed", "data": {
    "trade_id": "TRD001",
    "mode": "paper",
    "symbol": "RELIANCE",
    "side": "BUY",
    "price": 2520.50,
    "quantity": 2,
    "strategy": "orb"
}}

{ "event": "position_update", "data": {
    "symbol": "RELIANCE",
    "mode": "paper",
    "current_price": 2535.00,
    "entry_price": 2520.50,
    "pnl": 29.00,
    "pnl_pct": 0.58
}}

{ "event": "signal_generated", "data": {
    "symbol": "HDFCBANK",
    "strategy": "orb",
    "action": "BUY",
    "price": 1650.00,
    "confidence": 0.78,
    "reason": "ORB breakout above 1645.00, range=0.8%"
}}

{ "event": "risk_alert", "data": {
    "type": "daily_loss_warning",
    "message": "Daily loss at 0.4% — approaching 0.5% limit",
    "severity": "warning"
}}

{ "event": "market_status", "data": {
    "status": "open",    // pre-market | open | closed
    "time": "09:30:00"
}}
```

---

## Page Specifications

### 1. Dashboard (/)

**Layout**: Two-column on desktop (paper left, live right), stack on mobile.
**Header**: Mode indicator badges + market status.

**Paper Panel** (left column):
```
Header: "PAPER TRADING" badge + paper broker name (Internal/Dhan Paper/Kite)
        Paper provider selector (dropdown: Internal | Dhan Paper | Kite Free)

Cards Row:
  [P&L Today]     [Capital]      [Trades]     [Open Positions]
  ₹+45.50         ₹10,045       3 trades      2 open
  +0.45% ↑        +0.45% today  2W / 1L       ORB, VWAP

Open Positions List (scrollable):
  RELIANCE BUY 2@2520 → 2535 (+₹29 +0.58%) [SL: 2490] [TGT: 2580]
  HDFCBANK BUY 3@1650 → 1655 (+₹15 +0.30%)

Live Trade Feed (last 5):
  09:42 BUY RELIANCE @2520.50 (ORB)
  09:38 SELL INFY @1450.00 (VWAP) +₹18
```

**Live Panel** (right column):
```
Header: "LIVE TRADING" badge + live broker name (Dhan/Shoonya/Zerodha)
        Live provider selector (dropdown: Dhan | Shoonya | Zerodha)
[Same card structure as paper]
```

**Bottom Section** (full width):
```
Daily P&L Chart (Recharts area chart, last 30 days):
  Two lines: Paper P&L% (blue dashed) vs Live P&L% (green solid)
  X-axis: dates, Y-axis: P&L %

Market Status Banner:
  [🟢 MARKET OPEN] [NSE: 9:15-3:30 IST] [Next close: 3:30 PM]
```

**Real-time behavior**: WebSocket updates P&L cards every tick. Trade feed pushes new entries. Position cards flash green/red on price change.

---

### 2. Goal Tracker (/goals)

**Hero Section**:
```
Large centered display:
  "₹10,045 / ₹1,00,00,000"   (current live capital / 10 Crore target)
  Progress: 0.10%

Circular Progress Meter (SVG, animated):
  Outer ring: 10 Crore
  Fill: current progress %
  Center: Large % number
  Below: "₹10,045 live | ₹10,045 paper"
```

**Milestone Timeline** (horizontal scroll):
```
[₹50K ○] → [₹1L ○] → [₹5L ○] → [₹10L ○] → [₹25L ○] → [₹50L ○] → [₹1Cr ○] → ...
  pending    pending    pending    pending    pending    pending    pending

Achieved milestones: filled circle, green, show achievement date
Current milestone: pulsing animation
```

**Projection Chart** (Recharts):
```
Three area lines:
  Conservative: 0.10% daily
  Target:       0.15% daily  ← your current avg
  Optimistic:   0.20% daily

X-axis: months (0-60)
Y-axis: capital in INR (log scale to show growth)
Horizontal dotted lines at each milestone amount
Red horizontal line at 10 Crore
```

**Stats Grid**:
```
[Days Trading] [Daily Avg Return] [Projected Date (0.15%)] [Monthly Top-up]
      45             0.12%              ~8.2 years               ₹1,000
```

---

### 3. Strategies (/strategies)

**Strategy Cards Grid** (2-col desktop, 1-col mobile):

```
┌─────────────────────────────────┐
│ Opening Range Breakout          │
│ First 15-min candle breakout    │
│                                 │
│  Paper: [Toggle ON/OFF]         │
│  Live:  [Toggle ON/OFF]         │
│                                 │
│  Win Rate: 54%   Trades: 23     │
│  Paper P&L: +₹234   Live: +₹89 │
│                                 │
│  [Edit Params]   [Backtest]     │
└─────────────────────────────────┘
```

**Live Signals Feed** (right panel or bottom):
```
09:42 [ORB] BUY RELIANCE @2520 | Conf: 78% | SL: 2490 | TGT: 2580
09:38 [VWAP] SELL HDFCBANK @1650 | Conf: 72% | SL: 1660 | TGT: 1630
```

**Params Editor Modal**:
```
Opening Range Breakout — Parameters

Min Range %:        [0.3] slider (0.1 - 2.0)
Max Range %:        [2.0] slider (0.5 - 5.0)
Volume Multiplier:  [1.5] slider (1.0 - 3.0)
Target Multiplier:  [2.0] slider (1.0 - 4.0)

[Cancel]  [Save Parameters]
```

---

### 4. Trades (/trades)

**Filter Bar**:
```
[Mode: All|Paper|Live] [Strategy: All|ORB|VWAP|Momentum] [Status: All|Open|Closed]
[Date: From] [Date: To] [Symbol: Search] [Export CSV]
```

**Trade Table** (TanStack Table):
```
| Date/Time       | Mode  | Symbol    | Strategy | Side | Entry    | Exit     | P&L      | P&L% | Status   |
|-----------------|-------|-----------|----------|------|----------|----------|----------|------|----------|
| 24 Feb 09:42   | PAPER | RELIANCE  | ORB      | BUY  | ₹2,520   | ₹2,578   | +₹116    | +2.3%| CLOSED   |
| 24 Feb 09:38   | LIVE  | HDFCBANK  | VWAP     | BUY  | ₹1,650   | -         | -₹12     | -0.7%| OPEN     |
```

- Sortable columns (click header)
- Row click → Trade Detail Modal
- P&L column: green positive, red negative
- Status badge: OPEN=blue, CLOSED=green, SL_HIT=red

**Trade Detail Modal**:
```
RELIANCE — ORB — PAPER — 24 Feb 2026

Entry:  ₹2,520.50 at 09:42 IST
Exit:   ₹2,578.00 at 11:23 IST  (TARGET_HIT)
Qty:    2 shares
P&L:    +₹115.00 (+2.29%)
Net:    +₹95.00 (after ₹20 brokerage)

Signal: ORB breakout above ₹2,515. Range=0.8%. Volume 2.3x average.

AI Review:
  Verdict: GOOD
  What worked: Clean breakout with volume, held above range high
  Improvement: Could have used trailing stop to capture more of the move
  Pattern: Strong momentum ORB — valid entry
```

---

### 5. Settings (/settings)

Six tabs with immediate save (no "Save All" button — each field saves individually with auto-debounce or explicit save button per section).

**Tab 1: Broker**
```
PAPER TRADING BROKER
  Provider: ○ Internal Simulation  ● Dhan Paper  ○ Kite Free (Sandbox)

  [If Dhan Paper selected]:
    Client ID:  [______________] (masked)
    Access Token: [______________] (masked, show/hide toggle)
    [Test Connection ▶]  ● Connected  or  ✗ Failed: reason

LIVE TRADING BROKER
  Provider: ● Dhan  ○ Shoonya  ○ Zerodha

  [If Dhan selected]:
    Client ID:  [______________]
    Access Token: [______________]
    [Test Connection ▶]

  Zerodha note: Kite Connect API (₹2,000/month). Activate when capital > ₹50,000.
```

**Tab 2: LLM**
```
AI Provider:
  ● LiteLLM (Your Key)
  ○ Anthropic Claude
  ○ OpenAI GPT
  ○ DeepSeek
  ○ Google Gemini
  ○ Mistral

Current Model: anthropic/claude-opus-4-6    (auto-filled, editable)

API Key: [••••••••••••••••] [👁 Show] [Save]

[Test Connection ▶]
Response: "Hello! LiteLLM connection working. Model: claude-opus-4-6"

Fallback Chain:
  1. LiteLLM (primary)
  2. Claude (fallback 1)
  3. GPT (fallback 2)
  [Edit order]

Usage Today: 234 tokens | $0.0012
Usage This Month: 45,231 tokens | $0.23
```

**Tab 3: Risk**
```
Daily Loss Limit:           [0.5%] ————●———— (0.1 - 2.0%)
Max Positions:              [3] (1 - 10)
Risk Per Trade:             [1.0%] ——●———— (0.1 - 3.0%)
Max Capital Per Trade:      [20%] ————●——— (5 - 50%)
Min Signal Confidence:      [60%] ———●——— (40 - 90%)
Daily Profit Target:        [0.15%] ——●——— (0.1 - 0.5%)
Auto Close EOD:             [Toggle ON]

Warning: Increasing limits increases risk. Start conservative.
```

**Tab 4: Capital**
```
Paper Capital:     ₹ [10,000]
Live Capital:      ₹ [10,000]
Monthly Top-up:    ₹ [1,000]   (10% of ₹10,000 principal)
Goal Target:       ₹ [1,00,00,000]  (10 Crore)
Goal Start Date:   [2026-02-24]
```

**Tab 5: Database**
```
Database Type:  ● PostgreSQL  ○ SQLite  ○ MySQL

PostgreSQL Connection:
  Host: [localhost]    Port: [5432]
  User: [postgres]     Password: [••••••••] [👁]
  Database: [algo_trading]

  [Test Connection ▶]  ● Connected (PostgreSQL 16.1)

[Advanced: Custom connection string]
  [postgresql+asyncpg://user:pass@host:5432/db]
```

**Tab 6: System**
```
Scheduler:      [Toggle ON]  (enables market cron jobs)
Pre-market Scan: 9:00 AM IST  (auto)
EOD Close Time: 3:15 PM IST  (auto)
Notifications:  [Toggle OFF]  (browser notifications)

Debug Mode:     [Toggle OFF]  (verbose logging)
Log Level:      [INFO ▼]
```

---

### 6. LLM Console (/llm)

```
Daily Market Briefing (generated at 9:00 AM):
┌─────────────────────────────────────────────┐
│ 📊 Market Briefing — 24 Feb 2026            │
│ Mood: Bullish ↑                             │
│ Expected Range: 22,400 - 22,800             │
│ Key Levels: Support 22,350 | Resistance 22,800│
│ Sectors to watch: IT, Banking               │
│ Stocks to watch: RELIANCE, INFY             │
│ "Strong global cues, IT sector momentum..."  │
└─────────────────────────────────────────────┘

Sentiment Analysis:
  Symbol: [RELIANCE         ] [Analyze ▶]
  Result: Bullish 78% | Key: Earnings beat, RIL retail expansion

Recent Trade Reviews (last 5):
  RELIANCE ORB +2.3% → "Good entry. Volume confirmed."
  HDFCBANK VWAP -0.7% → "Entered too early. Wait for RSI confirmation."

LLM Usage:
  Today:  523 tokens | $0.003    Provider: LiteLLM (Claude)
  Month:  45,231 tokens | $0.23
  [View Full Log]
```

---

## State Management

### useRealtimeStore.ts (Zustand — WebSocket data)
```typescript
interface RealtimeStore {
  // P&L
  paperPnl: number;
  paperPnlPct: number;
  paperCapital: number;
  livePnl: number;
  livePnlPct: number;
  liveCapital: number;

  // Positions
  paperPositions: Position[];
  livePositions: Position[];

  // Feeds
  recentSignals: Signal[];
  recentTrades: RecentTrade[];

  // Status
  marketStatus: 'pre-market' | 'open' | 'closed';
  isConnected: boolean;
  riskAlert: RiskAlert | null;

  // Actions
  handleWsMessage: (event: string, data: any) => void;
  connectWebSocket: () => void;
}
```

---

## WebSocket Client (services/websocket.ts)
```typescript
class WebSocketManager {
  private ws: WebSocket | null = null;
  private reconnectAttempts = 0;
  private maxReconnects = 10;

  connect() {
    this.ws = new WebSocket('ws://localhost:8000/ws');

    this.ws.onmessage = (event) => {
      const { event: type, data } = JSON.parse(event.data);
      useRealtimeStore.getState().handleWsMessage(type, data);
    };

    this.ws.onclose = () => {
      if (this.reconnectAttempts < this.maxReconnects) {
        setTimeout(() => { this.connect(); this.reconnectAttempts++; }, 2000);
      }
    };

    this.ws.onopen = () => {
      this.reconnectAttempts = 0;
      useRealtimeStore.setState({ isConnected: true });
    };
  }
}

export const wsManager = new WebSocketManager();
```

---

## Key Components Implementation Notes

### PnLCard.tsx
- Use JetBrains Mono for the number
- Animate number changes (framer-motion or CSS transition)
- Green text + green background tint for positive
- Red text + red background tint for negative
- Show delta arrow (↑↓)

### GoalProgressMeter.tsx
- Pure SVG, no library needed
- Animated stroke-dasharray for progress fill
- Show both paper and live progress (two concentric rings or segments)

### TradingPanel.tsx
- Accepts `mode: "paper" | "live"` prop
- Shows provider selector at top
- When provider changes → PUT /settings/paper_provider or live_provider → invalidate queries

### TradeTable.tsx
- TanStack Table with virtual scrolling (if > 1000 rows)
- Sticky header
- Row click → opens TradeDetailModal
- P&L cell: conditional green/red coloring

---

## Sync Points with Backend (Claude)

1. **Types sync**: All TypeScript interfaces must match backend Pydantic models exactly. Reference `/docs` JSON schema.
2. **Settings save**: Every settings change calls `PUT /api/settings/{key}`. Backend effect is immediate.
3. **Broker test**: Call `POST /api/settings/broker/{broker}/test` before saving credentials.
4. **LLM test**: Call `POST /api/settings/llm/{provider}/test` before saving API key.
5. **Mode switch**: Switching broker from paper/live calls settings PUT → backend reinitializes broker adapter.
6. **WebSocket**: On component mount in Dashboard → `wsManager.connect()`. On unmount → `wsManager.disconnect()`.

---

## Build & Run

```bash
# Development
npm run dev    # starts at http://localhost:5173

# Production build
npm run build
npm run preview

# Type check
npm run type-check
```

Proxy config in vite.config.ts:
```typescript
export default {
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true }
    }
  }
}
```
