"""
Dhan WebSocket streams — market feed and order updates.

Market Feed:
  - URL: wss://api-feed.dhan.co?version=2&token={token}&clientId={clientId}&authType=2
  - Subscribe: JSON {"RequestCode": 15, "InstrumentCount": N, "InstrumentList": [...]}
  - Disconnect: {"RequestCode": 12}
  - Receives binary packets: Ticker (Code 2), Quote (Code 4), Full (Code 8)
  - Max: 5 connections x 5000 instruments each

Order Updates:
  - URL: wss://api-order-update.dhan.co
  - Auth: {"LoginReq": {"MsgCode": 42, "ClientId": "...", "Token": "..."}}
  - Receives JSON order status updates
"""
from __future__ import annotations

import asyncio
import json
import logging
import struct
from typing import Callable, Optional

from backend.data.streams.base_stream import BasePriceStream, BaseOrderStream

logger = logging.getLogger(__name__)

# Dhan binary packet header: 2 bytes for message code
_TICKER_CODE = 2
_QUOTE_CODE = 4
_FULL_CODE = 8


class DhanPriceStream(BasePriceStream):
    """Dhan market feed WebSocket client."""

    def __init__(self, credentials: dict, on_tick: Callable) -> None:
        super().__init__(credentials, on_tick)
        self._ws = None
        self._recv_task: Optional[asyncio.Task] = None
        self._subscribed: set[str] = set()

    async def connect(self) -> None:
        try:
            import websockets
            token = self._credentials.get("access_token", "")
            client_id = self._credentials.get("client_id", "")
            url = (
                f"wss://api-feed.dhan.co"
                f"?version=2&token={token}&clientId={client_id}&authType=2"
            )
            self._ws = await websockets.connect(url, ping_interval=10)
            self._connected = True
            self._recv_task = asyncio.create_task(self._receive_loop())
            logger.info("Dhan price stream connected")
        except Exception as exc:
            logger.error("Dhan price stream connection failed: %s", exc)
            self._connected = False

    async def disconnect(self) -> None:
        if self._ws:
            try:
                await self._ws.send(json.dumps({"RequestCode": 12}))
                await self._ws.close()
            except Exception:
                pass
        if self._recv_task:
            self._recv_task.cancel()
        self._connected = False
        self._subscribed.clear()
        logger.info("Dhan price stream disconnected")

    async def subscribe(self, symbols: list[str]) -> None:
        if not self._ws or not self._connected:
            return
        instruments = []
        for sym in symbols:
            instruments.append({
                "ExchangeSegment": "NSE_EQ",
                "SecurityId": sym,
            })
        msg = {
            "RequestCode": 15,
            "InstrumentCount": len(instruments),
            "InstrumentList": instruments,
        }
        await self._ws.send(json.dumps(msg))
        self._subscribed.update(symbols)

    async def unsubscribe(self, symbols: list[str]) -> None:
        if not self._ws or not self._connected:
            return
        instruments = []
        for sym in symbols:
            instruments.append({
                "ExchangeSegment": "NSE_EQ",
                "SecurityId": sym,
            })
        msg = {
            "RequestCode": 16,  # Unsubscribe code
            "InstrumentCount": len(instruments),
            "InstrumentList": instruments,
        }
        await self._ws.send(json.dumps(msg))
        self._subscribed -= set(symbols)

    async def _receive_loop(self) -> None:
        """Continuously receive and parse market data packets."""
        try:
            async for message in self._ws:
                if isinstance(message, bytes):
                    tick = self._parse_binary(message)
                    if tick:
                        await self._on_tick(tick)
                elif isinstance(message, str):
                    # JSON control messages
                    logger.debug("Dhan WS text: %s", message[:200])
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.error("Dhan price stream error: %s", exc)
            self._connected = False

    def _parse_binary(self, data: bytes) -> Optional[dict]:
        """Parse Dhan binary market data packet."""
        if len(data) < 10:
            return None
        try:
            # Dhan ticker format (minimum): msg_code (2B), security_id (4B), ltp (4B float)
            # Full format has more fields — we extract the essentials
            msg_code = struct.unpack("<H", data[0:2])[0]

            if msg_code in (_TICKER_CODE, _QUOTE_CODE, _FULL_CODE):
                security_id = str(struct.unpack("<I", data[2:6])[0])
                ltp = struct.unpack("<f", data[6:10])[0]
                tick = {
                    "symbol": security_id,
                    "ltp": round(ltp, 2),
                    "source": "dhan",
                }
                # Quote mode has additional fields
                if msg_code >= _QUOTE_CODE and len(data) >= 26:
                    tick["open"] = round(struct.unpack("<f", data[10:14])[0], 2)
                    tick["high"] = round(struct.unpack("<f", data[14:18])[0], 2)
                    tick["low"] = round(struct.unpack("<f", data[18:22])[0], 2)
                    tick["close"] = round(struct.unpack("<f", data[22:26])[0], 2)
                if msg_code >= _QUOTE_CODE and len(data) >= 30:
                    tick["volume"] = struct.unpack("<I", data[26:30])[0]
                return tick
        except Exception as exc:
            logger.debug("Dhan binary parse error: %s", exc)
        return None


class DhanOrderStream(BaseOrderStream):
    """Dhan order update WebSocket client."""

    def __init__(self, credentials: dict, on_update: Callable) -> None:
        super().__init__(credentials, on_update)
        self._ws = None
        self._recv_task: Optional[asyncio.Task] = None

    async def connect(self) -> None:
        try:
            import websockets
            self._ws = await websockets.connect("wss://api-order-update.dhan.co")
            # Send auth message
            auth = {
                "LoginReq": {
                    "MsgCode": 42,
                    "ClientId": self._credentials.get("client_id", ""),
                    "Token": self._credentials.get("access_token", ""),
                    "UserType": "SELF",
                }
            }
            await self._ws.send(json.dumps(auth))
            self._connected = True
            self._recv_task = asyncio.create_task(self._receive_loop())
            logger.info("Dhan order stream connected")
        except Exception as exc:
            logger.error("Dhan order stream connection failed: %s", exc)
            self._connected = False

    async def disconnect(self) -> None:
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
        if self._recv_task:
            self._recv_task.cancel()
        self._connected = False
        logger.info("Dhan order stream disconnected")

    async def _receive_loop(self) -> None:
        try:
            async for message in self._ws:
                if isinstance(message, str):
                    try:
                        data = json.loads(message)
                        update = {
                            "broker": "dhan",
                            "broker_order_id": data.get("orderId", ""),
                            "status": data.get("orderStatus", ""),
                            "symbol": data.get("securityId", ""),
                            "side": data.get("transactionType", ""),
                            "quantity": data.get("tradedQuantity", data.get("quantity", 0)),
                            "price": data.get("tradedPrice", 0),
                            "raw": data,
                        }
                        await self._on_update(update)
                    except json.JSONDecodeError:
                        pass
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.error("Dhan order stream error: %s", exc)
            self._connected = False
