from datetime import datetime

import pytest
from slack_sdk.errors import SlackApiError

from bot import Config, Handlers, SlackReader
from core import KST
from exams import ExamStore
from hidden import HiddenStore

T, ME = "UT", "UME"
NOW = datetime(2026, 12, 28, 9, 30, tzinfo=KST)
TS = f"{datetime(2026, 12, 24, 13, 24, tzinfo=KST).timestamp():.6f}"
R1 = f"{float(TS) + 60:.6f}"
R2 = f"{float(TS) + 90:.6f}"


class FakeClient:
    def __init__(self, error=None):
        self.error, self.reply_calls = error, 0
        self.parent = {"user": T, "ts": TS, "text": "이름_회귀.ipynb", "reply_count": 2, "latest_reply": R2}

    def conversations_history(self, cursor=None, **kw):
        if self.error:
            raise SlackApiError("x", {"error": self.error})
        if not cursor:
            return {"messages": [], "response_metadata": {"next_cursor": "p2"}}
        return {"messages": [self.parent], "response_metadata": {"next_cursor": ""}}

    def conversations_replies(self, cursor=None, **kw):
        self.reply_calls += 1
        if not cursor:
            return {"messages": [self.parent], "response_metadata": {"next_cursor": "p2"}}
        return {"messages": [{"user": ME, "ts": R2, "thread_ts": TS, "files": [{"name": "나.ipynb"}]}]}


def make(tmp_path, client):
    cfg = Config("xoxb", "xapp", "C1", {T}, {"UADMIN"})
    return Handlers(cfg, SlackReader(client, "C1", "https://ws.slack.com/"),
                    ExamStore(tmp_path / "e.json"), HiddenStore(tmp_path / "h.json"), now=lambda: NOW,
                    overrides=tmp_path / "overrides.txt")


def test_status_reads_all_pages_and_is_per_caller(tmp_path):
    h = make(tmp_path, FakeClient())
    assert "1/1 제출" in h.status(ME)
    other = h.status("U_OTHER")
    assert "0/1 제출" in other
    assert f"https://ws.slack.com/archives/C1/p{TS.replace('.', '')}" in other


def test_thread_refetched_only_when_changed(tmp_path):
    c = FakeClient()
    h = make(tmp_path, c)
    h.status(ME); h.status("U2")
    assert c.reply_calls == 2
    c.parent = {**c.parent, "reply_count": 3}
    h.status(ME)
    assert c.reply_calls == 4


@pytest.mark.parametrize("err,hint", [("not_in_channel", "/invite"), ("ratelimited", "잠시 후")])
def test_failure_never_looks_like_missing(tmp_path, err, hint):
    out = make(tmp_path, FakeClient(err)).status(ME)
    assert "확인 실패" in out and hint in out and "미제출" not in out


def test_corrupt_exam_file_reports_failure(tmp_path):
    h = make(tmp_path, FakeClient())
    (tmp_path / "e.json").write_text("{")
    assert "확인 실패" in h.status(ME)


def test_only_admin_changes_exams_but_anyone_lists(tmp_path):
    h = make(tmp_path, FakeClient())
    assert "관리자만" in h.add_exam(ME, "2027-01-08 09:00")
    assert "1/8" in h.add_exam("UADMIN", "2027-01-08 09:00")
    assert "이미" in h.add_exam("UADMIN", "2027-01-08 09:00")
    assert "예:" in h.add_exam("UADMIN", "다음주")
    assert "2027-01-08" in h.list_exams(ME, "")
    assert "관리자만" in h.remove_exam(ME, "2027-01-08")
    assert "삭제" in h.remove_exam("UADMIN", "2027-01-08")
    assert "없어요" in h.list_exams(ME, "")


