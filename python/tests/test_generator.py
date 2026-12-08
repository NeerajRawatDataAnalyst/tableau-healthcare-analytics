"""Generator determinism, size limits, synthetic-only identifiers and planted-signal recovery."""
import hashlib
import re
from pathlib import Path

import pandas as pd
import pytest

import generate_data
import pipeline
import run_local

DATA = pipeline.DATA_DIR


def _digest(folder: Path) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.csv"))}


@pytest.mark.slow
def test_generator_is_deterministic(tmp_path):
    generate_data.generate(tmp_path)
    assert _digest(tmp_path) == _digest(DATA)


def test_files_under_5_mb():
    for p in DATA.glob("*.csv"):
        assert p.stat().st_size < 5_000_000, p.name


def test_identifiers_are_synthetic_and_no_direct_identifiers():
    pats = pd.read_csv(DATA / "patients.csv", dtype=str)
    assert pats.patient_id.str.fullmatch(r"P\d{6}").all()
    assert set(pats.columns) == {"patient_id", "birth_year", "sex", "chronic_conditions", "home_facility_id"}
    for f in DATA.glob("*.csv"):
        header = f.read_text(encoding="utf-8").splitlines()[0].lower()
        assert not re.search(r"\b(first_name|last_name|ssn|mrn|address|phone|email|dob|date_of_birth)\b", header), f.name


def test_planted_signals_recovered(demo_con, monkeypatch):
    fc = {"series": []}
    sig = run_local.planted_signals(demo_con, fc)
    assert all(s["recovered"] for s in sig.values()), {k: v["recovered"] for k, v in sig.items()}
    assert sig["rising_los_unit"]["detected"] == "F02-MED"
    assert sig["high_denial_payer"]["top_reason"] == "CO-197"
