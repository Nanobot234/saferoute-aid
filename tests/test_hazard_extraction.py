import json
import sys
import types
import unittest
from datetime import UTC, datetime
from unittest import mock

from hazard_extraction import (
    Hazard,
    dispatch_sms,
    parse_locally,
    parse_with_llm,
    place_name,
    routing_decision,
)

HINT = "Dispatch Area"
EXAMPLE = "Avoid the main dirt path south of Village X. Heavy flooding turned it into a river; big trucks will get stuck."


def parse(text):
    return parse_locally(text, HINT)


class Formats(unittest.TestCase):
    def test_original_example_keeps_its_result(self):
        h = parse(EXAMPLE)
        self.assertEqual((h.hazard, h.severity, h.passable_by_truck, h.location), ("flooding", "critical", False, "south of Village X"))

    def test_hazard_categories(self):
        cases = {
            "Bridge collapsed at Jinja Road": "bridge damage",
            "The bridge has been washed away": "bridge damage",
            "Flash floods near Kibuye": "flooding",
            "Mudslide on the hill": "landslide",
            "Shots fired near the Market": "fighting",
            "Culvert washed out": "washout",
            "Huge potholes and deep mud": "road damage",
            "Fallen tree, road closed": "fallen tree",
            "Police checkpoint on A1": "checkpoint",
            "Something odd happening": "unknown",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text).hazard, expected)

    def test_multiple_hazards_keep_all(self):
        h = parse("Road blocked by landslide")
        self.assertEqual((h.hazard, h.other_hazards), ("landslide", ["blockade"]))

    def test_short_and_empty_reports(self):
        for text in ["flood", "help", "", "???"]:
            with self.subTest(text=text):
                h = parse(text)
                self.assertEqual(h.location, HINT)
                self.assertTrue(h.needs_review)

    def test_long_informal_report(self):
        h = parse("hi team, pls note.. water over the road   near the old market bridge, we cant get through!!")
        self.assertEqual((h.hazard, h.severity, h.location), ("flooding", "critical", "near the old market bridge"))

    def test_words_inside_other_words_do_not_match(self):
        h = parse("The driver arrived")
        self.assertEqual((h.hazard, h.severity), ("unknown", "medium"))


class Locations(unittest.TestCase):
    def test_references(self):
        cases = {
            "Flooded road near Bwaise and we cannot pass": "near Bwaise",
            "Jinja Road is flooded": "Jinja Road",
            "JINJA ROAD FLOODED": "JINJA ROAD",
            "Gunfire 3 km north of Gulu town": "3 km north of Gulu town",
            "Landslide between Village A and Village B": "between Village A and Village B",
            "checkpoint on A1": "on A1",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text).location, expected)

    def test_ordinary_words_are_not_locations(self):
        for text in ["blocked at 5 in the morning on Monday", "there is flooding on the road", "stuck in heavy water", "one of The trucks is stuck"]:
            with self.subTest(text=text):
                h = parse(text)
                self.assertEqual((h.location, h.location_found), (HINT, False))

    def test_alternative_locations_need_review(self):
        h = parse("Flooding near Kibuye or Bwaise")
        self.assertIn("location is ambiguous", h.review_reasons)

    def test_place_name_for_geocoding(self):
        self.assertEqual(place_name("south of Village X"), "Village X")
        self.assertEqual(place_name("3 km north of Gulu town"), "Gulu town")
        self.assertEqual(place_name("Korangi ke paas"), "Korangi")


class Uncertainty(unittest.TestCase):
    def test_hedged_reports_are_suspected(self):
        for phrase in ["Possibly", "Maybe", "Reported", "I heard there is", "Unconfirmed:", "There might be"]:
            with self.subTest(phrase=phrase):
                h = parse(f"{phrase} flooding near Kibuye")
                self.assertEqual((h.verification_status, h.confidence, h.needs_review), ("suspected", "low", True))

    def test_doubt_is_not_a_firm_report(self):
        h = parse("I don't think the road is blocked near Kibuye")
        self.assertEqual(h.verification_status, "reported_clear")
        self.assertEqual(routing_decision(h, False), (None, True))

    def test_month_of_may_is_not_hedging(self):
        self.assertEqual(parse("May 3: landslide near Mbale").verification_status, "unverified")

    def test_firm_report_is_still_unverified(self):
        for text in [EXAMPLE, "CONFIRMED: flooding near Kibuye, I saw it"]:
            h = parse(text)
            self.assertEqual(h.verification_status, "unverified")
            self.assertNotEqual(h.confidence, "high")

    def test_all_clear(self):
        for text in ["No flooding at Kibuye", "Road is not blocked anymore", "Driver says road is fine", "Flooding has receded near Kibuye"]:
            with self.subTest(text=text):
                self.assertEqual(parse(text).verification_status, "reported_clear")

    def test_not_cleared_is_not_all_clear(self):
        for text in ["Flooding has not cleared near Kibuye", "The road is not open, flooding", "Never seen flooding like this"]:
            with self.subTest(text=text):
                self.assertNotEqual(parse(text).verification_status, "reported_clear")

    def test_mixed_messages_are_suspected(self):
        self.assertEqual(parse("Road was flooded near Ntinda but now open").verification_status, "suspected")


