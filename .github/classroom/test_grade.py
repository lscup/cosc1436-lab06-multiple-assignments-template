"""Regression checks. Run python3 -m unittest discover -s .github/classroom."""

from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
import json
import unittest
from unittest.mock import patch

import grade


class GradeTest(unittest.TestCase):
    def setUp(self):
        self.tests = json.loads(grade.CASES.read_text(encoding="utf-8"))["tests"]
        self.basic = self.tests[1]["output"]

    def test_expected_results_follow_the_assignment(self):
        inputs = [(t["input"], grade.summary(t["output"])) for t in self.tests[1:]]
        inputs.extend((data, (Decimal(points), Decimal(total), Decimal(pct), letter))
                      for data, points, total, pct, letter in grade.BOUNDARIES.values())
        for data, result in inputs:
            with self.subTest(data=data):
                total, a, b, c, d, *scores = map(Decimal, data.split())
                stop = next((i for i, score in enumerate(scores) if score < 0), len(scores))
                self.assertLess(stop, len(scores), "Missing negative stop value")
                points = sum(scores[:stop])
                letter = "ABCDF"[sum(points < cutoff for cutoff in (a, b, c, d))]
                self.assertEqual(result, (points, total, 100 * points / total, letter))
        self.assertEqual(sum(t["points"] for t in self.tests), 100)

    def test_truncated_final_total_fails(self):
        group = "passing"
        _, points, total, percent, letter = grade.BOUNDARIES[group]
        truncated = int(Decimal(points))
        self.assertNotEqual(truncated, Decimal(points))
        result = (f"Final Results\nTotal Points Earned: {truncated}\n"
                  f"Total Points Possible: {total}\nTotal Percentage: {percent}%\n"
                  f"Final Letter Grade: {letter}\n")
        primary = next(t["output"] for t in self.tests if t["run"].endswith(" " + group))
        with patch.object(grade, "run_program", side_effect=[primary, result]):
            with self.assertRaisesRegex(ValueError, "Boundary check .*Total Points Earned"):
                grade.grade(group)

    def test_continuing_after_first_negative_fails_each_group(self):
        for test in self.tests[1:]:
            group = test["run"].split()[-1]
            data, _, total, percent, letter = grade.BOUNDARIES[group]
            scores = list(map(Decimal, data.split()[5:]))
            # Simulate ignoring negatives and accumulating through EOF.
            wrong = sum(score for score in scores if score >= 0)
            result = (f"Final Results\nTotal Points Earned: {wrong}\n"
                      f"Total Points Possible: {total}\nTotal Percentage: {percent}%\n"
                      f"Final Letter Grade: {letter}\n")
            with self.subTest(group=group), patch.object(
                grade, "run_program", side_effect=[test["output"], result]
            ):
                with self.assertRaisesRegex(ValueError, "Boundary check .*Total Points Earned"):
                    grade.grade(group)

    def test_canonical_output_only_after_both_checks(self):
        for t in self.tests[1:]:
            group = t["run"].split()[-1]
            data, earned, possible, percent, letter = grade.BOUNDARIES[group]
            other = (f"Final Results\nTotal Points Earned: {earned}\n"
                     f"Total Points Possible: {possible}\nTotal Percentage: {percent}%\n"
                     f"Final Letter Grade: {letter}\n")
            output = StringIO()
            with patch.object(grade, "run_program", side_effect=[t["output"], other]) as run:
                with redirect_stdout(output):
                    grade.grade(group)
                self.assertEqual([c.args[0].split() for c in run.call_args_list],
                                 [t["input"].split(), data.split()])
            self.assertEqual(output.getvalue(), t["output"])

    def test_prompt_and_equivalent_decimal_format(self):
        actual = ("Enter points: \n\n" + self.basic.replace("353", "353.00")
                  .replace("35.3%", "35.30 %")).replace("\n", "\r\n")
        self.assertEqual(grade.summary(actual), grade.summary(self.basic))

    def test_only_percent_allows_float_noise(self):
        edge = self.tests[3]["output"]
        for percent in ("120.000008", "119.999992"):
            with patch.object(grade, "run_program", return_value=edge.replace("120%", percent + "%")):
                grade.check("", grade.summary(edge))
        for bad in (edge.replace("120%", "120.001%"), edge.replace("1200", "1200.000001")):
            with patch.object(grade, "run_program", return_value=bad):
                with self.assertRaises(ValueError):
                    grade.check("", grade.summary(edge))

    def test_reject_bad_output_even_on_successful_exit(self):
        for text in ("", "Incorrect output", self.basic * 2, self.basic + "extra\n",
                     self.basic.replace("353", "253"), self.basic.replace("1000", "500"),
                     self.basic.replace("35.3%", "25.3%"), self.basic.replace("%", ""),
                     self.basic.replace("35.3", "NaN"), self.basic.replace(": F", ": A"),
                     self.basic.split("Final Letter")[0]):
            with self.subTest(text=text), patch.object(grade, "run_program", return_value=text):
                with self.assertRaises(ValueError):
                    grade.check("", grade.summary(self.basic))

    def test_hardcoded_primary_answer_does_not_pass(self):
        with patch.object(grade, "run_program", return_value=self.basic):
            with self.assertRaisesRegex(ValueError, "Boundary check"):
                grade.grade("basic")
