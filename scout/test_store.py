import os
import tempfile
import unittest
from unittest.mock import patch

import store


class ScoutStoreTest(unittest.TestCase):
    def test_recurring_outings_and_shared_sources(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SCOUT_DATA=tmp):
            self.assertIsNone(store.location())
            store.set_location("San Diego")
            store.interest("guided bird walks", True)
            with store.db() as con:
                for day, title, source in [
                    ("2099-03-01", "Wander the Wetlands - Birding", "venue"),
                    ("2099-03-01", "Wander the Wetlands - Special edition", "calendar"),
                    ("2099-03-08", "Wander the Wetlands - Birding", "calendar"),
                ]:
                    row = store.outing("San Diego", store.calendars()["San Diego"], source, "https://example.org/event", day+"T09:00:00-08:00",
                                       "Marsh", title, "Guided bird walk.")
                    con.execute("INSERT INTO listings VALUES(?,?,?,?,?,?,?,?)", row)
            first, second = store.events()
            self.assertEqual(set(first["links"]), {"venue","calendar"})
            self.assertNotEqual(first["id"], second["id"])
            store.set_location("Austin")
            self.assertEqual(store.events(), [])
            store.set_location("San Diego")
            store.mark(first["id"], "saved")
            store.interest("guided bird walks", False)
            store.interest("bird counts", True)
            self.assertEqual([r["state"] for r in store.events()], ["saved"])
