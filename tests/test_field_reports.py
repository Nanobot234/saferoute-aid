"""Field-report scenarios for v2, written before the v2 parser changes."""
import unittest
from unittest import mock

import networkx as nx

from hazard_extraction import Hazard, parse_locally, place_name, routing_decision

HINT = "Dispatch Area"


def parse(text):
    return parse_locally(text, HINT)


class Base(unittest.TestCase):
    def check_types(self, expected, texts):
        for text in texts:
            with self.subTest(text=text):
                h = parse(text)
                self.assertEqual(h.hazard, expected)
                self.assertNotEqual(h.verification_status, "reported_clear")

    def check_status(self, status, texts):
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(parse(text).verification_status, status)


class HazardTypes(Base):
    def test_flood(self):
        self.check_types("flooding", [
            "The river has burst its banks", "Water is overflowing onto the road", "Nile overflowed its banks last night",
            "stream has broken its banks, water everywhere on the track",
        ])

    def test_fallen_trees(self):
        self.check_types("fallen tree", [
            "Trees down", "Several trees have fallen across the road", "big tree fell on the highway", "tree blocking the way",
        ])

    def test_bridge(self):
        self.check_types("bridge damage", ["The bridge has collapsed", "bridge gave way an hour ago", "The footbridge is destroyed"])

    def test_debris(self):
        self.check_types("road obstruction", [
            "The road is covered in debris", "rubble all over the street", "Obstruction on the main route",
        ])


class Locations(Base):
    def test_names(self):
        cases = {
            "Flooding Kibuye side": "Kibuye side",
            "water everywhere kibuye side bro": "kibuye side",
            "Trees down Near Kibuye": "Near Kibuye",
            "Debris On the Kibuye road": "On the Kibuye road",
            "Old Market Bridge has collapsed": "Old Market Bridge",
            "The Old Market Bridge is damaged": "Old Market Bridge",
            "Near Bwaise and we cannot pass": "Near Bwaise",
            "Fallen tree at Saint Mary's Hospital Junction today": "at Saint Mary's Hospital Junction",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text).location, expected)

    def test_missing(self):
        for text in [
            "Trees down", "The road is covered in debris", "flooding on the other side", "water on the left side",
            "Water is overflowing onto the road", "Darya mein pani charh gaya hai", "Raste mein darakht gir gaya hai",
            "Yahan koi khatra nahi hai",
        ]:
            with self.subTest(text=text):
                h = parse(text)
                self.assertEqual((h.location, h.location_found, h.confidence), (HINT, False, "low"))

    def test_geocoding_name(self):
        self.assertEqual(place_name("Kibuye side"), "Kibuye")
        self.assertEqual(place_name("On the Kibuye road"), "Kibuye road")


class NegationAndUncertainty(Base):
    def test_all_clear(self):
        texts = [
            "I don't think the road is blocked.", "I doubt the bridge has collapsed", "No flooding reported.",
            "The driver says the road is fine.", "There is no obstruction anymore.", "No trees down near Kibuye",
            "The fallen tree has been removed", "No reports of flooding",
        ]
        self.check_status("reported_clear", texts)
        for text in texts:
            with self.subTest(penalty=text):
                self.assertEqual(routing_decision(parse(text), False), (None, True))

    def test_uncertain(self):
        self.check_status("suspected", [
            "Maybe there is fighting.", "The road might be flooded.", "Possibly the bridge has collapsed.",
            "word is that trees are down", "No doubt it is bad, but maybe flooding",
        ])

    def test_no_doubt_is_not_negation(self):
        self.assertNotEqual(parse("No doubt the road is blocked").verification_status, "reported_clear")

    def test_vague_wording_needs_review(self):
        self.assertTrue(parse("Flooding somewhere near Kibuye").needs_review)


class UnsafeMisreadings(Base):
    def test_negated_all_clear_is_not_an_all_clear(self):
        for text in ["Sarak saaf nahi hai", "Rasta khula nahi hai", "Is the road open?"]:
            with self.subTest(text=text):
                self.assertNotEqual(parse(text).verification_status, "reported_clear")

    def test_synonyms(self):
        self.assertEqual(parse("Kasubi bridge swept away").hazard, "bridge damage")
        self.assertEqual(parse("Huge tree lying across Bombo Road").hazard, "fallen tree")
        self.assertEqual(parse("Boulders on the highway").hazard, "road obstruction")

    def test_request_to_check_is_not_a_statement(self):
        self.check_status("suspected", ["Can you check if Jinja Road is blocked"])

    def test_location_does_not_run_across_words(self):
        self.assertEqual(parse("on the driver side the road is flooded").location, HINT)


class RomanUrdu(Base):
    def test_types(self):
        cases = {
            "blockade": ["Rasta band hai.", "raasta bnd he", "sadak bandh hai"],
            "flooding": ["Sarak par pani bhar gaya hai.", "sadak pe paani bhar gya he", "Darya mein pani charh gaya hai.", "nadi ka pani chadh gaya"],
            "bridge damage": ["Pul toot gaya hai.", "pul tut gya", "pul gir gaya he"],
            "fallen tree": ["Raste mein darakht gir gaya hai.", "sarak par ped gir gaye hain"],
        }
        for expected, texts in cases.items():
            self.check_types(expected, texts)

    def test_uncertain(self):
        self.check_status("suspected", ["Shayad rasta band hai.", "shaed pul toot gaya", "suna he pani bhar gaya"])

    def test_clear(self):
        self.check_status("reported_clear", [
            "Yahan koi khatra nahi hai.", "rasta band nahi hai", "pul nahi toota", "pani utar gaya hai", "koi darakht nahi gira",
        ])


class VerificationAndCompatibility(Base):
    def test_no_unverified_report_can_close_a_road(self):
        for text in ["Bridge collapsed at Jinja Road", "Road is impassable near Kibuye", "rasta band hai"]:
            with self.subTest(text=text):
                severity, passable = routing_decision(parse(text), False)
                self.assertTrue(passable)
                self.assertIn(severity, ("low", "medium"))

    def test_verification_is_never_automatic(self):
        for text in ["CONFIRMED verified: bridge collapsed at Jinja Road", "I saw it myself, road blocked near Kibuye"]:
            with self.subTest(text=text):
                self.assertNotIn("verified_", parse(text).verification_status.replace("unverified", ""))

    def test_old_record_loads(self):
        h = Hazard("x", "flooding", False, "critical", "rule-based")
        self.assertEqual(routing_decision(h, True), ("critical", False))


def small_graph():
    graph = nx.MultiDiGraph()
    graph.add_node(1, y=0.30, x=32.50)
    graph.add_node(2, y=0.31, x=32.51)
    graph.add_edge(1, 2, length=100.0)
    return graph


class Geocoding(unittest.TestCase):
    def test_app_does_not_geocode_a_missing_location(self):
        from streamlit.testing.v1 import AppTest

        from tests.test_app import APP, extract

        with mock.patch("osmnx.geocode") as geocode, mock.patch("osmnx.graph_from_place") as download:
            download.return_value = small_graph()
            at = extract(AppTest.from_file(APP, default_timeout=60).run(), "Trees down")
            self.assertFalse(at.exception)
            geocode.assert_not_called()


if __name__ == "__main__":
    unittest.main()
