"""Pluggable SMS provider for phone OTP delivery.

Default is `console`, which just logs the code — fine for local/dev/demo where
nobody has real SMS credentials yet. To go live, set ``SMS_PROVIDER=twilio`` and
``TWILIO_*`` in `.env`; add another branch here for a different provider (e.g. a
Pakistani aggregator) without touching the auth router.
"""

from __future__ import annotations

import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class SmsDeliveryError(RuntimeError):
    pass


def _send_console(phone: str, code: str) -> None:
    # Deliberately loud — this is the only "delivery" in dev/demo mode.
    logger.warning("SMS_PROVIDER=console — OTP for %s is %s (not actually sent)", phone, code)


def _send_twilio(phone: str, code: str) -> None:
    s = get_settings()
    if not (s.TWILIO_ACCOUNT_SID and s.TWILIO_AUTH_TOKEN and s.TWILIO_FROM_NUMBER):
        raise SmsDeliveryError("SMS_PROVIDER=twilio but TWILIO_* credentials are not set")
    try:
        from twilio.rest import Client  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SmsDeliveryError("twilio package not installed — add it to requirements.txt") from exc
    client = Client(s.TWILIO_ACCOUNT_SID, s.TWILIO_AUTH_TOKEN)
    client.messages.create(
        to=phone,
        from_=s.TWILIO_FROM_NUMBER,
        body=f"Your GO In Works verification code is {code}. It expires in {s.OTP_TTL_MINUTES} minutes.",
    )


def send_otp_sms(phone: str, code: str) -> None:
    provider = (get_settings().SMS_PROVIDER or "console").strip().lower()
    if provider == "twilio":
        _send_twilio(phone, code)
        return
    _send_console(phone, code)
