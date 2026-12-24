"""Run one Lab 06 grading group. Only the final summary is graded."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import sys
import tempfile


CASES = Path(__file__).with_name("autograding.json")
MAX_OUTPUT = 256 * 1024
# The lab uses float. With std::fixed, 120% can print as 120.000008%.
PERCENT_TOLERANCE = Decimal("0.00001")
# Each 30-point group also checks a cutoff the original three inputs miss.
# Course points, A/B/C/D thresholds and scores. Stop at the first negative.
# Extra scores distinguish stopping from skipping negatives until EOF.
BOUNDARIES = {
    "basic": ("200 180 160 140 120 0 45.5 94.5 -2 71 -1", "140", "200", "70", "C"),
    # A half-point at the B cutoff exposes a truncated final sum.
    "passing": ("500 460 390.5 330 290 185.5 205 -1 125 -1", "390.5", "500", "78.1", "B"),
    "edge": ("1000 900 800 700 600 600 -1 205 -1", "600", "1000", "60", "D"),
}
FIELDS = (
    ("Total Points Earned", ""),
    ("Total Points Possible", ""),
    ("Total Percentage", "%"),
    ("Final Letter Grade", ""),
)


def summary(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines.count("Final Results") != 1:
        raise ValueError("Print a single Final Results heading on its own line.")
    start = lines.index("Final Results") + 1
    if len(lines) - start != len(FIELDS):
        raise ValueError("Print exactly four result lines after Final Results.")
    values = []
    for (label, suffix), line in zip(FIELDS, lines[start:]):
        key, colon, value = line.partition(":")
        value = value.strip()
        if key.strip() != label or not colon or not value.endswith(suffix):
            raise ValueError(f"Expected '{label}:' followed by its value{suffix}.")
        if label == "Final Letter Grade":
            if value not in {"A", "B", "C", "D", "F"}:
                raise ValueError("Expected one uppercase letter grade.")
        else:
            value = value.removesuffix(suffix).strip()
            if len(value) > 32 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                raise ValueError(f"Expected a number for {label}.")
            value = Decimal(value)
        values.append(value)
    return tuple(values)


def limit_file_size():
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))


def run_program(data):
    # Limit runaway output before reading it into memory. This runs on Linux.
    with tempfile.TemporaryFile() as output:
        with subprocess.Popen(
            ["./main"], stdin=subprocess.PIPE, stdout=output,
            stderr=subprocess.DEVNULL, start_new_session=True,
            preexec_fn=limit_file_size,
        ) as proc:
            try:
                proc.communicate(data.encode(), timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                raise ValueError("Time limit exceeded. Check the negative sentinel.") from None
            if proc.returncode == -signal.SIGXFSZ:
                raise ValueError("Output limit exceeded. Check the input loop.")
            if proc.returncode:
                raise ValueError(f"Program exited with status {proc.returncode}.")
        output.seek(0)
        result = output.read(MAX_OUTPUT)
        if len(result) == MAX_OUTPUT:
            raise ValueError("Output limit exceeded. Check the input loop.")
        return result.decode("utf-8")


def check(data, expected):
    actual = summary(run_program(data))
    for (label, suffix), got, want in zip(FIELDS, actual, expected):
        if suffix == "%" and abs(got - want) <= PERCENT_TOLERANCE:
            continue
        if got != want:
            raise ValueError(f"{label} expected {want}{suffix}, received {got}{suffix}.")


def grade(group):
    tests = json.loads(CASES.read_text(encoding="utf-8"))["tests"]
    command = f"python3 -I .github/classroom/grade.py {group}"
    test, = [case for case in tests if case["run"] == command]
    check(test["input"], summary(test["output"]))
    data, earned, possible, percent, letter = BOUNDARIES[group]
    try:
        check(data.replace(" ", "\n") + "\n",
              (Decimal(earned), Decimal(possible), Decimal(percent), letter))
    except ValueError as error:
        raise ValueError(f"Boundary check for grade {letter}. {error}") from error
    # Emit the canonical formatting only after both actual outputs matched.
    sys.stdout.write(test["output"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=BOUNDARIES)
    try:
        grade(parser.parse_args().group)
    except (ValueError, OSError) as error:
        sys.exit(f"Lab 06 failed. {error}")
