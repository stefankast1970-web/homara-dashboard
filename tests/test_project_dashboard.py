import unittest
from datetime import date

import app as homara


class ProjectDashboardTests(unittest.TestCase):
    def test_builds_status_next_step_and_widget(self):
        projects = [
            {"id": 1, "name": "Alpha", "status": "active", "priority": 5, "summary": "Fast fertig"},
            {"id": 2, "name": "Beta", "status": "active", "priority": 3, "summary": ""},
        ]
        todos = [
            {"id": 10, "project": "Alpha", "text": "Release prüfen", "status": "in_progress", "done": False,
             "week_start": "2026-10-12", "day": 5, "planned_time": "09:00", "blocked_by_todo_id": None, "focus_minutes": 30},
            {"id": 11, "project": "Beta", "text": "Auf Rückmeldung warten", "status": "blocked", "done": False,
             "week_start": "2026-10-12", "day": 4, "planned_time": "", "blocked_by_todo_id": 99, "focus_minutes": 0},
        ]
        result = homara.build_project_dashboard(projects, todos, date(2026, 10, 17))
        self.assertEqual(result["summary"]["project_count"], 2)
        self.assertEqual(result["summary"]["open_tasks"], 2)
        by_name = {project["name"]: project for project in result["projects"]}
        self.assertEqual(by_name["Alpha"]["next_task"]["text"], "Release prüfen")
        self.assertEqual(by_name["Beta"]["status"], "blocked")
        # The compact widget uses the label for priority and carries status separately.
        self.assertTrue(any(item["status"] == "blocked" and item["text"].startswith("Blockiert:") for item in result["widget"]))

    def test_keeps_empty_registered_project_visible(self):
        result = homara.build_project_dashboard(
            [{"id": 1, "name": "Neues Projekt", "status": "active", "priority": 3, "summary": "Idee"}], [], date(2026, 10, 17)
        )
        self.assertEqual(result["projects"][0]["open_tasks"], 0)
        self.assertIsNone(result["projects"][0]["next_task"])


if __name__ == "__main__":
    unittest.main()
