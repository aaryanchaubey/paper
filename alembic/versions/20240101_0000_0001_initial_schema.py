"""initial_schema

Revision ID: 0001
Revises:
Create Date: 2024-01-01 00:00:00.000000

Creates all 10 core tables for the algo trading platform:
  settings, broker_credentials, strategies, trades, daily_pnl,
  capital_history, goals, goal_milestones, llm_providers, llm_logs
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.types.TypeEngine:
    """Return JSONB for PostgreSQL, JSON for everything else."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        return postgresql.JSONB()
    return sa.JSON()


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. settings
    # ------------------------------------------------------------------
    op.create_table(
        "settings",
        sa.Column("id",          sa.Integer(),     primary_key=True),
        sa.Column("key",         sa.String(100),   nullable=False),
        sa.Column("value",       sa.Text(),         nullable=True),
        sa.Column("type",        sa.String(20),    nullable=False, server_default="string"),
        sa.Column("description", sa.Text(),         nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )
    op.create_index("ix_settings_key", "settings", ["key"], unique=True)

    # ------------------------------------------------------------------
    # 2. broker_credentials
    # ------------------------------------------------------------------
    op.create_table(
        "broker_credentials",
        sa.Column("id",                    sa.Integer(),              primary_key=True),
        sa.Column("broker",                sa.String(50),             nullable=False),
        sa.Column("mode",                  sa.String(20),             nullable=False),
        sa.Column("credentials_encrypted", sa.Text(),                 nullable=True),
        sa.Column("is_active",             sa.Boolean(),              nullable=False, server_default="false"),
        sa.Column("last_tested",           sa.DateTime(timezone=True), nullable=True),
        sa.Column("test_status",           sa.String(20),             nullable=True),
        sa.Column("created_at",            sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",            sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("broker", "mode", name="uq_broker_mode"),
    )

    # ------------------------------------------------------------------
    # 3. strategies
    # ------------------------------------------------------------------
    op.create_table(
        "strategies",
        sa.Column("id",             sa.Integer(),              primary_key=True),
        sa.Column("name",           sa.String(100),            nullable=False),
        sa.Column("display_name",   sa.String(200),            nullable=True),
        sa.Column("description",    sa.Text(),                 nullable=True),
        sa.Column("paper_enabled",  sa.Boolean(),              nullable=False, server_default="false"),
        sa.Column("live_enabled",   sa.Boolean(),              nullable=False, server_default="false"),
        sa.Column("params",         _json_type(),              nullable=True),
        sa.Column("total_trades",   sa.Integer(),              server_default="0"),
        sa.Column("winning_trades", sa.Integer(),              server_default="0"),
        sa.Column("total_pnl",      sa.Numeric(15, 2),         server_default="0"),
        sa.Column("win_rate",       sa.Float(),                server_default="0"),
        sa.Column("avg_pnl",        sa.Float(),                server_default="0"),
        sa.Column("created_at",     sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",     sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_strategies_name", "strategies", ["name"], unique=True)

    # ------------------------------------------------------------------
    # 4. trades
    # ------------------------------------------------------------------
    op.create_table(
        "trades",
        sa.Column("id",                sa.Integer(),              primary_key=True),
        sa.Column("trade_id",          sa.String(100),            nullable=False),
        sa.Column("mode",              sa.String(20),             nullable=False),
        sa.Column("symbol",            sa.String(50),             nullable=False),
        sa.Column("strategy",          sa.String(100),            nullable=True),
        sa.Column("side",              sa.String(10),             nullable=False),
        sa.Column("quantity",          sa.Integer(),              nullable=False),
        sa.Column("entry_price",       sa.Numeric(15, 4),         nullable=True),
        sa.Column("exit_price",        sa.Numeric(15, 4),         nullable=True),
        sa.Column("stop_loss",         sa.Numeric(15, 4),         nullable=True),
        sa.Column("target",            sa.Numeric(15, 4),         nullable=True),
        sa.Column("entry_time",        sa.DateTime(timezone=True), nullable=True),
        sa.Column("exit_time",         sa.DateTime(timezone=True), nullable=True),
        sa.Column("status",            sa.String(20),             nullable=False, server_default="pending"),
        sa.Column("pnl",               sa.Numeric(15, 2),         nullable=True),
        sa.Column("pnl_pct",           sa.Float(),                nullable=True),
        sa.Column("brokerage",         sa.Numeric(15, 2),         server_default="0"),
        sa.Column("net_pnl",           sa.Numeric(15, 2),         nullable=True),
        sa.Column("signal_confidence", sa.Float(),                nullable=True),
        sa.Column("exit_reason",       sa.String(100),            nullable=True),
        sa.Column("broker_order_id",   sa.String(100),            nullable=True),
        sa.Column("llm_review",        _json_type(),              nullable=True),
        sa.Column("created_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("trade_id", name="uq_trades_trade_id"),
    )
    op.create_index("ix_trades_mode",       "trades", ["mode"])
    op.create_index("ix_trades_symbol",     "trades", ["symbol"])
    op.create_index("ix_trades_entry_time", "trades", ["entry_time"])
    op.create_index("ix_trades_status",     "trades", ["status"])
    op.create_index("ix_trades_strategy",   "trades", ["strategy"])

    # ------------------------------------------------------------------
    # 5. daily_pnl
    # ------------------------------------------------------------------
    op.create_table(
        "daily_pnl",
        sa.Column("id",                sa.Integer(),              primary_key=True),
        sa.Column("date",              sa.Date(),                 nullable=False),
        sa.Column("paper_pnl",         sa.Numeric(15, 2),         server_default="0"),
        sa.Column("paper_pnl_pct",     sa.Float(),                server_default="0"),
        sa.Column("paper_trades",      sa.Integer(),              server_default="0"),
        sa.Column("paper_wins",        sa.Integer(),              server_default="0"),
        sa.Column("paper_capital_eod", sa.Numeric(15, 2),         nullable=True),
        sa.Column("live_pnl",          sa.Numeric(15, 2),         server_default="0"),
        sa.Column("live_pnl_pct",      sa.Float(),                server_default="0"),
        sa.Column("live_trades",       sa.Integer(),              server_default="0"),
        sa.Column("live_wins",         sa.Integer(),              server_default="0"),
        sa.Column("live_capital_eod",  sa.Numeric(15, 2),         nullable=True),
        sa.Column("market_mood",       sa.String(50),             nullable=True),
        sa.Column("llm_summary",       sa.Text(),                 nullable=True),
        sa.Column("created_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("date", name="uq_daily_pnl_date"),
    )
    op.create_index("ix_daily_pnl_date", "daily_pnl", ["date"], unique=True)

    # ------------------------------------------------------------------
    # 6. capital_history
    # ------------------------------------------------------------------
    op.create_table(
        "capital_history",
        sa.Column("id",             sa.Integer(),              primary_key=True),
        sa.Column("date",           sa.Date(),                 nullable=False),
        sa.Column("mode",           sa.String(20),             nullable=False),
        sa.Column("capital",        sa.Numeric(15, 2),         nullable=False),
        sa.Column("daily_pnl",      sa.Numeric(15, 2),         server_default="0"),
        sa.Column("cumulative_pnl", sa.Numeric(15, 2),         server_default="0"),
        sa.Column("peak_capital",   sa.Numeric(15, 2),         nullable=True),
        sa.Column("drawdown_pct",   sa.Float(),                server_default="0"),
        sa.Column("created_at",     sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("date", "mode", name="uq_capital_history_date_mode"),
    )
    op.create_index("ix_capital_history_date_mode", "capital_history", ["date", "mode"])

    # ------------------------------------------------------------------
    # 7. goals
    # ------------------------------------------------------------------
    op.create_table(
        "goals",
        sa.Column("id",                    sa.Integer(),              primary_key=True),
        sa.Column("name",                  sa.String(200),            nullable=False),
        sa.Column("target_amount",         sa.Numeric(20, 2),         nullable=False),
        sa.Column("initial_capital",       sa.Numeric(15, 2),         nullable=True),
        sa.Column("start_date",            sa.Date(),                 nullable=True),
        sa.Column("estimated_completion",  sa.Date(),                 nullable=True),
        sa.Column("current_live_capital",  sa.Numeric(15, 2),         server_default="0"),
        sa.Column("current_paper_capital", sa.Numeric(15, 2),         server_default="0"),
        sa.Column("progress_pct",          sa.Float(),                server_default="0"),
        sa.Column("daily_growth_rate",     sa.Float(),                nullable=True),
        sa.Column("monthly_topup",         sa.Numeric(15, 2),         server_default="0"),
        sa.Column("created_at",            sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",            sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ------------------------------------------------------------------
    # 8. goal_milestones
    # ------------------------------------------------------------------
    op.create_table(
        "goal_milestones",
        sa.Column("id",               sa.Integer(),    primary_key=True),
        sa.Column("goal_id",          sa.Integer(),    sa.ForeignKey("goals.id", ondelete="CASCADE"), nullable=True),
        sa.Column("label",            sa.String(100),  nullable=False),
        sa.Column("target_amount",    sa.Numeric(20, 2), nullable=False),
        sa.Column("achieved",         sa.Boolean(),    nullable=False, server_default="false"),
        sa.Column("achieved_date",    sa.Date(),       nullable=True),
        sa.Column("achieved_capital", sa.Numeric(15, 2), nullable=True),
        sa.Column("mode",             sa.String(20),   nullable=True),
    )
    op.create_index("ix_goal_milestones_goal_id", "goal_milestones", ["goal_id"])

    # ------------------------------------------------------------------
    # 9. llm_providers
    # ------------------------------------------------------------------
    op.create_table(
        "llm_providers",
        sa.Column("id",                sa.Integer(),              primary_key=True),
        sa.Column("name",              sa.String(100),            nullable=False),
        sa.Column("display_name",      sa.String(200),            nullable=True),
        sa.Column("default_model",     sa.String(200),            nullable=True),
        sa.Column("api_key_encrypted", sa.Text(),                 nullable=True),
        sa.Column("base_url",          sa.String(500),            nullable=True),
        sa.Column("is_active",         sa.Boolean(),              nullable=False, server_default="false"),
        sa.Column("fallback_order",    sa.Integer(),              server_default="99"),
        sa.Column("total_calls",       sa.Integer(),              server_default="0"),
        sa.Column("total_tokens",      sa.Integer(),              server_default="0"),
        sa.Column("total_cost_usd",    sa.Numeric(10, 6),         server_default="0"),
        sa.Column("created_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("name", name="uq_llm_providers_name"),
    )
    op.create_index("ix_llm_providers_name", "llm_providers", ["name"], unique=True)

    # ------------------------------------------------------------------
    # 10. llm_logs
    # ------------------------------------------------------------------
    op.create_table(
        "llm_logs",
        sa.Column("id",                sa.Integer(),              primary_key=True),
        sa.Column("provider",          sa.String(100),            nullable=False),
        sa.Column("model",             sa.String(200),            nullable=True),
        sa.Column("call_type",         sa.String(100),            nullable=True),
        sa.Column("prompt_tokens",     sa.Integer(),              server_default="0"),
        sa.Column("completion_tokens", sa.Integer(),              server_default="0"),
        sa.Column("total_tokens",      sa.Integer(),              server_default="0"),
        sa.Column("cost_usd",          sa.Numeric(10, 6),         server_default="0"),
        sa.Column("response_time_ms",  sa.Integer(),              nullable=True),
        sa.Column("success",           sa.Boolean(),              nullable=False, server_default="true"),
        sa.Column("error_message",     sa.Text(),                 nullable=True),
        sa.Column("created_at",        sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_llm_logs_created_at", "llm_logs", ["created_at"])
    op.create_index("ix_llm_logs_provider",   "llm_logs", ["provider"])


def downgrade() -> None:
    # Drop in reverse order of foreign-key dependencies
    op.drop_table("llm_logs")
    op.drop_table("llm_providers")
    op.drop_table("goal_milestones")
    op.drop_table("goals")
    op.drop_table("capital_history")
    op.drop_table("daily_pnl")
    op.drop_table("trades")
    op.drop_table("strategies")
    op.drop_table("broker_credentials")
    op.drop_table("settings")
