import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as homara


class AgataTodoDayPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        temp_path = Path(self.temp_dir.name)
        self.db_patch = patch.object(homara, "DB_FILE", temp_path / "homara.sqlite3")
        self.auth_patch = patch.object(homara, "TAILSCALE_AUTH_FILE", temp_path / "tailscale_auth.json")
        self.db_patch.start()
        self.auth_patch.start()
        homara.TAILSCALE_AUTH_FILE.write_text(
            json.dumps({"allowed_users": ["owner@example.com"]}),
            encoding="utf-8",
        )
        homara.init_db()
        for index, (text, start, end) in enumerate((
            ("Bad putzen", "09:00", "09:30"),
            ("Kueche putzen", "09:30", "10:15"),
            ("Wohnzimmer aufraeumen", "10:15", "10:45"),
        )):
            homara.create_week_todo({
                "text": text,
                "project": "Haushaltsarbeiten",
                "week_start": "2026-06-01",
                "day": 0,
                "planned_time": start,
                "planned_end_time": end,
                "status": "open",
                "sort_order": index,
            })
        homara.create_week_todo({
            "text": "ComfyUI testen und aufraeumen",
            "project": "Lernen",
            "week_start": "2026-06-01",
            "day": 0,
            "planned_time": "",
            "planned_end_time": "",
            "status": "open",
            "sort_order": 0,
        })

    def tearDown(self):
        self.auth_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_household_day_schedules_existing_household_todos(self):
        action = homara.detect_voice_action(
            "Plane mir bitte einen Haushaltstag mit allen Todos ab 15:00 Uhr."
        )

        self.assertEqual(action["type"], "todo_reschedule")
        self.assertEqual(action["payload"]["source"], "todo_day_plan")
        moves = action["payload"]["moves"]
        self.assertEqual([move["text"] for move in moves], [
            "Bad putzen",
            "Kueche putzen",
            "Wohnzimmer aufraeumen",
        ])
        self.assertEqual(
            [(move["planned_time"], move["planned_end_time"]) for move in moves],
            [("15:00", "15:30"), ("15:30", "16:15"), ("16:15", "16:45")],
        )
        self.assertNotIn("ComfyUI testen und aufraeumen", [move["text"] for move in moves])

    def test_household_day_without_time_asks_for_start_time(self):
        action = homara.detect_voice_action(
            "Plane mir bitte einen Haushaltstag mit allen Todos."
        )

        self.assertEqual(action["type"], "missing")
        self.assertIn("Uhrzeit", action["reply"])

    def test_tool_confirmation_remains_visible_in_chat_history(self):
        action = homara.detect_voice_action(
            "Plane mir bitte einen Haushaltstag mit allen Todos ab 15:00 Uhr."
        )
        description = homara.describe_pending_action(action)
        reply = homara.agata_tool_actions.confirmation_message(action, description)

        _clean, status, reason = homara.classify_voice_chat_message("agata", reply)

        self.assertEqual(status, "approved")
        self.assertEqual(reason, "")


if __name__ == "__main__":
    unittest.main()
