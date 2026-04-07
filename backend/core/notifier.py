"""
Notification Service — Telegram bot integration for trade alerts.

Sends alerts via the Telegram Bot API using httpx (already in requirements).
No new dependencies needed.

Configuration (stored in settings table):
- telegram_bot_token: Bot token from @BotFather
- telegram_chat_id: Chat/group ID to send messages to
- telegram_enabled: Enable/disable Telegram notifications

Usage:
    notifier = get_notifier()
    await notifier.send_trade_alert(trade_dict)
    await notifier.send_eod_summary(summary_dict)
"""
from __future__ import annotations

import logging
from typing import Optional

import httpx

from backend.db.factory import get_session_factory
from backend.db.models import Setting

from sqlalchemy import select

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/sendMessage"


class TelegramNotifier:
    """Sends formatted alerts via Telegram Bot API."""

    def __init__(self, bot_token: str, chat_id: str, enabled: bool = True) -> None:
        self._token = bot_token
        self._chat_id = chat_id
        self._enabled = enabled
        self._client = httpx.AsyncClient(timeout=10.0)

    @property
    def enabled(self) -> bool:
        return self._enabled and bool(self._token) and bool(self._chat_id)

    async def _send(self, text: str, parse_mode: str = "HTML") -> bool:
        """Send a message via Telegram. Returns True on success."""
        if not self.enabled:
            return False
        try:
            url = TELEGRAM_API_BASE.format(token=self._token)
            resp = await self._client.post(url, json={
                "chat_id": self._chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True,
            })
            if resp.status_code != 200:
                logger.warning("Telegram send failed: %s", resp.text[:200])
                return False
            return True
        except Exception as exc:
            logger.warning("Telegram send error: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Alert formatters
    # ------------------------------------------------------------------

    async def send_trade_entry(self, trade: dict) -> bool:
        """Alert on new trade entry."""
        side_emoji = "\U0001F7E2" if trade.get("side") == "BUY" else "\U0001F534"
        text = (
            f"{side_emoji} <b>Trade Entry</b>\n"
            f"<b>{trade.get('side')}</b> {trade.get('quantity')} x "
            f"<b>{trade.get('symbol')}</b> @ {trade.get('price', 0):.2f}\n"
            f"Strategy: {trade.get('strategy', 'N/A')}\n"
            f"SL: {trade.get('stop_loss', 'N/A')} | Target: {trade.get('target', 'N/A')}\n"
            f"Confidence: {trade.get('confidence', 0):.0%}\n"
            f"Mode: {trade.get('mode', 'paper').upper()}"
        )
        return await self._send(text)

    async def send_trade_exit(self, trade: dict) -> bool:
        """Alert on trade exit with P&L."""
        pnl = trade.get("net_pnl", 0)
        pnl_emoji = "\U00002705" if pnl >= 0 else "\U0000274C"
        text = (
            f"{pnl_emoji} <b>Trade Exit</b>\n"
            f"<b>{trade.get('symbol')}</b> | {trade.get('side')} {trade.get('quantity')} qty\n"
            f"Entry: {trade.get('entry_price', 0):.2f} | Exit: {trade.get('exit_price', 0):.2f}\n"
            f"P&L: <b>Rs.{pnl:+.2f}</b> ({trade.get('pnl_pct', 0):+.2f}%)\n"
            f"Reason: {trade.get('exit_reason', 'N/A')}\n"
            f"Mode: {trade.get('mode', 'paper').upper()}"
        )
        return await self._send(text)

    async def send_eod_summary(self, summary: dict) -> bool:
        """Daily P&L summary at market close."""
        pnl = summary.get("net_pnl", 0)
        emoji = "\U0001F4C8" if pnl >= 0 else "\U0001F4C9"
        text = (
            f"{emoji} <b>EOD Summary — {summary.get('date', 'Today')}</b>\n\n"
            f"Net P&L: <b>Rs.{pnl:+.2f}</b>\n"
            f"Trades: {summary.get('trades', 0)} "
            f"(W: {summary.get('wins', 0)} | L: {summary.get('trades', 0) - summary.get('wins', 0)})\n"
            f"Win Rate: {summary.get('win_rate', 0):.1f}%\n"
            f"Capital: Rs.{summary.get('eod_capital', 0):,.2f}\n"
            f"Drawdown: {summary.get('drawdown_pct', 0):.2f}%\n"
            f"Mode: {summary.get('mode', 'paper').upper()}"
        )
        return await self._send(text)

    async def send_risk_alert(self, alert: dict) -> bool:
        """Risk management alert."""
        severity = alert.get("severity", "info")
        emoji = {"info": "\U00002139", "warning": "\U000026A0", "critical": "\U0001F6A8"}.get(severity, "\U00002139")
        text = (
            f"{emoji} <b>Risk Alert [{severity.upper()}]</b>\n\n"
            f"{alert.get('message', 'Unknown risk event')}\n"
            f"Type: {alert.get('type', 'N/A')}"
        )
        return await self._send(text)

    async def send_milestone(self, label: str, capital: float, mode: str) -> bool:
        """Goal milestone achievement."""
        text = (
            f"\U0001F3C6 <b>Milestone Reached!</b>\n\n"
            f"<b>{label}</b> milestone achieved!\n"
            f"Capital: Rs.{capital:,.2f}\n"
            f"Mode: {mode.upper()}"
        )
        return await self._send(text)

    async def send_signal(self, signal: dict) -> bool:
        """Strategy signal notification (even if not auto-executing)."""
        text = (
            f"\U0001F4E1 <b>Signal: {signal.get('action')} {signal.get('symbol')}</b>\n"
            f"Strategy: {signal.get('strategy')}\n"
            f"Price: {signal.get('price', 0):.2f}\n"
            f"Confidence: {signal.get('confidence', 0):.0%}\n"
            f"Reason: {signal.get('reason', 'N/A')}"
        )
        return await self._send(text)


# ---------------------------------------------------------------------------
# Singleton with lazy loading from DB settings
# ---------------------------------------------------------------------------
_notifier: Optional[TelegramNotifier] = None


async def get_notifier() -> TelegramNotifier:
    """Return the process-wide TelegramNotifier, loading config from DB."""
    global _notifier
    if _notifier is not None:
        return _notifier

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(select(Setting))
            settings = {s.key: s.value for s in result.scalars().all()}

        token = settings.get("telegram_bot_token", "")
        chat_id = settings.get("telegram_chat_id", "")
        enabled = settings.get("telegram_enabled", "false").lower() == "true"

        # Decrypt token if encrypted
        if token and token.startswith("gAAAAAB"):
            try:
                from backend.security.encryption import get_encryption_service
                svc = get_encryption_service()
                token = svc.decrypt(token)
            except Exception:
                pass

        _notifier = TelegramNotifier(bot_token=token, chat_id=chat_id, enabled=enabled)
    except Exception:
        _notifier = TelegramNotifier(bot_token="", chat_id="", enabled=False)

    return _notifier


def reset_notifier() -> None:
    """Force re-initialization from DB. Called when settings change."""
    global _notifier
    _notifier = None
