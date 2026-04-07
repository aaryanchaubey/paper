"""
SQLAlchemy 2.0 ORM models for the algo trading platform.

All 10 tables defined here. Uses JSON().with_variant(JSONB, "postgresql")
for cross-database compatibility — automatically uses JSONB on PostgreSQL
and plain JSON on SQLite/MySQL.
"""
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    ForeignKey,
)
from sqlalchemy.types import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, relationship


# ---------------------------------------------------------------------------
# Cross-DB JSON type — JSONB on PostgreSQL, JSON everywhere else.
# Resolved per-dialect at DDL/query time, not at import time.
# ---------------------------------------------------------------------------
_JsonType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Declarative Base (SQLAlchemy 2.0)
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# 1. settings
# ---------------------------------------------------------------------------
class Setting(Base):
    """
    Powers ALL runtime pluggability from the UI.
    key is unique; value is always stored as text and cast by the application.
    type hints how the UI should render / validate the value.
    """
    __tablename__ = "settings"

    id          = Column(Integer, primary_key=True)
    key         = Column(String(100), unique=True, nullable=False, index=True)
    value       = Column(Text, nullable=True)
    type        = Column(String(20), nullable=False, default="string")  # string | number | secret
    description = Column(Text, nullable=True)
    updated_at  = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    def __repr__(self) -> str:
        return f"<Setting(key={self.key!r}, value={self.value!r}, type={self.type!r})>"


# ---------------------------------------------------------------------------
# 2. broker_credentials
# ---------------------------------------------------------------------------
class BrokerCredential(Base):
    """Encrypted credentials per broker per mode. UNIQUE(broker, mode)."""
    __tablename__ = "broker_credentials"

    id                   = Column(Integer, primary_key=True)
    broker               = Column(String(50), nullable=False)
    mode                 = Column(String(20), nullable=False)   # paper | live
    credentials_encrypted = Column(Text, nullable=True)         # Fernet-encrypted JSON blob
    is_active            = Column(Boolean, default=False, nullable=False)
    last_tested          = Column(DateTime(timezone=True), nullable=True)
    test_status          = Column(String(20), nullable=True)    # success | failed | pending
    created_at           = Column(DateTime(timezone=True), default=_utcnow)
    updated_at           = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        UniqueConstraint("broker", "mode", name="uq_broker_mode"),
    )

    def __repr__(self) -> str:
        return f"<BrokerCredential(broker={self.broker!r}, mode={self.mode!r}, active={self.is_active})>"


# ---------------------------------------------------------------------------
# 3. strategies
# ---------------------------------------------------------------------------
class Strategy(Base):
    """Strategy configs. params stored as JSONB; trade stats denormalised for speed."""
    __tablename__ = "strategies"

    id             = Column(Integer, primary_key=True)
    name           = Column(String(100), unique=True, nullable=False, index=True)
    display_name   = Column(String(200), nullable=True)
    description    = Column(Text, nullable=True)
    paper_enabled  = Column(Boolean, default=False, nullable=False)
    live_enabled   = Column(Boolean, default=False, nullable=False)
    params         = Column(_JsonType, nullable=True)
    # Denormalised trade stats (refreshed by background job)
    total_trades   = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    total_pnl      = Column(Numeric(15, 2), default=0)
    win_rate       = Column(Float, default=0)
    avg_pnl        = Column(Float, default=0)
    created_at     = Column(DateTime(timezone=True), default=_utcnow)
    updated_at     = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    def __repr__(self) -> str:
        return f"<Strategy(name={self.name!r}, paper={self.paper_enabled}, live={self.live_enabled})>"


