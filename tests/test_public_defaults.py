import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as homara


class PublicDefaultsTests(unittest.TestCase):
    def test_new_installation_has_no_seeded_user_biography(self):
        with homara.get_db_conn() as conn:
            before = conn.execute('SELECT count(*) FROM agata_memory').fetchone()[0]
            homara.seed_agata_memory(conn)
            after = conn.execute('SELECT count(*) FROM agata_memory').fetchone()[0]
        self.assertEqual(after, before)
        self.assertNotIn('Nutzer arbeitet', homara.DEFAULT_AGATA_CHARACTER)

    def test_demo_access_is_explicit_and_loopback_only(self):
        client = homara.app.test_client()
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(homara, 'TAILSCALE_AUTH_FILE', Path(temp) / 'missing.json'):
                with patch.dict(os.environ, {'HOMARA_TAILSCALE_USERS': '', 'HOMARA_LOCAL_DEMO': '1'}):
                    self.assertEqual(client.get('/api/notebooks', environ_overrides={'REMOTE_ADDR': '127.0.0.1'}).status_code, 200)
                    self.assertEqual(client.get('/api/notebooks', environ_overrides={'REMOTE_ADDR': '203.0.113.10'}).status_code, 503)
                with patch.dict(os.environ, {'HOMARA_TAILSCALE_USERS': '', 'HOMARA_LOCAL_DEMO': '0'}):
                    self.assertEqual(client.get('/api/notebooks', environ_overrides={'REMOTE_ADDR': '127.0.0.1'}).status_code, 503)

    def test_recipe_examples_preserve_existing_user_edits(self):
        with homara.get_db_conn() as conn:
            now = '2026-01-01T12:00:00'
            recipe_id = conn.execute('INSERT INTO recipes(title, notes, created_at, updated_at) VALUES(?, ?, ?, ?)', ('Einfacher Avocado Salat', 'Synthetic edit that must survive startup', now, now)).lastrowid
            homara.seed_starter_recipes(conn)
            saved = conn.execute('SELECT id, notes FROM recipes WHERE id = ?', (recipe_id,)).fetchone()
            self.assertIsNotNone(saved)
            self.assertEqual(saved['id'], recipe_id)
            self.assertEqual(saved['notes'], 'Synthetic edit that must survive startup')


if __name__ == '__main__':
    unittest.main()
