"""
Settings REST API routes.

GET  /api/settings                — all settings
PUT  /api/settings/{key}          — update single setting
PUT  /api/settings/broker/paper   — update paper broker config
PUT  /api/settings/broker/live    — update live broker config
PUT  /api/settings/llm            — update LLM config
POST /api/settings/broker/test    — test broker connection
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.brokers.factory import reset_broker
from backend.db.factory import get_db
from backend.db.models import BrokerCredential, LLMProvider, Setting

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/settings", tags=["settings"])

# H7: Map DB type 'secret' to frontend-compatible 'string' (masking the value).
# Frontend expects: 'string' | 'number' | 'boolean' | 'json'
_TYPE_MAP = {"secret": "string"}


@router.get("")
async def get_all_settings(db: AsyncSession = Depends(get_db)) -> list[dict]:
    result = await db.execute(select(Setting).order_by(Setting.key))
    settings = []
    for s in result.scalars().all():
        display_type = _TYPE_MAP.get(s.type, s.type)
        # Mask secret values
        value = s.value
        if s.type == "secret" and value:
            value = "••••••••"
        settings.append({
            "key": s.key,
            "value": value,
            "type": display_type,
            "description": s.description,
        })
    return settings


class SettingUpdate(BaseModel):
    value: str


@router.put("/{key}")
async def update_setting(
    key: str,
    body: SettingUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(select(Setting).where(Setting.key == key))
    setting = result.scalar_one_or_none()
    if setting is None:
        raise HTTPException(404, f"Setting '{key}' not found")
    setting.value = body.value
    await db.flush()
    # M10: Don't log secret values
    if setting.type == "secret":
        logger.info("Setting updated: %s = [REDACTED]", key)
    else:
        logger.info("Setting updated: %s = %s", key, body.value)
    display_type = _TYPE_MAP.get(setting.type, setting.type)
    return {"key": setting.key, "value": setting.value, "type": display_type}


class BrokerConfigUpdate(BaseModel):
    provider: str
    credentials: dict


@router.put("/broker/paper")
async def update_paper_broker(
    body: BrokerConfigUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _update_broker_config("paper", body, db)


@router.put("/broker/live")
async def update_live_broker(
    body: BrokerConfigUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _update_broker_config("live", body, db)


async def _update_broker_config(
    mode: str, body: BrokerConfigUpdate, db: AsyncSession
) -> dict:
    # M3: Fail loudly if encryption is unavailable — never store plaintext
    from backend.security.encryption import get_encryption_service
    svc = get_encryption_service()
    encrypted = svc.encrypt(json.dumps(body.credentials))

    # Upsert broker credential
    result = await db.execute(
        select(BrokerCredential).where(
            BrokerCredential.broker == body.provider,
            BrokerCredential.mode == mode,
        )
    )
    cred = result.scalar_one_or_none()
    if cred is None:
        cred = BrokerCredential(
            broker=body.provider,
            mode=mode,
            credentials_encrypted=encrypted,
            is_active=True,
        )
        db.add(cred)
    else:
        cred.credentials_encrypted = encrypted
        cred.is_active = True

    # Update the provider setting
    key = f"{mode}_provider"
    setting_result = await db.execute(select(Setting).where(Setting.key == key))
    setting = setting_result.scalar_one_or_none()
    if setting:
        setting.value = body.provider

    await db.flush()
    reset_broker(mode)
    logger.info("Broker config updated: mode=%s provider=%s", mode, body.provider)
    return {"mode": mode, "provider": body.provider, "status": "updated"}


class LLMConfigUpdate(BaseModel):
    provider: str
    model: str | None = None
    api_key: str | None = None
    is_active: bool = True


@router.put("/llm")
async def update_llm_config(
    body: LLMConfigUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(
        select(LLMProvider).where(LLMProvider.name == body.provider)
    )
    provider = result.scalar_one_or_none()
    if provider is None:
        raise HTTPException(404, f"LLM provider '{body.provider}' not found")

    if body.model:
        provider.default_model = body.model
    if body.api_key:
        # M3: Fail loudly if encryption unavailable
        from backend.security.encryption import get_encryption_service
        svc = get_encryption_service()
        provider.api_key_encrypted = svc.encrypt(body.api_key)
    provider.is_active = body.is_active

    await db.flush()
    logger.info("LLM config updated: provider=%s", body.provider)
    return {
        "provider": provider.name,
        "model": provider.default_model,
        "is_active": provider.is_active,
    }


class BrokerTestRequest(BaseModel):
    mode: str
    provider: str


@router.post("/broker/test")
async def test_broker_connection(
    body: BrokerTestRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Test broker connection by attempting to fetch positions."""
    from datetime import datetime, timezone

    try:
        if body.mode == "paper":
            from backend.brokers.paper import PaperBroker
            broker = PaperBroker()
            await broker.get_positions()
            status = "success"
            message = "Paper broker is working"
        else:
            # Load credentials from DB
            result = await db.execute(
                select(BrokerCredential).where(
                    BrokerCredential.broker == body.provider,
                    BrokerCredential.mode == body.mode,
                )
            )
            cred = result.scalar_one_or_none()
            if cred is None:
                return {"status": "failed", "message": "No credentials configured"}

            from backend.security.encryption import get_encryption_service
            svc = get_encryption_service()
            credentials = json.loads(svc.decrypt(cred.credentials_encrypted))

            # M6: Use public factory function instead of private _create_live_broker
            from backend.brokers.factory import create_live_broker
            broker = create_live_broker(body.provider, credentials)
            await broker.get_positions()
            status = "success"
            message = f"{body.provider} connection successful"

        # Update test status
        result = await db.execute(
            select(BrokerCredential).where(
                BrokerCredential.broker == body.provider,
                BrokerCredential.mode == body.mode,
            )
        )
        cred = result.scalar_one_or_none()
        if cred:
            cred.last_tested = datetime.now(timezone.utc)
            cred.test_status = status
            await db.flush()

    except Exception as exc:
        status = "failed"
        message = str(exc)

    return {"status": status, "message": message}


