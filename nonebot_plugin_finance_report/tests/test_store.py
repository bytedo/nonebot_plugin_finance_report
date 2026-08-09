from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from store import SubscriptionStore, normalize_time


class StoreTests(unittest.TestCase):
    def test_normalize_time_accepts_single_digit_hour(self):
        self.assertEqual(normalize_time("8:00"), "08:00")
        self.assertEqual(normalize_time("23:59"), "23:59")
        self.assertIsNone(normalize_time("24:00"))
        self.assertIsNone(normalize_time("8"))
        self.assertIsNone(normalize_time("8:00 9:00"))

    def test_each_session_has_one_replaceable_subscription(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "subscriptions.json"
            store = SubscriptionStore(path)
            first = store.set("group", "100", "8:00")
            second = store.set("group", "100", "09:30")
            store.set("private", "100", "10:00")

            self.assertEqual(first.time, "08:00")
            self.assertEqual(second.time, "09:30")
            self.assertEqual(store.get("group", "100").time, "09:30")
            self.assertEqual(store.get("private", "100").time, "10:00")
            self.assertEqual(len(store.all()), 2)

            restored = SubscriptionStore(path)
            self.assertEqual(restored.get("group", "100").time, "09:30")
            self.assertTrue(restored.remove("group", "100"))
            self.assertFalse(restored.remove("group", "100"))

    def test_legacy_env_values_are_imported_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "subscriptions.json"
            store = SubscriptionStore(
                path,
                legacy_groups=["100", "bad"],
                legacy_users=["200"],
                legacy_time="8:00",
            )
            self.assertEqual(store.get("group", "100").time, "08:00")
            self.assertEqual(store.get("private", "200").time, "08:00")

            restored = SubscriptionStore(
                path,
                legacy_groups=["999"],
                legacy_time="09:00",
            )
            self.assertIsNone(restored.get("group", "999"))
            self.assertEqual(len(restored.all()), 2)

    def test_corrupt_file_does_not_prevent_later_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "subscriptions.json"
            path.write_text("{not-json", encoding="utf-8")

            store = SubscriptionStore(path)
            self.assertEqual(store.all(), ())
            store.set("private", "200", "08:00")

            restored = SubscriptionStore(path)
            self.assertEqual(restored.get("private", "200").time, "08:00")

    def test_due_and_mark_sent_are_idempotent_for_a_day(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "subscriptions.json"
            store = SubscriptionStore(path)
            subscription = store.set("group", "100", "08:00")
            today = date(2026, 8, 3)

            self.assertEqual(store.due("08:00", today), (subscription,))
            store.mark_sent([subscription.key], today)
            self.assertEqual(store.due("08:00", today), ())
            store.set("group", "100", "8:00")
            self.assertEqual(store.due("08:00", today), ())
            store.set("group", "100", "09:00")
            self.assertEqual(len(store.due("09:00", today)), 1)
            self.assertEqual(len(store.due("09:00", date(2026, 8, 4))), 1)


if __name__ == "__main__":
    unittest.main()
