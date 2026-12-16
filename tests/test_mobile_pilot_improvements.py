import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as homara


class MobilePilotImprovementsTests(unittest.TestCase):
    def setUp(self):
        test_root = Path(__file__).resolve().parents[1] / ".test-tmp"
        test_root.mkdir(exist_ok=True)
        self.temp_dir = tempfile.TemporaryDirectory(dir=test_root)
        self.db_patch = patch.object(homara, "DB_FILE", Path(self.temp_dir.name) / "homara.sqlite3")
        self.auth_file = Path(self.temp_dir.name) / "tailscale_auth.json"
        self.auth_file.write_text(json.dumps({"allowed_users": ["owner@example.com"]}), encoding="utf-8")
        self.auth_patch = patch.object(homara, "TAILSCALE_AUTH_FILE", self.auth_file)
        self.db_patch.start()
        self.auth_patch.start()
        homara.init_db()
        self.client = homara.app.test_client()
        self.headers = {"Tailscale-User-Login": "owner@example.com"}

    def tearDown(self):
        homara.set_last_voice_action_result(None)
        self.auth_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_mobile_page_contains_planning_and_notebook_controls(self):
        page = self.client.get("/mobile", headers=self.headers)
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('id="todoScheduleDialog"', html)
        self.assertIn('id="notebookCreateDialog"', html)
        self.assertIn('id="noteSubcategoryFilter"', html)
        self.assertIn('id="noteSubcategory"', html)
        self.assertIn('id="nextActionDone"', html)
        self.assertIn("mobile_app.js?v=12", html)

    def test_todo_can_be_scheduled_and_unscheduled(self):
        project_id = homara.create_project({"name": "HOMARA", "category": "Eigene Projekte"})
        todo_id = homara.create_project_todo(project_id, {"text": "Mobile planen"})
        planned = self.client.patch(
            f"/api/todos/{todo_id}",
            json={"scheduled_date": "2026-10-27", "planned_time": "09:15", "planned_end_time": "10:00"},
            headers=self.headers,
        )
        self.assertEqual(planned.status_code, 200)
        dashboard = self.client.get("/api/projects", headers=self.headers).get_json()
        todo = next(item for project in dashboard["projects"] for item in project["todos"] if item["id"] == todo_id)
        self.assertEqual(todo["scheduled_date"], "2026-10-27")
        self.assertEqual(todo["planned_time"], "09:15")

        cleared = self.client.patch(f"/api/todos/{todo_id}", json={"scheduled_date": ""}, headers=self.headers)
        self.assertEqual(cleared.status_code, 200)
        dashboard = self.client.get("/api/projects", headers=self.headers).get_json()
        todo = next(item for project in dashboard["projects"] for item in project["todos"] if item["id"] == todo_id)
        self.assertEqual(todo["scheduled_date"], "")
        self.assertEqual(todo["planned_time"], "")

    def test_notebook_can_be_created_from_mobile_api(self):
        response = self.client.post("/api/notebooks", json={"name": "Unterwegs", "color": "#314f3c"}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["notebook"]["name"], "Unterwegs")

    def test_note_subcategories_can_be_saved_filtered_and_searched(self):
        notebook = self.client.post(
            "/api/notebooks",
            json={"name": "Wiki IT", "color": "#314f3c"},
            headers=self.headers,
        ).get_json()["notebook"]
        created = self.client.post(
            "/api/note-pages",
            json={
                "notebook_id": notebook["id"],
                "title": "Word-Vorlagen schützen",
                "content": "Kapitelstruktur nicht verändern",
                "subcategory": "Copilot & Microsoft 365",
            },
            headers=self.headers,
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.get_json()["note"]["subcategory"], "Copilot & Microsoft 365")

        categories = self.client.get(
            f"/api/note-subcategories?notebook_id={notebook['id']}",
            headers=self.headers,
        )
        self.assertEqual(categories.status_code, 200)
        self.assertEqual(categories.get_json()["subcategories"], ["Copilot & Microsoft 365"])

        filtered = self.client.get(
            f"/api/note-pages?notebook_id={notebook['id']}&subcategory=Copilot+%26+Microsoft+365",
            headers=self.headers,
        ).get_json()["notes"]
        self.assertEqual([note["title"] for note in filtered], ["Word-Vorlagen schützen"])

        searched = self.client.get(
            f"/api/note-pages?notebook_id={notebook['id']}&q=Microsoft+365",
            headers=self.headers,
        ).get_json()["notes"]
        self.assertEqual([note["title"] for note in searched], ["Word-Vorlagen schützen"])

    def test_weather_endpoint_returns_server_weather(self):
        weather = {"place": "Berlin", "temp": 11, "desc": "bedeckt"}
        with patch.object(homara, "get_weather", return_value=weather):
            response = self.client.get("/api/weather", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), weather)

    def test_voice_endpoint_exposes_only_new_action_result(self):
        homara.set_last_voice_action_result({"ledger_id": 1, "status": "needs_confirmation"})

        def direct_reply(*_args, **_kwargs):
            homara.set_last_voice_action_result({"ledger_id": 2, "status": "applied", "message": "Gespeichert"})
            return {"reply": "Gespeichert", "mood": {}, "mood_changed": False}

        with (
            patch.object(homara, "load_voice_chat_history", return_value=[]),
            patch.object(homara, "derive_agata_mood", return_value={}),
            patch.object(homara, "resolve_direct_voice_chat_reply", side_effect=direct_reply),
            patch.object(homara, "persist_voice_turn"),
            patch.object(homara, "append_voice_debug"),
        ):
            response = self.client.post("/api/voice/chat", json={"text": "ja"}, headers=self.headers)

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["action_result"]["status"], "applied")


if __name__ == "__main__":
    unittest.main()
