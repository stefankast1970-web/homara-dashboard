import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import app as homara


class NoteTrashTests(unittest.TestCase):
    def setUp(self):
        test_root = Path(__file__).resolve().parents[1] / ".test-tmp"
        test_root.mkdir(exist_ok=True)
        self.temp_dir = tempfile.TemporaryDirectory(dir=test_root)
        root = Path(self.temp_dir.name)
        self.db_patch = patch.object(homara, "DB_FILE", root / "homara.sqlite3")
        self.attachments_patch = patch.object(homara, "NOTE_ATTACHMENTS_DIR", root / "attachments")
        self.auth_file = root / "tailscale_auth.json"
        self.auth_file.write_text(json.dumps({"allowed_users": ["owner@example.com"]}), encoding="utf-8")
        self.auth_patch = patch.object(homara, "TAILSCALE_AUTH_FILE", self.auth_file)
        self.db_patch.start()
        self.attachments_patch.start()
        self.auth_patch.start()
        homara.NOTE_ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
        homara.init_db()
        self.client = homara.app.test_client()
        self.headers = {"Tailscale-User-Login": "owner@example.com"}
        self.notebook_id = homara.load_notebooks()[0]["id"]

    def tearDown(self):
        self.auth_patch.stop()
        self.attachments_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def create_note(self, title="Testnotiz"):
        return homara.create_note_page({
            "notebook_id": self.notebook_id,
            "title": title,
            "content": "Bleibt sieben Tage erhalten.",
        })

    def test_note_moves_to_trash_and_can_be_restored(self):
        note = self.create_note()
        deleted = self.client.delete(f"/api/note-pages/{note['id']}", headers=self.headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.get_json()["retention_days"], 7)

        active = self.client.get("/api/note-pages", headers=self.headers).get_json()["notes"]
        self.assertNotIn(note["id"], [item["id"] for item in active])
        trash = self.client.get("/api/note-pages?trash=1", headers=self.headers).get_json()["notes"]
        self.assertEqual([item["id"] for item in trash], [note["id"]])
        self.assertEqual(trash[0]["delete_days_left"], 7)

        restored = self.client.post(f"/api/note-pages/{note['id']}/restore", headers=self.headers)
        self.assertEqual(restored.status_code, 200)
        self.assertFalse(restored.get_json()["note"]["deleted"])
        active = self.client.get("/api/note-pages", headers=self.headers).get_json()["notes"]
        self.assertIn(note["id"], [item["id"] for item in active])

    def test_expired_note_and_attachment_are_permanently_removed(self):
        note = self.create_note("Mit Anhang")
        stored_name = "test-anlage.txt"
        stored_path = homara.NOTE_ATTACHMENTS_DIR / stored_name
        stored_path.write_text("Anhang", encoding="utf-8")
        now = datetime.now(timezone.utc).isoformat()
        with homara.get_db_conn() as conn:
            conn.execute(
                """
                INSERT INTO note_attachments(note_id, original_name, stored_name, mime_type, size_bytes, created_at)
                VALUES(?, 'Anlage.txt', ?, 'text/plain', 6, ?)
                """,
                (note["id"], stored_name, now),
            )

        self.client.delete(f"/api/note-pages/{note['id']}", headers=self.headers)
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        with homara.get_db_conn() as conn:
            conn.execute("UPDATE note_pages SET delete_expires_at = ? WHERE id = ?", (expired, note["id"]))

        trash = self.client.get("/api/note-pages?trash=1", headers=self.headers)
        self.assertEqual(trash.status_code, 200)
        self.assertEqual(trash.get_json()["notes"], [])
        self.assertIsNone(homara.load_note_page(note["id"]))
        self.assertFalse(stored_path.exists())


if __name__ == "__main__":
    unittest.main()
