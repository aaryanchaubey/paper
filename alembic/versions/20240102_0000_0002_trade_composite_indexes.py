"""trade_composite_indexes

Revision ID: 0002
Revises: 0001
Create Date: 2024-01-02 00:00:00.000000

Replace single-column trade indexes with composite indexes optimised for
the most common query patterns:

  Dashboard:  WHERE mode=? ORDER BY entry_time DESC
  Trade list: WHERE mode=? AND status=? ORDER BY entry_time DESC

Keeps single-column indexes on symbol and strategy for per-symbol/strategy
lookups.

Drops: ix_trades_mode, ix_trades_entry_time, ix_trades_status
Adds:  ix_trades_mode_status_entry, ix_trades_mode_entry_time
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop redundant single-column indexes (covered by new composites)
    op.drop_index("ix_trades_mode", table_name="trades")
    op.drop_index("ix_trades_entry_time", table_name="trades")
    op.drop_index("ix_trades_status", table_name="trades")

    # Create composite indexes for common query patterns
    op.create_index(
        "ix_trades_mode_status_entry",
        "trades",
        ["mode", "status", "entry_time"],
    )
    op.create_index(
        "ix_trades_mode_entry_time",
        "trades",
        ["mode", "entry_time"],
    )


def downgrade() -> None:
    # Remove composite indexes
    op.drop_index("ix_trades_mode_status_entry", table_name="trades")
    op.drop_index("ix_trades_mode_entry_time", table_name="trades")

    # Restore single-column indexes
    op.create_index("ix_trades_mode", "trades", ["mode"])
    op.create_index("ix_trades_entry_time", "trades", ["entry_time"])
    op.create_index("ix_trades_status", "trades", ["status"])
