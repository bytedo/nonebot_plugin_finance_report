from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable


TIME_PATTERN = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")
SESSION_TYPES = frozenset({"group", "private"})


def normalize_time(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not TIME_PATTERN.fullmatch(text):
        return None
    hour, minute = text.split(":", 1)
    return f"{int(hour):02d}:{minute}"


def session_key(session_type: str, target_id: object) -> str | None:
    if session_type not in SESSION_TYPES:
        return None
    value = str(target_id).strip()
    if not value.isdigit():
        return None
    return f"{session_type}:{value}"


@dataclass(frozen=True, slots=True)
class Subscription:
    session_type: str
    target_id: str
    time: str
    last_sent_date: str | None = None

    @property
    def key(self) -> str:
        return f"{self.session_type}:{self.target_id}"

    def to_dict(self) -> dict[str, str | None]:
        return {
            "session_type": self.session_type,
            "target_id": self.target_id,
            "time": self.time,
            "last_sent_date": self.last_sent_date,
        }

    @classmethod
    def from_dict(cls, value: object) -> Subscription | None:
        if not isinstance(value, dict):
            return None
        session_type = value.get("session_type")
        target_id = value.get("target_id")
        schedule_time = normalize_time(value.get("time"))
        key = session_key(session_type, target_id) if isinstance(session_type, str) else None
        if key is None or schedule_time is None:
            return None

        last_sent = value.get("last_sent_date")
        if not isinstance(last_sent, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", last_sent):
            last_sent = None
        return cls(session_type, str(target_id).strip(), schedule_time, last_sent)


class SubscriptionStore:
    """Persistent per-session schedule store.

    The legacy environment values are imported only when the data file does
    not exist. Subsequent changes are written exclusively to this JSON file.
    """

    def __init__(
        self,
        path: Path,
        *,
        legacy_groups: Iterable[object] = (),
        legacy_users: Iterable[object] = (),
        legacy_time: object = "08:00",
    ) -> None:
        self.path = path
        self._subscriptions: dict[str, Subscription] = {}
        self._load(legacy_groups, legacy_users, legacy_time)

    def _load(
        self,
        legacy_groups: Iterable[object],
        legacy_users: Iterable[object],
        legacy_time: object,
    ) -> None:
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                values = payload.get("subscriptions", {}) if isinstance(payload, dict) else {}
                if isinstance(values, dict):
                    for value in values.values():
                        subscription = Subscription.from_dict(value)
                        if subscription is not None:
                            self._subscriptions[subscription.key] = subscription
            except (OSError, json.JSONDecodeError, UnicodeError):
                # A later successful command can replace a damaged file.
                self._subscriptions.clear()
            return

        schedule_time = normalize_time(legacy_time) or "08:00"
        for target_id in legacy_groups:
            self._add_legacy("group", target_id, schedule_time)
        for target_id in legacy_users:
            self._add_legacy("private", target_id, schedule_time)
        self._save()

    def _add_legacy(self, session_type: str, target_id: object, schedule_time: str) -> None:
        key = session_key(session_type, target_id)
        if key is None:
            return
        normalized_id = key.split(":", 1)[1]
        self._subscriptions[key] = Subscription(session_type, normalized_id, schedule_time)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        payload = {
            "version": 1,
            "subscriptions": {
                key: subscription.to_dict()
                for key, subscription in sorted(self._subscriptions.items())
            },
        }
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, self.path)

    def get(self, session_type: str, target_id: object) -> Subscription | None:
        key = session_key(session_type, target_id)
        return self._subscriptions.get(key) if key is not None else None

    def set(self, session_type: str, target_id: object, schedule_time: object) -> Subscription:
        key = session_key(session_type, target_id)
        normalized_time = normalize_time(schedule_time)
        if key is None or normalized_time is None:
            raise ValueError("invalid subscription")
        normalized_id = key.split(":", 1)[1]
        current = self._subscriptions.get(key)
        last_sent = (
            current.last_sent_date
            if current is not None and current.time == normalized_time
            else None
        )
        subscription = Subscription(session_type, normalized_id, normalized_time, last_sent)
        self._subscriptions[key] = subscription
        self._save()
        return subscription

    def remove(self, session_type: str, target_id: object) -> bool:
        key = session_key(session_type, target_id)
        if key is None or key not in self._subscriptions:
            return False
        del self._subscriptions[key]
        self._save()
        return True

    def due(self, schedule_time: str, today: date) -> tuple[Subscription, ...]:
        return tuple(
            subscription
            for subscription in self._subscriptions.values()
            if subscription.time == schedule_time
            and subscription.last_sent_date != today.isoformat()
        )

    def mark_sent(self, keys: Iterable[str], today: date) -> None:
        target_date = today.isoformat()
        changed = False
        for key in keys:
            current = self._subscriptions.get(key)
            if current is None or current.last_sent_date == target_date:
                continue
            self._subscriptions[key] = Subscription(
                current.session_type,
                current.target_id,
                current.time,
                target_date,
            )
            changed = True
        if changed:
            self._save()

    def all(self) -> tuple[Subscription, ...]:
        return tuple(self._subscriptions.values())
