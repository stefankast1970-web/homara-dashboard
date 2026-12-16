import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as homara


class ShoppingPlanningTests(unittest.TestCase):
    def setUp(self):
        test_root = Path(__file__).resolve().parents[1] / ".test-tmp"
        test_root.mkdir(exist_ok=True)
        self.temp_dir = tempfile.TemporaryDirectory(dir=test_root)
        temp_path = Path(self.temp_dir.name)
        self.db_patch = patch.object(homara, "DB_FILE", temp_path / "shopping.sqlite3")
        self.auth_patch = patch.object(homara, "TAILSCALE_AUTH_FILE", temp_path / "tailscale_auth.json")
        self.db_patch.start()
        self.auth_patch.start()
        homara.TAILSCALE_AUTH_FILE.write_text(
            json.dumps({"allowed_users": ["owner@example.com"]}),
            encoding="utf-8",
        )
        homara.init_db()
        self.client = homara.app.test_client()
        self.headers = {"Tailscale-User-Login": "owner@example.com"}

    def tearDown(self):
        self.auth_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_item_stores_rubric_shop_and_planned_cost(self):
        created = self.client.post(
            "/api/shopping-items",
            json={"text": "Acrylfarben", "rubric": "hobby", "store": "Idee", "planned_cost": "24,90"},
            headers=self.headers,
        )
        self.assertEqual(created.status_code, 200)
        item_id = created.get_json()["id"]

        item = next(item for item in self.client.get("/api/shopping-items", headers=self.headers).get_json()["items"] if item["id"] == item_id)
        self.assertEqual(item["rubric"], "hobby")
        self.assertEqual(item["store"], "Idee")
        self.assertEqual(item["planned_cost_cents"], 2490)

        updated = self.client.patch(
            f"/api/shopping-items/{item_id}",
            json={"rubric": "technik", "store": "MediaMarkt", "planned_cost": "19.99"},
            headers=self.headers,
        )
        self.assertEqual(updated.status_code, 200)
        item = next(item for item in self.client.get("/api/shopping-items", headers=self.headers).get_json()["items"] if item["id"] == item_id)
        self.assertEqual((item["rubric"], item["store"], item["planned_cost_cents"]), ("technik", "MediaMarkt", 1999))

    def test_food_is_inferred_as_lebensmittel(self):
        created = self.client.post(
            "/api/shopping-items",
            json={"text": "Tomaten"},
            headers=self.headers,
        )
        item_id = created.get_json()["id"]
        item = next(item for item in self.client.get("/api/shopping-items", headers=self.headers).get_json()["items"] if item["id"] == item_id)
        self.assertEqual(item["category"], "frisch")
        self.assertEqual(item["rubric"], "lebensmittel")

    def test_negative_planned_cost_is_rejected(self):
        response = self.client.post(
            "/api/shopping-items",
            json={"text": "Jacke", "rubric": "kleidung", "planned_cost": "-1"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 400)

    def test_web_and_mobile_pages_contain_planning_fields(self):
        web = self.client.get("/shopping", headers=self.headers).get_data(as_text=True)
        mobile = self.client.get("/mobile", headers=self.headers).get_data(as_text=True)
        self.assertIn('id="shoppingRubric"', web)
        self.assertIn('id="shoppingStore"', web)
        self.assertIn('id="shoppingCost"', web)
        self.assertIn('id="shoppingStoreFilter"', web)
        self.assertIn('id="shoppingAddRubric"', mobile)
        self.assertIn('id="shoppingAddStore"', mobile)
        self.assertIn('id="shoppingAddCost"', mobile)
        self.assertIn('id="mobileShoppingStoreFilter"', mobile)


if __name__ == "__main__":
    unittest.main()