# ---------------------------------------------------------------------------
# 4. trades
# ---------------------------------------------------------------------------
class Trade(Base):
    """
    Paper + live trades in one table.  `mode` column separates them.

    Composite indexes optimised for the most common query patterns:
      - Dashboard:  WHERE mode=? ORDER BY entry_time DESC
      - Trade list: WHERE mode=? AND status=? ORDER BY entry_time DESC
      - Per-symbol / per-strategy lookups
    """
    __tablename__ = "trades"

    id                = Column(Integer, primary_key=True)
    trade_id          = Column(String(100), unique=True, nullable=False)  # internal UUID
    mode              = Column(String(20), nullable=False)                 # paper | live
    symbol            = Column(String(50), nullable=False)
    strategy          = Column(String(100), nullable=True)
    side              = Column(String(10), nullable=False)                 # BUY | SELL
    quantity          = Column(Integer, nullable=False)
    entry_price       = Column(Numeric(15, 4), nullable=True)
    exit_price        = Column(Numeric(15, 4), nullable=True)
    stop_loss         = Column(Numeric(15, 4), nullable=True)
    target            = Column(Numeric(15, 4), nullable=True)
    entry_time        = Column(DateTime(timezone=True), nullable=True)
    exit_time         = Column(DateTime(timezone=True), nullable=True)
    status            = Column(String(20), nullable=False, default="pending")  # pending | open | closed | cancelled
    pnl               = Column(Numeric(15, 2), nullable=True)
    pnl_pct           = Column(Float, nullable=True)
    brokerage         = Column(Numeric(15, 2), default=0)
    net_pnl           = Column(Numeric(15, 2), nullable=True)
    signal_confidence = Column(Float, nullable=True)
    exit_reason       = Column(String(100), nullable=True)
    broker_order_id   = Column(String(100), nullable=True)
    llm_review        = Column(_JsonType, nullable=True)   # structured LLM analysis
    created_at        = Column(DateTime(timezone=True), default=_utcnow)
    updated_at        = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        # Composite: dashboard + trade list queries (most frequent)
        Index("ix_trades_mode_status_entry", "mode", "status", "entry_time"),
        Index("ix_trades_mode_entry_time",   "mode", "entry_time"),
        # Single-column: per-symbol and per-strategy lookups
        Index("ix_trades_symbol",   "symbol"),
        Index("ix_trades_strategy", "strategy"),
    )

    def __repr__(self) -> str:
        return (
            f"<Trade(id={self.trade_id!r}, mode={self.mode!r}, "
            f"symbol={self.symbol!r}, side={self.side!r}, status={self.status!r}, "
            f"pnl={self.pnl})>"
        )


# ---------------------------------------------------------------------------
# 5. daily_pnl
# ---------------------------------------------------------------------------
class DailyPnL(Base):
    """Aggregated daily P&L with separate paper and live columns."""
    __tablename__ = "daily_pnl"

    id                = Column(Integer, primary_key=True)
    date              = Column(Date, unique=True, nullable=False, index=True)
    # Paper
    paper_pnl         = Column(Numeric(15, 2), default=0)
    paper_pnl_pct     = Column(Float, default=0)
    paper_trades      = Column(Integer, default=0)
    paper_wins        = Column(Integer, default=0)
    paper_capital_eod = Column(Numeric(15, 2), nullable=True)
    # Live
    live_pnl          = Column(Numeric(15, 2), default=0)
    live_pnl_pct      = Column(Float, default=0)
    live_trades       = Column(Integer, default=0)
    live_wins         = Column(Integer, default=0)
    live_capital_eod  = Column(Numeric(15, 2), nullable=True)
    # Summary
    market_mood       = Column(String(50), nullable=True)
    llm_summary       = Column(Text, nullable=True)
    created_at        = Column(DateTime(timezone=True), default=_utcnow)
    updated_at        = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


# ---------------------------------------------------------------------------
# 6. capital_history
# ---------------------------------------------------------------------------
class CapitalHistory(Base):
    """Daily capital snapshots per mode — powers the goal-tracking chart."""
    __tablename__ = "capital_history"

    id             = Column(Integer, primary_key=True)
    date           = Column(Date, nullable=False)
    mode           = Column(String(20), nullable=False)            # paper | live
    capital        = Column(Numeric(15, 2), nullable=False)
    daily_pnl      = Column(Numeric(15, 2), default=0)
    cumulative_pnl = Column(Numeric(15, 2), default=0)
    peak_capital   = Column(Numeric(15, 2), nullable=True)
    drawdown_pct   = Column(Float, default=0)
    created_at     = Column(DateTime(timezone=True), default=_utcnow)

    __table_args__ = (
        UniqueConstraint("date", "mode", name="uq_capital_history_date_mode"),
        Index("ix_capital_history_date_mode", "date", "mode"),
    )


