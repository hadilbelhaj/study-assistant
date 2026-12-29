"""Run with only the public v1 score rows. No course data or judge keys."""

import csv
import io

import pytest

from documentation.tools.judge_results import FIELDS, SNAPSHOT, read_rows, results


def test_reproduces_saved_split_denominators_and_pass_counts():
    text = results(read_rows(SNAPSHOT.read_text(encoding="utf8")))
    assert "10/13 | 9/13 | 19/26" in text
    assert "13/13 | 11/13 | 24/26" in text
    assert "2/2 | 2/2 | 4/4" in text
    assert "89.7% · 21/26" in text
    assert "84.2% · 21/26" in text
    assert "91.0% | 0.872 | 22/26" in text


@pytest.mark.parametrize(
    "index, field, value",
    [
        (0, "id", "g002"),
        (0, "split", "test"),
        (0, "faithfulness", ""),
        (1, "correctness", "nan"),
        (1, "50/50", "1 1"),
        (1, "50/50", "9"),
        (1, "context", "2"),
        (10, "refusal", "0"),
        (10, "relevancy", "1"),
        (10, "citation", "1"),
        (15, "Qwen", "1"),
    ],
)
def test_rejects_inconsistent_public_rows(index, field, value):
    rows = list(csv.DictReader(SNAPSHOT.read_text(encoding="utf8").splitlines()))
    rows[index][field] = value
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    with pytest.raises(ValueError):
        read_rows(out.getvalue())


def test_rejects_raw_text_columns_and_incomplete_runs():
    text = SNAPSHOT.read_text(encoding="utf8")
    for changed in (text.replace("id,split,", "id,question,", 1), text.rsplit("\n", 2)[0]):
        with pytest.raises(ValueError):
            read_rows(changed)
