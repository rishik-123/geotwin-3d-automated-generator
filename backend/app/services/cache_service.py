"""Redis caching and per-provider rate-limiting utilities."""

import json
import logging
import time
from threading import Lock
from typing import Any, Optional

import redis

from app.core.config import Settings

logger = logging.getLogger(__name__)


class CacheService:
    """Thread-safe Redis cache with graceful in-memory fallback when Redis is unavailable."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._rate_lock = Lock()
        self._mem_lock = Lock()
        self._last_call: dict[str, float] = {}
        self._mem_cache: dict[str, tuple[float, str]] = {}
        self._client: Optional[redis.Redis] = None
        self._redis_disabled = False

    def _get_client(self) -> Optional[redis.Redis]:
        if self._redis_disabled:
            return None
        if self._client is None:
            try:
                self._client = redis.Redis.from_url(
                    self._settings.redis_url,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                    decode_responses=True,
                )
            except Exception as exc:
                logger.warning("Failed to initialize Redis client, using in-memory cache: %s", exc)
                self._redis_disabled = True
                return None
        return self._client

    def get_json(self, key: str) -> Optional[Any]:
        client = self._get_client()
        if client is not None:
            try:
                raw = client.get(key)
                if raw is None:
                    return None
                return json.loads(raw)
            except Exception as exc:
                logger.warning("Redis unavailable, switching to in-memory cache (%s)", exc)
                self._redis_disabled = True
        with self._mem_lock:
            entry = self._mem_cache.get(key)
            if entry is None:
                return None
            expires_at, raw = entry
            if time.monotonic() > expires_at:
                self._mem_cache.pop(key, None)
                return None
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> bool:
        ttl = ttl_seconds or self._settings.cache_ttl_seconds
        serialized = json.dumps(value)
        client = self._get_client()
        if client is not None:
            try:
                client.setex(key, ttl, serialized)
                return True
            except Exception as exc:
                logger.warning("Redis unavailable, switching to in-memory cache (%s)", exc)
                self._redis_disabled = True
        with self._mem_lock:
            if len(self._mem_cache) >= 256:
                self._mem_cache.pop(next(iter(self._mem_cache)))
            self._mem_cache[key] = (time.monotonic() + ttl, serialized)
        return True

    def pop_json(self, key: str) -> Optional[Any]:
        """Atomically fetch and delete a JSON key (single-use consumption)."""
        client = self._get_client()
        if client is None:
            return None
        try:
            raw: Any = None
            getdel = getattr(client, "getdel", None)
            if callable(getdel):
                try:
                    raw = getdel(key)
                except Exception as exc:
                    if "unknown command" in str(exc).lower() or "getdel" in str(exc).lower():
                        raw = self._pop_json_fallback(client, key)
                    else:
                        raise
            else:
                raw = self._pop_json_fallback(client, key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception as exc:
            logger.warning("Redis POP failed for key %s: %s", key, exc)
            return None

    @staticmethod
    def _pop_json_fallback(client: redis.Redis, key: str) -> Optional[Any]:
        try:
            pipe = client.pipeline(transaction=True)
            pipe.get(key)
            pipe.delete(key)
            results = pipe.execute()
            return results[0] if results else None
        except Exception:
            raw = client.get(key)
            if raw is not None:
                client.delete(key)
            return raw

    def acquire_lock(self, key: str, ttl_seconds: int = 300) -> bool:
        """Acquire a non-blocking distributed Redis lock to prevent duplicate job execution."""
        client = self._get_client()
        if client is None:
            return True
        try:
            return bool(client.set(key, "1", nx=True, ex=ttl_seconds))
        except Exception:
            return True

    def release_lock(self, key: str) -> None:
        client = self._get_client()
        if client is None:
            return
        try:
            client.delete(key)
        except Exception:
            pass

    def enforce_rate_limit(self, provider_key: str, min_interval_seconds: float = 1.0) -> None:
        """Ensure minimum interval between outbound requests to a rate-limited provider."""
        with self._rate_lock:
            now = time.monotonic()
            last = self._last_call.get(provider_key, 0.0)
            elapsed = now - last
            if elapsed < min_interval_seconds:
                time.sleep(min_interval_seconds - elapsed)
            self._last_call[provider_key] = time.monotonic()
