"""Scoring rules."""
import unittest

from myfinsql import score


def item(t, gold, tol=None, gran=None):
    return {"answer_type": t, "gold_answer": gold, "tolerance": tol or {"abs": 0.0, "rel": 1e-6},
            "granularity": gran}


class ScoreTest(unittest.TestCase):
    def test_number_tolerance(self):
        it = item("number", 4.2345, {"abs": 0.0, "rel": 1e-4})
        self.assertTrue(score.score(it, ["x"], [[4.2346]])[0])
        self.assertFalse(score.score(it, ["x"], [[4.24]])[0])
        self.assertTrue(score.score(it, ["d", "x"], [["2024-01-01", 4.2345]])[0])
        self.assertFalse(score.score(it, ["x"], [[4.2345], [4.2345]])[0])
        self.assertFalse(score.score(it, ["x"], [[None]])[0])
        self.assertTrue(score.score(it, ["x"], [["4.2345"]])[0])

    def test_number_absolute_for_zero(self):
        it = item("number", 0.0, {"abs": 0.01, "rel": 1e-4})
        self.assertTrue(score.score(it, ["x"], [[0.005]])[0])
        self.assertFalse(score.score(it, ["x"], [[0.02]])[0])

    def test_units_are_not_forgiven(self):
        it = item("number", 2.5, {"abs": 0.0, "rel": 1e-4})
        self.assertFalse(score.score(it, ["x"], [[2.5e9]])[0])
        self.assertFalse(score.score(it, ["x"], [[0.025]])[0])

    def test_dates(self):
        it = item("date", "2023-05-03", gran="day")
        self.assertTrue(score.score(it, ["d"], [["2023-05-03"]])[0])
        self.assertTrue(score.score(it, ["d"], [["2023-05-03T00:00:00"]])[0])
        self.assertFalse(score.score(it, ["d"], [["2023-05-04"]])[0])
        m = item("date", "2014-12-01", gran="month")
        for ok in ("2014-12-01", "2014-12-31", "2014-12", 12, "December", "dec"):
            self.assertTrue(score.score(m, ["d"], [[ok]])[0], ok)
        self.assertFalse(score.score(m, ["d"], [["2014-11-30"]])[0])

    def test_text(self):
        it = item("text", "note_rm100")
        self.assertTrue(score.score(it, ["c"], [["NOTE_RM100 "]])[0])
        self.assertFalse(score.score(it, ["c"], [["note_rm50"]])[0])

    def test_list_is_a_multiset(self):
        it = item("list", ["2022-05-11", "2022-07-06"])
        self.assertTrue(score.score(it, ["d"], [["2022-07-06"], ["2022-05-11"]])[0])
        self.assertTrue(score.score(it, ["x", "d"], [[1, "2022-07-06"], [2, "2022-05-11"]])[0])
        self.assertFalse(score.score(it, ["d"], [["2022-07-06"]])[0])

    def test_table_column_mapping(self):
        gold = {"columns": ["tenure", "value"], "rows": [["1y", 3.1], ["5y", 3.6]]}
        it = item("table", gold, {"abs": 0.0, "rel": 1e-6})
        self.assertTrue(score.score(it, ["value", "tenure"], [[3.6, "5y"], [3.1, "1y"]])[0])
        self.assertFalse(score.score(it, ["value", "tenure"], [[3.1, "5y"], [3.6, "1y"]])[0])
        self.assertFalse(score.score(it, ["tenure"], [["1y"], ["5y"]])[0])


if __name__ == "__main__":
    unittest.main()
