"""
Fernet symmetric encryption for API keys and broker credentials.

Security contract
-----------------
* The master key lives ONLY in the ENCRYPTION_KEY environment variable.
* The key is never logged, stored in the database, or included in error messages.
* Every encrypt/decrypt call is isolated — no key material leaks into tracebacks.
* generate_key() is a one-time bootstrap helper; run it locally and paste the
  result into your .env file.  Never commit .env to version control.

Usage
-----
    from backend.security.encryption import get_encryption_service

    svc = get_encryption_service()
    cipher = svc.encrypt("my-secret-api-key")
    plain  = svc.decrypt(cipher)

    # One-time key generation (run from a Python REPL or CLI):
    from backend.security.encryption import EncryptionService
    print(EncryptionService.generate_key())
"""
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


class EncryptionError(Exception):
    """Raised when encrypt / decrypt fails. No sensitive data in the message."""


class EncryptionService:
    """
    Fernet-based encryption service.

    Fernet guarantees:
    - AES-128-CBC encryption with PKCS7 padding
    - HMAC-SHA256 authentication (tamper detection)
    - Timestamp embedded in token (enables key rotation / TTL in future)
    """

    def __init__(self) -> None:
        raw_key = os.getenv("ENCRYPTION_KEY", "").strip()
        if not raw_key:
            raise EnvironmentError(
                "ENCRYPTION_KEY environment variable is not set. "
                "Generate one with: python -c \"from backend.security.encryption import "
                "EncryptionService; print(EncryptionService.generate_key())\""
            )

        try:
            from cryptography.fernet import Fernet

            key_bytes = raw_key.encode() if isinstance(raw_key, str) else raw_key
            self._fernet = Fernet(key_bytes)
        except Exception:
            # Do NOT include the key or any key-derived info in the message.
            raise EnvironmentError(
                "ENCRYPTION_KEY is not a valid Fernet key. "
                "It must be a 32-byte URL-safe base64-encoded string. "
                "Re-generate it with EncryptionService.generate_key()."
            )

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def encrypt(self, plaintext: str) -> str:
        """
        Encrypt *plaintext* and return a URL-safe base64 ciphertext string.

        Empty / None input returns empty string — callers don't need to guard.
        Raises EncryptionError on failure (no key material in the exception).
        """
        if not plaintext:
            return ""
        try:
            return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        except Exception as exc:
            # Log only the exception type, not the message, to avoid leaking data.
            logger.error("encrypt() failed: %s", type(exc).__name__)
            raise EncryptionError("Encryption failed. Check logs for details.") from None

    def decrypt(self, ciphertext: str) -> str:
        """
        Decrypt *ciphertext* and return the original plaintext string.

        Empty / None input returns empty string.
        Raises EncryptionError on failure (wrong key, tampered token, etc.).
        """
        if not ciphertext:
            return ""
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except Exception as exc:
            logger.error("decrypt() failed: %s", type(exc).__name__)
            raise EncryptionError(
                "Decryption failed — ciphertext may be corrupted or encrypted with a different key."
            ) from None

    def is_encrypted(self, value: str) -> bool:
        """
        Heuristic check — returns True if *value* looks like a Fernet token.
        Does NOT verify the HMAC; use decrypt() for that.
        """
        # Fernet tokens start with 'gAAAAAB' (version byte 0x80 base64-encoded)
        return bool(value) and value.startswith("gAAAAAB")

    # ------------------------------------------------------------------
    # Bootstrap helper
    # ------------------------------------------------------------------

    @staticmethod
    def generate_key() -> str:
        """
        Generate a fresh 256-bit Fernet key encoded as URL-safe base64.

        Run ONCE during initial setup and store the result in ENCRYPTION_KEY.
        Example::

            python -c "from backend.security.encryption import EncryptionService; \\
                       print(EncryptionService.generate_key())"
        """
        from cryptography.fernet import Fernet

        return Fernet.generate_key().decode("ascii")


# ---------------------------------------------------------------------------
# Singleton — lazily initialised on first call
# ---------------------------------------------------------------------------
_service: Optional[EncryptionService] = None


def get_encryption_service() -> EncryptionService:
    """
    Return the process-wide EncryptionService singleton.

    Thread-safe enough for async/ASGI usage — Python's GIL protects the
    single assignment even without an explicit lock.
    """
    global _service
    if _service is None:
        _service = EncryptionService()
    return _service


def reset_encryption_service() -> None:
    """Force re-initialisation on next call. Useful in tests that rotate keys."""
    global _service
    _service = None
