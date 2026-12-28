"""각자 목록에서 제외한 과제를 저장한다. {슬랙 멤버 ID: [글 번호]}"""
import json
import threading
from pathlib import Path

from exams import write_json


class HiddenStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self):
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def get(self, user):
        return set(self._load().get(user, []))

    def change(self, user, ids, hide):
        with self._lock:
            data = self._load()
            mine = set(data.get(user, []))
            data[user] = sorted(mine | set(ids) if hide else mine - set(ids))
            write_json(self.path, data)

    def first_visit(self, user):
        """처음 온 사람이면 기록하고 True"""
        with self._lock:
            data = self._load()
            if user in data:
                return False
            data[user] = []
            write_json(self.path, data)
            return True
