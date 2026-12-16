import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as homara


class HouseholdBookTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        temp_path = Path(self.temp_dir.name)
        self.db_patch = patch.object(homara, "DB_FILE", temp_path / "household.sqlite3")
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

    def request_headers(self, json_request=False):
        headers = dict(self.headers)
        if json_request:
            headers["Content-Type"] = "application/json"
        return headers

    def create_entry(self, entry_type, amount, booked_on, category, description):
        return self.client.post(
            "/api/household-entries",
            headers=self.request_headers(json_request=True),
            json={
                "type": entry_type,
                "amount": amount,
                "booked_on": booked_on,
                "category": category,
                "description": description,
            },
        )

    def test_month_summary_uses_exact_cents(self):
        income = self.create_entry("income", "2500,00", "2026-08-01", "salary", "Gehalt")
        expense = self.create_entry("expense", "12.34", "2026-08-02", "groceries", "Einkauf")
        other_month = self.create_entry("expense", "99.99", "2026-07-31", "other", "Juli")

        self.assertEqual(income.status_code, 201)
        self.assertEqual(expense.status_code, 201)
        self.assertEqual(other_month.status_code, 201)

        response = self.client.get(
            "/api/household-entries?month=2026-08",
            headers=self.headers,
        )
        data = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(data["entries"]), 2)
        self.assertEqual(data["summary"]["income_cents"], 250000)
        self.assertEqual(data["summary"]["expense_cents"], 1234)
        self.assertEqual(data["summary"]["balance_cents"], 248766)

    def test_entry_can_be_updated_and_deleted(self):
        created = self.create_entry("expense", "10.00", "2026-08-03", "leisure", "Kino")
        entry_id = created.get_json()["entry"]["id"]

        updated = self.client.patch(
            f"/api/household-entries/{entry_id}",
            headers=self.request_headers(json_request=True),
            json={"amount": "12.50", "description": "Kinoabend"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["entry"]["amount_cents"], 1250)
        self.assertEqual(updated.get_json()["entry"]["description"], "Kinoabend")

        deleted = self.client.delete(
            f"/api/household-entries/{entry_id}",
            headers=self.headers,
        )
        self.assertEqual(deleted.status_code, 200)

        month = self.client.get("/api/household-entries?month=2026-08", headers=self.headers)
        self.assertEqual(month.get_json()["entries"], [])

    def test_invalid_entries_are_rejected(self):
        invalid_amount = self.create_entry("expense", "0", "2026-08-03", "groceries", "Einkauf")
        invalid_date = self.create_entry("expense", "10", "2026-02-31", "groceries", "Einkauf")
        invalid_category = self.create_entry("expense", "10", "2026-08-03", "unknown", "Einkauf")

        self.assertEqual(invalid_amount.status_code, 400)
        self.assertEqual(invalid_date.status_code, 400)
        self.assertEqual(invalid_category.status_code, 400)

    def test_existing_style_entry_uses_default_account(self):
        created = self.create_entry("expense", "25.00", "2026-08-03", "groceries", "Einkauf")
        self.assertEqual(created.status_code, 201)
        entry = created.get_json()["entry"]
        self.assertGreater(entry["account_id"], 0)
        self.assertEqual(entry["account_name"], "Allgemein")

    def test_accounts_have_balances_and_filter_month(self):
        account_response = self.client.post(
            "/api/household-accounts",
            headers=self.request_headers(json_request=True),
            json={"name": "Bargeld", "type": "cash", "opening_balance": "100,00"},
        )
        self.assertEqual(account_response.status_code, 201)
        account = account_response.get_json()["account"]

        expense = self.client.post(
            "/api/household-entries",
            headers=self.request_headers(json_request=True),
            json={
                "type": "expense",
                "amount": "12.50",
                "booked_on": "2026-08-04",
                "category": "leisure",
                "description": "Kino",
                "account_id": account["id"],
            },
        )
        self.assertEqual(expense.status_code, 201)

        filtered = self.client.get(
            f"/api/household-entries?month=2026-08&account_id={account['id']}",
            headers=self.headers,
        ).get_json()
        self.assertEqual(len(filtered["entries"]), 1)
        self.assertEqual(filtered["entries"][0]["account_name"], "Bargeld")
        self.assertEqual(filtered["summary"]["expense_cents"], 1250)

        accounts = self.client.get("/api/household-accounts", headers=self.headers).get_json()["accounts"]
        cash = next(item for item in accounts if item["id"] == account["id"])
        self.assertEqual(cash["balance_cents"], 8750)

    def test_account_can_be_renamed(self):
        account = self.client.post(
            "/api/household-accounts",
            headers=self.request_headers(json_request=True),
            json={"name": "Bank", "type": "checking", "opening_balance": "0"},
        ).get_json()["account"]
        updated = self.client.patch(
            f"/api/household-accounts/{account['id']}",
            headers=self.request_headers(json_request=True),
            json={"name": "Girokonto", "opening_balance": "250"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["account"]["name"], "Girokonto")
        self.assertEqual(updated.get_json()["account"]["balance_cents"], 25000)

    def test_monthly_recurring_entry_starts_in_selected_month_without_duplicates(self):
        account = self.client.post(
            "/api/household-accounts",
            headers=self.request_headers(json_request=True),
            json={"name": "Girokonto", "type": "checking", "opening_balance": "0"},
        ).get_json()["account"]
        homara.create_household_recurring_entry({
            "type": "expense",
            "amount": "135.00",
            "booked_on": "2026-10-01",
            "category": "contracts",
            "description": "Energiekosten Stadtwerke",
            "account_id": account["id"],
            "day_of_month": 1,
            "starts_on": "2026-10-01",
        })

        september = self.client.get("/api/household-entries?month=2026-09", headers=self.headers).get_json()
        october = self.client.get("/api/household-entries?month=2026-10", headers=self.headers).get_json()
        november = self.client.get("/api/household-entries?month=2026-11", headers=self.headers).get_json()
        november_again = self.client.get("/api/household-entries?month=2026-11", headers=self.headers).get_json()

        self.assertEqual(september["entries"], [])
        self.assertEqual(len(october["entries"]), 1)
        self.assertEqual(october["entries"][0]["amount_cents"], 13500)
        self.assertEqual(october["entries"][0]["account_name"], "Girokonto")
        self.assertEqual(len(november["entries"]), 1)
        self.assertEqual(len(november_again["entries"]), 1)
        recurring = self.client.get("/api/household-recurring-entries", headers=self.headers).get_json()["entries"]
        self.assertEqual(len(recurring), 1)
        self.assertEqual(recurring[0]["description"], "Energiekosten Stadtwerke")
        self.assertEqual(recurring[0]["account_name"], "Girokonto")

    def test_every_two_days_recurring_entry_keeps_its_start_date_rhythm(self):
        account = self.client.post(
            "/api/household-accounts",
            headers=self.request_headers(json_request=True),
            json={"name": "Girokonto", "type": "checking", "opening_balance": "0"},
        ).get_json()["account"]
        homara.create_household_recurring_entry({
            "type": "expense",
            "amount": "20.00",
            "booked_on": "2026-10-01",
            "category": "other",
            "description": "2 Schachteln Lucky Strike",
            "account_id": account["id"],
            "frequency": "every_n_days",
            "interval_days": 2,
            "starts_on": "2026-10-01",
        })

        october = self.client.get("/api/household-entries?month=2026-10", headers=self.headers).get_json()
        november = self.client.get("/api/household-entries?month=2026-11", headers=self.headers).get_json()

        self.assertEqual(
            [entry["booked_on"] for entry in reversed(october["entries"])],
            [f"2026-10-{day:02d}" for day in range(1, 32, 2)],
        )
        self.assertEqual(
            [entry["booked_on"] for entry in reversed(november["entries"])],
            [f"2026-11-{day:02d}" for day in range(2, 31, 2)],
        )


if __name__ == "__main__":
    unittest.main()
