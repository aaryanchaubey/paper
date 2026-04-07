# Phase Developments — Full Broker Integration & Platform Expansion

> **Created:** 2026-02-25
> **Status:** Planning Complete — Ready for Implementation
> **Agents:** Agent 1 (Phases 1, 3, 5, 7, 9) · Agent 2 (Phases 2, 4, 6, 8, 10)

---

## Current State Summary

All 3 broker adapters (Dhan, Zerodha, Shoonya) implement only **7 basic methods** from `BaseBroker`:
`place_order`, `cancel_order`, `get_order_status`, `get_positions`, `get_pnl`, `get_quote`, `get_capabilities`

This covers ~20% of each broker's API surface. Market data runs entirely on **yfinance** (30s+ stale, rate-limited). No websocket streaming, no option chain data, no holdings, no funds, no GTT, no advanced order types exist.

---

## Agent Assignment Matrix

| Phase | Title | Agent | Dependencies |
|-------|-------|-------|-------------|
| **Phase 1** | Extend BaseBroker + Core Methods | **Agent 1** | None |
| **Phase 2** | Native Broker Market Data | **Agent 2** | None |
| **Phase 3** | WebSocket / Real-time Streaming | **Agent 1** | Phase 2 |
| **Phase 4** | Live Option Chain + F&O Data | **Agent 2** | Phase 2 |
| **Phase 5** | Advanced Order Types + Trader Controls | **Agent 1** | Phase 1 |
| **Phase 6** | Data Cleaning + Enrichment Pipeline | **Agent 2** | Phase 2 |
| **Phase 7** | LLM Decision Engine | **Agent 1** | Phase 6 |
| **Phase 8** | Holdings, EDIS, Funds & Statements | **Agent 2** | Phase 1 |
| **Phase 9** | Postbacks + Event-Driven Architecture | **Agent 1** | Phase 3, 5 |
| **Phase 10** | Multi-Exchange + Multi-Segment | **Agent 2** | Phase 1, 2 |

---

## Parallel Execution Plan

```
Sprint 1 (no deps):     Agent 1 → Phase 1    |    Agent 2 → Phase 2
Sprint 2 (after S1):    Agent 1 → Phase 3    |    Agent 2 → Phase 4
Sprint 3 (after S2):    Agent 1 → Phase 5    |    Agent 2 → Phase 6
Sprint 4 (after S3):    Agent 1 → Phase 7    |    Agent 2 → Phase 8
Sprint 5 (after S4):    Agent 1 → Phase 9    |    Agent 2 → Phase 10
```

---

## File Index

| Doc | File |
|-----|------|
| Phase 1 | [PHASE_01_BROKER_CORE.md](./PHASE_01_BROKER_CORE.md) |
| Phase 2 | [PHASE_02_NATIVE_MARKET_DATA.md](./PHASE_02_NATIVE_MARKET_DATA.md) |
| Phase 3 | [PHASE_03_WEBSOCKET_STREAMING.md](./PHASE_03_WEBSOCKET_STREAMING.md) |
| Phase 4 | [PHASE_04_LIVE_OPTION_CHAIN.md](./PHASE_04_LIVE_OPTION_CHAIN.md) |
| Phase 5 | [PHASE_05_ADVANCED_ORDERS.md](./PHASE_05_ADVANCED_ORDERS.md) |
| Phase 6 | [PHASE_06_DATA_PIPELINE.md](./PHASE_06_DATA_PIPELINE.md) |
| Phase 7 | [PHASE_07_LLM_DECISION_ENGINE.md](./PHASE_07_LLM_DECISION_ENGINE.md) |
| Phase 8 | [PHASE_08_HOLDINGS_FUNDS.md](./PHASE_08_HOLDINGS_FUNDS.md) |
| Phase 9 | [PHASE_09_EVENT_DRIVEN.md](./PHASE_09_EVENT_DRIVEN.md) |
| Phase 10 | [PHASE_10_MULTI_EXCHANGE.md](./PHASE_10_MULTI_EXCHANGE.md) |

---

## Conventions

- All new code follows existing patterns in the codebase
- Async-first (`async def` + `asyncio.to_thread` for sync SDK calls)
- Lazy imports inside methods to avoid circular imports
- `try/except` with `logger.error(..., exc_info=True)` on all broker calls
- Pydantic `BaseModel` for all new data structures in `base.py`
- Tests in `tests/` matching `test_<module>.py` pattern
- Run `pytest tests/ -q` after each phase — all existing 718 tests must still pass
