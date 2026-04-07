"""
F6 — AI-powered smart alerts service.

Generates contextual, actionable alert messages instead of mechanical notifications.
"""
import json
import logging

from backend.llm.factory import get_llm_client
from backend.prompts.alerts import build_trade_alert_prompt, build_risk_alert_prompt

logger = logging.getLogger(__name__)


async def generate_trade_alert(event: dict) -> dict:
    """
    Generate an AI-authored alert for a trade event.

    Returns dict with: headline, body, urgency, action
    """
    user_prompt, system_prompt = build_trade_alert_prompt(event)
    client = get_llm_client()

    try:
        response = await client.complete(
            prompt=user_prompt,
            system=system_prompt,
            max_tokens=300,
            temperature=0.3,
        )
        parsed = json.loads(response.content)
        return {
            "headline": parsed.get("headline", "Trade Alert"),
            "body": parsed.get("body", ""),
            "urgency": parsed.get("urgency", "info"),
            "action": parsed.get("action", ""),
        }
    except Exception:
        logger.warning("Smart alert generation failed", exc_info=True)
        # Fallback to mechanical alert
        trade = event.get("trade", {})
        evt = event.get("event_type", "trade_event")
        return {
            "headline": f"{evt.upper()}: {trade.get('symbol', '?')}",
            "body": f"{trade.get('strategy', '')} {trade.get('side', '')} "
                    f"P&L: Rs.{trade.get('pnl', 0):+,.2f}",
            "urgency": "info",
            "action": "",
        }


async def generate_risk_alert(risk_data: dict) -> dict:
    """
    Generate an AI-authored risk warning alert.

    Returns dict with: headline, body, urgency, action
    """
    user_prompt, system_prompt = build_risk_alert_prompt(risk_data)
    client = get_llm_client()

    try:
        response = await client.complete(
            prompt=user_prompt,
            system=system_prompt,
            max_tokens=300,
            temperature=0.2,
        )
        parsed = json.loads(response.content)
        return {
            "headline": parsed.get("headline", "Risk Alert"),
            "body": parsed.get("body", ""),
            "urgency": parsed.get("urgency", "warning"),
            "action": parsed.get("action", ""),
        }
    except Exception:
        logger.warning("Risk alert generation failed", exc_info=True)
        return {
            "headline": f"RISK: {risk_data.get('alert_type', 'unknown')}",
            "body": risk_data.get("details", ""),
            "urgency": "warning",
            "action": "",
        }
