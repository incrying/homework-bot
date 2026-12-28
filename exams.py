"""과제 마감 일정을 파일에 저장한다."""
import json
import os
import threading
from datetime import datetime
from pathlib import Path

from core import KST

FORMAT = "%Y-%m-%d %H:%M"


def parse_when(text):
    return datetime.strptime(" ".join(text.split()), FORMAT).replace(tzinfo=KST)


def write_json(path, data):
    """쓰다가 꺼져도 기존 파일이 깨지지 않게 저장한다."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class ExamStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def all(self):
        if not self.path.exists():
            return []
        return sorted(parse_when(s) for s in json.loads(self.path.read_text(encoding="utf-8")))

    def _save(self, exams):
        write_json(self.path, [e.strftime(FORMAT) for e in sorted(exams)])

    def add(self, when):
        """새로 추가했으면 True, 이미 있으면 False"""
        with self._lock:
            exams = self.all()
            if when in exams:
                return False
            self._save([*exams, when])
            return True

    def remove(self, text):
        """날짜 또는 날짜+시각으로 삭제. 지운 마감을 돌려주고, 없으면 None"""
        text = " ".join(text.split())
        try:
            day, exact = datetime.strptime(text, "%Y-%m-%d").date(), None
        except ValueError:
            day, exact = None, parse_when(text)
        with self._lock:
            exams = self.all()
            hits = [e for e in exams if e == exact or e.date() == day]
            if len(hits) > 1:
                raise ValueError("그날 마감이 여러 개예요. 시각까지 적어주세요.")
            if not hits:
                return None
            self._save([e for e in exams if e != hits[0]])
            return hits[0]
