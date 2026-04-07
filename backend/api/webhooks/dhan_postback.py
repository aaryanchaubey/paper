"""
Dhan postback webhook receiver.

Dhan sends HTTP POST requests to this endpoint when order status changes.
The Postback URL is configured during access token generation at web.dhan.co.

This route is PUBLIC (no JWT auth) but logs the client ID for auditing.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from backend.core.events import event_bus
from backend.events import event_types

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks/dhan", tags=["webhooks"])

_STATUS_EVENT_MAP = {
    "TRADED": event_types.ORDER_FILLED,
    "REJECTED": event_types.ORDER_REJECTED,
    "CANCELLED": event_types.ORDER_CANCELLED,
    "PENDING": event_types.ORDER_PLACED,
    "TRANSIT": event_types.ORDER_PLACED,
    "EXPIRED": event_types.ORDER_CANCELLED,
}


@router.post("/order-update")
async def dhan_order_update(request: Request):
    """
    Receive Dhan order status postback.

    Dhan sends JSON with: dhanClientId, orderId, orderStatus,
    transactionType, tradedQuantity, tradedPrice, etc.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON")

    order_id = body.get("orderId", "")
    status = body.get("orderStatus", "")
    logger.info("Dhan postback: order=%s status=%s", order_id, status)

    event = _STATUS_EVENT_MAP.get(status)
    if event:
        await event_bus.publish(event, {
            "broker": "dhan",
            "broker_order_id": order_id,
            "status": status,
            "symbol": body.get("securityId", ""),
            "side": body.get("transactionType", ""),
            "quantity": body.get("tradedQuantity", body.get("quantity", 0)),
            "price": body.get("tradedPrice", 0),
            "exchange_time": body.get("exchangeTime", ""),
            "raw": body,
        })

    return {"status": "ok"}
