"""MedGas 2 names itself in the stamp of every result."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import job


def test_stamp_names_medgas_2():
    assert job.application_name({"app_version": "2.0.0-alpha.1"}) == "MedGas 2 2.0.0-alpha.1"


def test_stamp_name_without_a_version():
    assert job.application_name({}) == "MedGas 2 ?"