# ---------------------------------------------------------------------------
# 7. goals
# ---------------------------------------------------------------------------
class Goal(Base):
    """Goal configuration — default target is 10 Crore (₹100,000,000)."""
    __tablename__ = "goals"

    id                    = Column(Integer, primary_key=True)
    name                  = Column(String(200), nullable=False)
    target_amount         = Column(Numeric(20, 2), nullable=False, default=100_000_000)
    initial_capital       = Column(Numeric(15, 2), nullable=True)
    start_date            = Column(Date, nullable=True)
    estimated_completion  = Column(Date, nullable=True)
    current_live_capital  = Column(Numeric(15, 2), default=0)
    current_paper_capital = Column(Numeric(15, 2), default=0)
    progress_pct          = Column(Float, default=0)
    daily_growth_rate     = Column(Float, nullable=True)    # % needed daily to hit target
    monthly_topup         = Column(Numeric(15, 2), default=0)
    created_at            = Column(DateTime(timezone=True), default=_utcnow)
    updated_at            = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    milestones = relationship("GoalMilestone", back_populates="goal", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# 8. goal_milestones
# ---------------------------------------------------------------------------
class GoalMilestone(Base):
    """Progress markers on the path to the goal."""
    __tablename__ = "goal_milestones"

    id               = Column(Integer, primary_key=True)
    goal_id          = Column(Integer, ForeignKey("goals.id", ondelete="CASCADE"), nullable=True)
    label            = Column(String(100), nullable=False)   # e.g. "1Cr", "50L"
    target_amount    = Column(Numeric(20, 2), nullable=False)
    achieved         = Column(Boolean, default=False, nullable=False)
    achieved_date    = Column(Date, nullable=True)
    achieved_capital = Column(Numeric(15, 2), nullable=True)
    mode             = Column(String(20), nullable=True)     # paper | live | null (either)

    goal = relationship("Goal", back_populates="milestones")


# ---------------------------------------------------------------------------
# 9. llm_providers
# ---------------------------------------------------------------------------
class LLMProvider(Base):
    """LLM provider registry. api_key stored Fernet-encrypted."""
    __tablename__ = "llm_providers"

    id                = Column(Integer, primary_key=True)
    name              = Column(String(100), unique=True, nullable=False, index=True)
    display_name      = Column(String(200), nullable=True)
    default_model     = Column(String(200), nullable=True)
    api_key_encrypted = Column(Text, nullable=True)          # Fernet-encrypted
    base_url          = Column(String(500), nullable=True)
    is_active         = Column(Boolean, default=False, nullable=False)
    fallback_order    = Column(Integer, default=99)          # lower = higher priority
    # Usage stats (rolling totals, refreshed by background job)
    total_calls       = Column(Integer, default=0)
    total_tokens      = Column(Integer, default=0)
    total_cost_usd    = Column(Numeric(10, 6), default=0)
    created_at        = Column(DateTime(timezone=True), default=_utcnow)
    updated_at        = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    def __repr__(self) -> str:
        return f"<LLMProvider(name={self.name!r}, model={self.default_model!r}, active={self.is_active})>"


# ---------------------------------------------------------------------------
# 10. llm_logs
# ---------------------------------------------------------------------------
class LLMLog(Base):
    """Every LLM API call logged for cost tracking and debugging."""
    __tablename__ = "llm_logs"

    id                = Column(Integer, primary_key=True)
    provider          = Column(String(100), nullable=False)
    model             = Column(String(200), nullable=True)
    call_type         = Column(String(100), nullable=True)   # signal | review | summary | etc.
    prompt_tokens     = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens      = Column(Integer, default=0)
    cost_usd          = Column(Numeric(10, 6), default=0)
    response_time_ms  = Column(Integer, nullable=True)
    success           = Column(Boolean, default=True, nullable=False)
    error_message     = Column(Text, nullable=True)
    created_at        = Column(DateTime(timezone=True), default=_utcnow)

    __table_args__ = (
        Index("ix_llm_logs_created_at", "created_at"),
        Index("ix_llm_logs_provider",   "provider"),
    )

    def __repr__(self) -> str:
        return (
            f"<LLMLog(provider={self.provider!r}, model={self.model!r}, "
            f"tokens={self.total_tokens}, cost=${self.cost_usd}, ok={self.success})>"
        )