def test_check_lists_missed_posts_with_reply_file_types(tmp_path, capsys):
    from bot import check
    c = FakeClient()
    c.parent["text"] = "자유 주제로 분석해 보세요"
    h = make(tmp_path, c)
    check(h.config, h.reader, tmp_path / "overrides.txt")
    out = capsys.readouterr().out
    assert "과제 0개" in out and "자유 주제로" in out and ".ipynb 1개" in out
    (tmp_path / "overrides.txt").write_text(f"추가 {h.reader.link(TS)} 자유분석", encoding="utf-8-sig")
    check(h.config, h.reader, tmp_path / "overrides.txt")
    assert "자유분석: 제출자 1명" in capsys.readouterr().out


def test_personal_hide_and_restore(tmp_path):
    c = FakeClient()
    h = make(tmp_path, c)
    assert "먼저" in h.status("U2", "제외 1")
    assert "[1] ⏳ 회귀" in h.status("U2")
    for bad in ["제외", "제외 0", "제외 2", "제외 ²", "제외 가"]:
        assert "번호를" in h.status("U2", bad)
    assert "제외했어요: 회귀" in h.status("U2", "제외 1")
    out = h.status("U2")
    assert "0/0 제출" in out and "회귀" not in out and "제외한 과제 1개" in out
    assert "0/1 제출" in h.status("U3")  # 다른 사람에게는 영향 없음
    h2 = make(tmp_path, c)  # 봇을 다시 켜도 유지
    assert "[1] 회귀" in h2.status("U2", "제외목록")
    assert "다시" in h2.status("U2", "복구 1")
    assert "[1] ⏳ 회귀" in h2.status("U2")
    assert "사용법" in h.status("U2", "도움")


def test_number_means_what_the_user_saw(tmp_path):
    c = FakeClient()
    h = make(tmp_path, c)
    h.status("U2")
    new = {"user": T, "ts": f"{float(TS) + 5000:.6f}", "text": "새과제.ipynb"}
    c.conversations_history = lambda **k: {"messages": [new, c.parent]}
    h.status("U3")
    assert "제외했어요: 회귀" in h.status("U2", "제외 1")


def test_hidden_but_submitted_is_shown(tmp_path):
    h = make(tmp_path, FakeClient())
    h.hidden.change(ME, [TS], hide=True)
    assert "1/1 제출" in h.status(ME)


def test_usage_first_time_and_on_request(tmp_path):
    c = FakeClient()
    first = make(tmp_path, c).status("U2")
    assert "처음 오셨네요" in first and "0/1 제출" in first
    h = make(tmp_path, c)
    again = h.status("U2")
    assert "처음 오셨네요" not in again and "/과제 사용법" in again
    assert "표시" in h.status("U2", "사용법") and "관리자용" not in h.status("U2", "사용법")
    assert "/시험등록" in h.status("UADMIN", "사용법")


def test_failed_first_call_still_gets_usage_later(tmp_path):
    c = FakeClient("ratelimited")
    h = make(tmp_path, c)
    assert "확인 실패" in h.status("U2")
    c.error = None
    assert "처음 오셨네요" in h.status("U2")


def test_past_deadline_hidden_by_default_but_counted(tmp_path):
    h = make(tmp_path, FakeClient())
    h.add_exam("UADMIN", "2026-12-28 09:30")  # NOW와 같은 시각: 시험 시작 = 마감
    h.status("U2")
    out = h.status("U2")
    assert "지금 해야 할 과제가 없어요" in out and "회귀" not in out
    assert "마감 지난 과제 1개 (미제출 1개)" in out
    assert "번호를" in h.status("U2", "제외 1")
    assert "[1] ❌ 회귀" in h.status("U2", "전체")
    assert "제외했어요: 회귀" in h.status("U2", "제외 1")
    assert "미제출 1개" not in h.status("U2")
    assert "마감 지난 과제 1개 ·" in h.status(ME, "전체") + h.status(ME)
    h.remove_exam("UADMIN", "2026-12-28")
    h.add_exam("UADMIN", "2026-12-28 09:31")
    assert "D-DAY" in h.status("U3")
