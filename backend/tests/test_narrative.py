"""
Narrative accuracy tests (Prompt 8 §3): every number in the narrative must
appear somewhere in the underlying result data. Hallucinated figures are a
blocker per PRD §12.
"""

import re
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def extract_numbers(text: str) -> list[float]:
    """Pull numeric values out of a prose string, stripping commas and $ signs."""
    raw = re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", text)
    result = []
    for r in raw:
        try:
            result.append(float(r.replace(",", "")))
        except ValueError:
            pass
    return result


def flatten_rows(rows: list) -> set[float]:
    """Collect every numeric value from result rows as floats, including rounded versions."""
    values: set[float] = set()
    for row in rows:
        for val in row:
            if val is None:
                continue
            s = str(val).replace(",", "")
            try:
                f = float(s)
                values.add(f)
                # Also add rounded-to-integer version since prose narratives round dollar amounts
                values.add(round(f))
                values.add(float(int(f)))
            except ValueError:
                for m in re.findall(r"\d+(?:\.\d+)?", s):
                    try:
                        f = float(m)
                        values.add(f)
                        values.add(round(f))
                    except ValueError:
                        pass
    return values


TEMPLATES = [
    "permit_trends",
    "av_rmv_divergence",
    "industrial_employment",
    "new_construction_types",
    "commercial_vs_industrial",
]


@pytest.mark.parametrize("template", TEMPLATES)
def test_narrative_numbers_match_data(template):
    r = client.post("/query", json={"template": template})
    assert r.status_code == 200
    data = r.json()
    assert data["error"] is None, f"Query error: {data['error']}"
    assert data["narrative"], "Narrative is empty"

    narrative_nums = extract_numbers(data["narrative"])
    if not narrative_nums:
        return  # No numbers in narrative — acceptable

    data_values = flatten_rows(data["rows"])

    hallucinated = []
    for num in narrative_nums:
        if num not in data_values:
            hallucinated.append(num)

    assert not hallucinated, (
        f"Template '{template}' narrative contains numbers not in data: {hallucinated}\n"
        f"Narrative: {data['narrative'][:300]}\n"
        f"Data values sample: {sorted(data_values)[:20]}"
    )