class Languages(unittest.TestCase):
    def test_roman_urdu(self):
        cases = {
            "Korangi mein sailab hai": ("flooding", "Korangi mein"),
            "Pul toot gaya hai Korangi ke paas": ("bridge damage", "Korangi ke paas"),
            "Malir ke qareeb rasta band hai": ("blockade", "Malir ke qareeb"),
            "Saddar mein golian chal rahi hain": ("fighting", "Saddar mein"),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                h = parse(text)
                self.assertEqual((h.hazard, h.location, h.language), (*expected, "roman-urdu"))

    def test_roman_urdu_uncertainty_and_negation(self):
        self.assertEqual(parse("Shayad Korangi mein sailab hai").verification_status, "suspected")
        self.assertEqual(parse("Suna hai rasta band hai").verification_status, "suspected")
        self.assertEqual(parse("sailab nahi hai, rasta khula hai").verification_status, "reported_clear")
        self.assertEqual(parse("sailab nahi ruk raha").verification_status, "unverified")

    def test_urdu_script_is_flagged_not_claimed(self):
        h = parse("سڑک بند ہے")
        self.assertEqual((h.language, h.hazard, h.needs_review), ("unsupported-script", "unknown", True))


class Record(unittest.TestCase):
    def test_original_text_and_timestamp(self):
        text = "  Flooding   near Kibuye \n"
        h = parse_locally(text, HINT, now=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))
        self.assertEqual((h.original_text, h.description, h.report_timestamp), (text, "Flooding near Kibuye", "2026-01-02T03:04:05+00:00"))

    def test_old_record_layout_still_loads(self):
        h = Hazard(location="x", hazard="flooding", passable_by_truck=False, severity="critical", confidence="rule-based")
        self.assertEqual((h.verification_status, h.needs_review), ("unverified", True))


class RoutingPolicy(unittest.TestCase):
    def test_flagged_report_cannot_close_a_road_without_verification(self):
        h = parse("Maybe the bridge collapsed at Jinja Road")
        self.assertEqual(routing_decision(h, False), ("medium", True))
        self.assertEqual(routing_decision(h, True), ("critical", False))

    def test_unflagged_report_also_needs_verification_to_close_a_road(self):
        self.assertEqual(routing_decision(parse(EXAMPLE), False), ("medium", True))
        self.assertEqual(routing_decision(parse(EXAMPLE), True), ("critical", False))

    def test_all_clear_applies_nothing_unless_verified(self):
        h = parse("No flooding at Kibuye")
        self.assertEqual(routing_decision(h, False), (None, True))
        self.assertEqual(routing_decision(h, True), ("high", False))

    def test_sms_says_confirmed_only_when_verified(self):
        h = parse(EXAMPLE)
        self.assertNotIn("confirmed", dispatch_sms(h, False, 1.0, False))
        self.assertIn("Avoid confirmed flooding point", dispatch_sms(h, True, 1.0, False))


class ModelExtraction(unittest.TestCase):
    def run_llm(self, text, reply):
        response = types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=json.dumps(reply)))])
        client = mock.MagicMock()
        client.chat.completions.create.return_value = response
        with mock.patch.dict(sys.modules, {"openai": types.SimpleNamespace(OpenAI=lambda: client)}):
            return parse_with_llm(text, HINT)

    def test_string_false_and_invented_values_are_rejected(self):
        h = self.run_llm("Flooding near Kibuye", {"location": "Entebbe", "hazard": "meteor", "passable_by_truck": "false", "severity": "extreme"})
        self.assertEqual((h.location, h.hazard, h.passable_by_truck, h.severity), ("near Kibuye", "flooding", False, "medium"))

    def test_model_cannot_remove_uncertainty(self):
        h = self.run_llm("Possibly flooding at Kibuye", {"location": "Kibuye", "hazard": "flooding", "passable_by_truck": False, "severity": "critical"})
        self.assertEqual((h.verification_status, h.confidence), ("suspected", "low"))
        self.assertEqual(routing_decision(h, False), ("medium", True))

    def test_non_object_reply_raises_so_app_can_fall_back(self):
        with self.assertRaises(TypeError):
            self.run_llm("flood", [1])


if __name__ == "__main__":
    unittest.main()
