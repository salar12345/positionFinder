"""End-to-end extraction quality on the fictional sample resumes (file → text → profile)."""

import io

import pytest

from apps.resumes.extraction import extract_from_resume, normalize_text
from apps.resumes.parsers import extract_docx_text, extract_pdf_text
from tests.resumes.builders import build_sample
from tests.resumes.samples import SAMPLES, TODAY


def _extract(sample):
    data, name = build_sample(sample)
    parser = extract_pdf_text if name.endswith(".pdf") else extract_docx_text
    return extract_from_resume(normalize_text(parser(io.BytesIO(data))), today=TODAY)


@pytest.fixture(scope="module")
def results():
    return [(s, _extract(s)) for s in SAMPLES]


def test_skills_recall_and_precision(results):
    expected = found = correct = 0
    for sample, ex in results:
        want, got = sample["expected"]["skills"], set(ex.skills)
        expected += len(want)
        found += len(got)
        correct += len(want & got)
    recall, precision = correct / expected, correct / found
    print(f"\nskills recall={recall:.0%} precision={precision:.0%}")
    assert recall >= 0.80
    assert precision >= 0.80


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["id"] for s in SAMPLES])
def test_years_within_one_year(sample):
    ex = _extract(sample)
    assert ex.years_experience == pytest.approx(sample["expected"]["years"], abs=1.0)


def test_seniority_correct_on_most_samples(results):
    correct = sum(ex.seniority == s["expected"]["seniority"] for s, ex in results)
    assert correct >= len(results) - 1


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["id"] for s in SAMPLES])
def test_titles_and_location(sample):
    ex = _extract(sample)
    assert ex.titles[:1] == sample["expected"]["titles"][:1]
    assert ex.location == sample["expected"]["location"]
