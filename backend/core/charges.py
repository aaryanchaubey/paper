"""
Centralized brokerage and Indian regulatory charges calculator.

Single source of truth for all charge calculations across the platform.
Used by: order_manager, scheduler, analytics, backtester.

Indian Equity Intraday Charges (2024-25 rates):
- Brokerage: Rs.20 flat per order or 0.03% (whichever is lower)
- STT: 0.025% on sell-side value
- Exchange (NSE): 0.00325% on total turnover
- GST: 18% on (brokerage + exchange charges)
- SEBI Fee: Rs.10 per crore turnover
- Stamp Duty: 0.003% on buy-side value
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# Default rates
DEFAULT_BROKERAGE_PER_LEG = Decimal("20.00")
BROKERAGE_PCT = Decimal("0.0003")  # 0.03%
STT_RATE = Decimal("0.00025")  # 0.025% sell-side
EXCHANGE_NSE_RATE = Decimal("0.0000325")  # 0.00325%
GST_RATE = Decimal("0.18")  # 18%
SEBI_FEE_PER_CRORE = Decimal("10")  # Rs.10 per crore
STAMP_DUTY_RATE = Decimal("0.00003")  # 0.003% buy-side


@dataclass
class ChargeBreakdown:
    """Full charge breakdown for a trade."""
    brokerage: Decimal
    stt: Decimal
    exchange_charges: Decimal
    gst: Decimal
    sebi_fee: Decimal
    stamp_duty: Decimal

    @property
    def total(self) -> Decimal:
        return self.brokerage + self.stt + self.exchange_charges + self.gst + self.sebi_fee + self.stamp_duty

    def to_dict(self) -> dict:
        return {
            "brokerage": float(self.brokerage),
            "stt": float(self.stt),
            "exchange_charges": float(self.exchange_charges),
            "gst": float(self.gst),
            "sebi_fee": float(self.sebi_fee),
            "stamp_duty": float(self.stamp_duty),
            "total_charges": float(self.total),
        }


class BrokerageCalculator:
    """
    Centralized charge calculator.

    Usage:
        calc = BrokerageCalculator()
        entry_brokerage = calc.entry_brokerage()
        exit_brokerage = calc.exit_brokerage()
        total = calc.round_trip_brokerage()
        full = calc.full_charges(qty=50, entry_price=2500.0, exit_price=2550.0)
    """

    def __init__(self, per_leg: Decimal = DEFAULT_BROKERAGE_PER_LEG) -> None:
        self.per_leg = per_leg

    def entry_brokerage(self) -> Decimal:
        """Brokerage for the entry order leg."""
        return self.per_leg

    def exit_brokerage(self) -> Decimal:
        """Brokerage for the exit order leg."""
        return self.per_leg

    def round_trip_brokerage(self) -> Decimal:
        """Total brokerage for a complete entry + exit trade."""
        return self.per_leg * 2

    def full_charges(
        self,
        qty: int,
        entry_price: float,
        exit_price: float,
    ) -> ChargeBreakdown:
        """
        Compute full Indian equity intraday charges for a completed trade.

        Includes: brokerage, STT, exchange charges, GST, SEBI fee, stamp duty.
        """
        buy_value = Decimal(str(entry_price)) * qty
        sell_value = Decimal(str(exit_price)) * qty
        total_turnover = buy_value + sell_value

        brokerage = min(self.round_trip_brokerage(), total_turnover * BROKERAGE_PCT)
        stt = sell_value * STT_RATE
        exchange = total_turnover * EXCHANGE_NSE_RATE
        gst = (brokerage + exchange) * GST_RATE
        sebi = (total_turnover / 10_000_000) * SEBI_FEE_PER_CRORE
        stamp = buy_value * STAMP_DUTY_RATE

        return ChargeBreakdown(
            brokerage=brokerage.quantize(Decimal("0.01")),
            stt=stt.quantize(Decimal("0.01")),
            exchange_charges=exchange.quantize(Decimal("0.01")),
            gst=gst.quantize(Decimal("0.01")),
            sebi_fee=sebi.quantize(Decimal("0.01")),
            stamp_duty=stamp.quantize(Decimal("0.01")),
        )


# Module-level singleton
_calculator = BrokerageCalculator()


def get_calculator() -> BrokerageCalculator:
    return _calculator
