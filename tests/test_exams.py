from datetime import datetime

import pytest

from core import KST
from exams import ExamStore, parse_when


def test_parse():
    assert parse_when(" 2027-01-08  09:00 ") == datetime(2027, 1, 8, 9, tzinfo=KST)
    for bad in ["", "2027-01-08", "2027-13-01 09:00", "내일 09:00"]:
        with pytest.raises(ValueError):
            parse_when(bad)


def test_add_persists_sorted_without_duplicates(tmp_path):
    p = tmp_path / "exams.json"
    s = ExamStore(p)
    late, early = parse_when("2027-01-08 09:00"), parse_when("2026-12-18 09:00")
    assert s.add(late) and s.add(early) and not s.add(late)
    assert ExamStore(p).all() == [early, late]


def test_remove(tmp_path):
    s = ExamStore(tmp_path / "e.json")
    a, b = parse_when("2027-01-08 09:00"), parse_when("2027-01-08 14:00")
    s.add(a); s.add(b)
    with pytest.raises(ValueError):
        s.remove("2027-01-08")
    assert s.remove("2027-01-08 14:00") == b
    assert s.remove("2027-01-08") == a
    assert s.remove("2027-01-08") is None


def test_corrupt_file_is_an_error_not_empty(tmp_path):
    p = tmp_path / "e.json"
    p.write_text("{oops")
    with pytest.raises(Exception):
        ExamStore(p).all()