# ---------------------------------------------------------------------------
# Telegram notification settings
# ---------------------------------------------------------------------------
class TelegramConfigUpdate(BaseModel):
    bot_token: str
    chat_id: str
    enabled: bool = True


@router.put("/telegram")
async def update_telegram_config(
    body: TelegramConfigUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Configure Telegram bot for trade alerts."""
    from backend.security.encryption import get_encryption_service
    svc = get_encryption_service()

    # Store token encrypted, chat_id as plaintext
    for key, value in [
        ("telegram_bot_token", svc.encrypt(body.bot_token)),
        ("telegram_chat_id", body.chat_id),
        ("telegram_enabled", str(body.enabled).lower()),
    ]:
        result = await db.execute(select(Setting).where(Setting.key == key))
        setting = result.scalar_one_or_none()
        if setting is None:
            setting = Setting(key=key, value=value, type="secret" if "token" in key else "string")
            db.add(setting)
        else:
            setting.value = value
    await db.flush()

    # Reset notifier so it picks up new config
    from backend.core.notifier import reset_notifier
    reset_notifier()

    logger.info("Telegram config updated: enabled=%s", body.enabled)
    return {"status": "updated", "enabled": body.enabled}


@router.post("/telegram/test")
async def test_telegram(db: AsyncSession = Depends(get_db)) -> dict:
    """Send a test message to verify Telegram config."""
    from backend.core.notifier import get_notifier, reset_notifier
    reset_notifier()  # force reload from DB
    notifier = await get_notifier()
    if not notifier.enabled:
        return {"status": "failed", "message": "Telegram not configured or disabled"}
    ok = await notifier._send("\U00002705 <b>Test message from Algo Trading Platform</b>\n\nTelegram integration is working!")
    return {"status": "success" if ok else "failed"}
