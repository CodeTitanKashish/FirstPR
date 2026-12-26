"""Shared database-backed sliding-window rate limiter (multi-instance safe)."""

from __future__ import annotations

import time
from collections.abc import Callable

from sqlalchemy import delete, func, insert, select
from sqlalchemy.engine import Engine

from backend.ai_service import AIMentorRateLimitError
from backend.database import get_engine, rate_limit_events

ONE_MINUTE_SECONDS = 60
ONE_HOUR_SECONDS = 3600


class SharedDBRateLimiter:
    """PostgreSQL/SQLite-backed per-user rate limiter shared across instances."""

    def __init__(
        self,
        *,
        scope: str,
        per_minute: int,
        per_hour: int,
        engine_provider: Callable[[], Engine] = get_engine,
    ) -> None:
        self._scope = scope.strip()
        self._per_minute = max(1, int(per_minute))
        self._per_hour = max(self._per_minute, int(per_hour))
        self._engine_provider = engine_provider

    def check_and_record(self, user_id: int, *, now_epoch: int | None = None) -> None:
        now = int(now_epoch if now_epoch is not None else time.time())
        hour_cutoff = now - ONE_HOUR_SECONDS
        minute_cutoff = now - ONE_MINUTE_SECONDS

        eng = self._engine_provider()
        with eng.begin() as conn:
            # Prune expired rows for this user/scope opportunistically.
            conn.execute(
                delete(rate_limit_events).where(
                    rate_limit_events.c.user_id == int(user_id),
                    rate_limit_events.c.scope == self._scope,
                    rate_limit_events.c.created_at_epoch <= hour_cutoff,
                )
            )

            minute_count = int(
                conn.execute(
                    select(func.count()).where(
                        rate_limit_events.c.user_id == int(user_id),
                        rate_limit_events.c.scope == self._scope,
                        rate_limit_events.c.created_at_epoch > minute_cutoff,
                    )
                ).scalar_one()
            )
            if minute_count >= self._per_minute:
                raise AIMentorRateLimitError(
                    f"Rate limit exceeded ({self._per_minute} requests per minute). Please wait a moment."
                )

            hour_count = int(
                conn.execute(
                    select(func.count()).where(
                        rate_limit_events.c.user_id == int(user_id),
                        rate_limit_events.c.scope == self._scope,
                        rate_limit_events.c.created_at_epoch > hour_cutoff,
                    )
                ).scalar_one()
            )
            if hour_count >= self._per_hour:
                raise AIMentorRateLimitError(
                    f"Rate limit exceeded ({self._per_hour} requests per hour). Please try again later."
                )

            conn.execute(
                insert(rate_limit_events).values(
                    user_id=int(user_id),
                    scope=self._scope,
                    created_at_epoch=now,
                )
            )
