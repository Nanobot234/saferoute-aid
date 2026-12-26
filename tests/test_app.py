"""End-to-end checks of the Streamlit workflow using the offline demo graph."""
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def start():
    at = AppTest.from_file(APP, default_timeout=60).run()
    return at.sidebar.radio[0].set_value("Offline demo").run()


def extract(at, text=None):
    if text is not None:
        at.text_area[0].set_value(text)
    return next(b for b in at.button if b.label.startswith("1.")).click().run()


def route(at):
    return next(b for b in at.button if b.label.startswith("3.")).click().run()


class Workflow(unittest.TestCase):
    def test_extraction_alone_never_routes(self):
        at = extract(start())
        self.assertFalse(at.exception)
        self.assertEqual(len(at.code), 0)

    def test_demo_reroutes_only_after_verification(self):
        at = route(extract(start()))
        self.assertFalse(at.exception)
        self.assertEqual(at.metric[0].value, "7.6 km")
        self.assertIn("UNVERIFIED flooding report", at.code[0].value)
        at.checkbox[0].check().run()
        route(at)
        self.assertEqual(at.metric[0].value, "11.5 km")

    def test_new_report_clears_old_route_and_verification(self):
        at = extract(start())
        at.checkbox[0].check().run()
        route(at)
        self.assertIn("confirmed flooding", at.code[0].value)
        extract(at, "Maybe fighting, not sure")
        self.assertEqual(len(at.code), 0)
        self.assertFalse(at.checkbox[0].value)

    def test_suspected_report_does_not_reroute_until_verified(self):
        at = route(extract(start(), "Possibly the bridge collapsed"))
        self.assertEqual(at.metric[0].value, "7.6 km")
        self.assertIn("STILL PASSES", at.code[0].value)
        at.checkbox[0].check().run()
        self.assertEqual(len(at.code), 0)  # changing verification discards the old route
        route(at)
        self.assertEqual(at.metric[0].value, "11.5 km")

    def test_all_clear_applies_no_penalty(self):
        at = route(extract(start(), "No flooding, road is open"))
        self.assertIn("Applied risk penalty to 0", " ".join(c.value for c in at.caption))


if __name__ == "__main__":
    unittest.main()
