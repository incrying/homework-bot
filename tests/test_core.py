import unicodedata
from datetime import datetime

import pytest

from core import KST, build_report, find_assignments, find_submission

T = "U_TEACHER"
ME = "U_ME"


def ts(y, m, d, h=0, mi=0):
    return f"{datetime(y, m, d, h, mi, tzinfo=KST).timestamp():.6f}"


def f(name, **kw):
    return {"name": name, **kw}


BOSTON = {"user": T, "ts": ts(2026, 12, 24, 13, 24), "reply_count": 21,
          "text": "ml_CH09_과제_보스턴_이름_20261224.ipynb",
          "files": [f("CH09_과제_보스턴주택가격선형회귀_문제.ipynb")]}
TIMESERIES = {"user": T, "ts": ts(2026, 12, 14, 9, 13), "reply_count": 41,
              "text": "이름_20261214_시계열분석_자유주제.ipynb"}
NOW = datetime(2026, 12, 28, 9, 30, tzinfo=KST)
EXAM = datetime(2027, 1, 8, 9, 0, tzinfo=KST)


def test_both_screenshot_posts_are_assignments_newest_first():
    got = find_assignments([TIMESERIES, BOSTON], {T})
    assert [a.name for a in got] == ["CH09 보스턴주택가격선형회귀", "시계열분석 자유주제"]


@pytest.mark.parametrize("msg", [
    {"user": "U_OTHER", "ts": "1.0", "text": "이름_과제.ipynb"},
    {"user": T, "ts": "1.0", "text": "오늘까지 꼭 제출하세요"},
    {"user": T, "ts": "1.0", "text": "", "files": [f("안내.pdf")]},
    {"user": T, "ts": "2.0", "thread_ts": "1.0", "text": "정답.ipynb"},
])
def test_not_assignments(msg):
    assert find_assignments([msg], {T}) == []


def test_name_falls_back_to_filename_when_nothing_left():
    got = find_assignments([{"user": T, "ts": "1.0", "text": "이름_과제_20261224.ipynb"}], {T})
    assert got[0].name == "이름_과제_20261224.ipynb"


def test_mac_decomposed_hangul_and_formatting():
    raw = unicodedata.normalize("NFD", "제출: `이름_2026-12-14_회귀.ipynb`")
    assert find_assignments([{"user": T, "ts": "1.0", "text": raw}], {T})[0].name == "회귀"


def test_submission_rules():
    root = "100.0"
    r = lambda t, user=ME, **kw: {"user": user, "ts": t, "thread_ts": root, **kw}
    parent = {"user": ME, "ts": root, "files": [f("a.ipynb")]}
    assert find_submission([parent], ME, root) is None
    assert find_submission([r("101.0", text="질문 있어요")], ME, root) is None
    assert find_submission([r("101.0", files=[f("캡처.png")])], ME, root) is None
    assert find_submission([r("101.0", user="U2", files=[f("a.ipynb")])], ME, root) is None
    assert find_submission([r("101.0", files=[f("a.ipynb", mode="tombstone")])], ME, root) is None
    got = find_submission([r("105.0", files=[f("b.ipynb")]), r("103.0", files=[f("A.IPYNB")])], ME, root)
    assert got.timestamp() == 103


def report(when=None, exams=(EXAM,), now=NOW, msg=BOSTON):
    a = find_assignments([msg], {T})
    return build_report([(a[0], when, "https://x/p")], list(exams), now)


def test_pending_with_deadline():
    out = report()
    assert "0/1 제출" in out
    assert "⏳ CH09 보스턴주택가격선형회귀" in out
    assert "마감 1/8 09:00 (D-11)" in out and "<https://x/p|글 바로가기>" in out


def test_exact_exam_start_is_late_and_one_minute_before_is_not():
    assert "지각" in report(EXAM)
    ok = report(datetime(2027, 1, 8, 8, 59, tzinfo=KST))
    assert "✅" in ok and "1/8 제출" in ok and "지각" not in ok


def test_missing_after_deadline_and_dday():
    assert "❌" in report(now=datetime(2027, 1, 8, 9, 0, tzinfo=KST))
    assert "D-DAY" in report(now=datetime(2027, 1, 8, 8, 0, tzinfo=KST))


def test_first_exam_after_post_is_used():
    before = datetime(2026, 12, 18, 9, tzinfo=KST)
    assert "마감 1/8" in report(exams=(EXAM, before))
    assert "마감 12/18" in report(exams=(EXAM, before), msg=TIMESERIES)


def test_no_exam_and_no_assignments():
    assert "마감 미정" in report(exams=())
    assert "과제 글이 없어요" in build_report([], [], NOW)


def test_slack_markup_in_name_is_escaped():
    m = {"user": T, "ts": "1.0", "text": "이름_회귀.ipynb", "files": [f("a&b<!channel>.ipynb")]}
    assert "a&amp;b&lt;!channel&gt;" in report(msg=m)


MUSIC = {"user": T, "ts": ts(2026, 12, 10, 11, 37), "reply_count": 32,
         "text": "<https://github.com/rfordatascience/tidytuesday/blob/x/readme.md>\n"
                 "• 인기 있는 음악은 재생 시간이 짧을까?\n• 음악의 템포가 빠를수록 인기도가 높을까?"}


def thread(*users, name="a.ipynb"):
    return lambda m: [{"user": u, "ts": f"{float(m['ts']) + i + 1:.6f}", "thread_ts": m["ts"], "files": [f(name)]}
                      for i, u in enumerate(users)]


def test_post_without_filename_counts_when_students_submit():
    got = find_assignments([MUSIC], {T}, thread("A", "B", "C"))
    assert [a.name for a in got] == ["인기 있는 음악은 재생 시간이 짧을까?"]
    assert find_assignments([MUSIC], {T}, thread("A", "A", "A", "B")) == []
    assert find_assignments([MUSIC], {T}, thread("A", "B", T)) == []
    assert find_assignments([MUSIC], {T}, thread("A", "B", "C", name="질문.png")) == []


def test_overrides_win_over_rules():
    from core import parse_overrides
    link = lambda m: "https://ws.slack.com/archives/C1/p" + m["ts"].replace(".", "")
    add, skip, bad = parse_overrides(
        f"# 설명\n추가 {link(MUSIC)} 음악 인기도 분석\n제외 {link(BOSTON)}?thread_ts=1\n추가 이상한줄\n")
    assert bad == ["추가 이상한줄"]
    got = find_assignments([MUSIC, BOSTON, TIMESERIES], {T}, add=add, skip=skip)
    assert [a.name for a in got] == ["시계열분석 자유주제", "음악 인기도 분석"]


def test_team_posts_are_not_tracked_unless_added():
    msgs = [{"user": T, "ts": f"{i}.0", "text": t, "reply_count": 16} for i, t in enumerate([
        "공통A_팀원이름.zip - 노트북, 보고서(작성한경우)", "공통B_팀원이름.zip - 노트북, 보고서(작성한경우)",
        "자유주제_팀원이름.zip - 노트북, 보고서(필수)"], 1)]
    assert find_assignments(msgs, {T}, thread("A", "B", "C")) == []
    assert [a.name for a in find_assignments(msgs, {T}, add={"1.0": ""})] == ["공통A"]
    solo = {"user": T, "ts": "5.0", "text": "팀원과 상의해도 됩니다. 이름_회귀.zip"}
    assert [a.name for a in find_assignments([solo], {T})] == ["회귀"]


def test_two_problems_in_one_post():
    m = {"user": T, "ts": "1.0", "text": "ml_CH02_과제A_대출신용위험분류-이름_20261218.ipynb",
         "files": [f("CH02_과제A_대출신용위험분류_문제 (2).ipynb"), f("CH02_과제B_용접파이프그룹분할_문제 (1).ipynb"),
                   f("south+german+credit+update.zip")]}
    got = find_assignments([m], {T})
    assert [a.name for a in got] == ["CH02 과제A 대출신용위험분류 / 과제B 용접파이프그룹분할"]
    b_only = {"user": ME, "ts": "9.0", "thread_ts": "1.0", "files": [f("ml_CH02_과제B_민지.ipynb")]}
    assert find_submission([b_only], ME, "1.0").timestamp() == 9
    del m["files"]
    assert find_assignments([m], {T})[0].name == "ml CH02 과제A 대출신용위험분류"


def test_answers_and_polls_are_not_assignments():
    answer = {"user": T, "ts": "1.0", "text": "", "reply_count": 9,
              "files": [f("DAY1_과제1_대출_승인_데이터_EDA_정답_(6).ipynb")]}
    poll = {"user": T, "ts": "2.0", "text": "내일 보강 가능하신 분 이모지 눌러주세요", "reply_count": 5}
    assert find_assignments([answer], {T}, thread("A", "B", "C")) == []
    chat = lambda m: [{"user": u, "ts": f"3{i}.0", "thread_ts": "2.0", "text": "네"} for i, u in enumerate("ABCDE")]
    assert find_assignments([poll], {T}, chat) == []
    both = {**answer, "files": [f("CH03_회귀_문제.ipynb"), f("CH02_분류_정답.ipynb")]}
    assert [a.name for a in find_assignments([both], {T}, thread("A", "B", "C"))] == ["CH03 회귀"]
    assert len(find_assignments([answer], {T}, add={"1.0": ""})) == 1


def test_files_only_post_counts_only_when_students_submit_there():
    files = {"user": T, "ts": "1.0", "text": "", "reply_count": 4, "files": [
        f("1_Colab과 Python 기초_과제_심화.ipynb"), f("1_Colab과 Python 기초_과제_기본.ipynb"),
        f("1_Colab과_Python_기초_실습문제.ipynb")]}
    submit = {"user": T, "ts": "2.0", "text": "파이썬 1 기본 과제 제출 - 이름_20261102_파이썬기본1.ipynb (댓글로 제출해주세요)"}
    assert [a.name for a in find_assignments([files, submit], {T})] == ["파이썬기본1"]
    assert len(find_assignments([files], {T}, thread("A", "B"))) == 0
    assert len(find_assignments([files], {T}, thread("A", "B", "C"))) == 1


@pytest.mark.parametrize("text, name", [
    ("2026-10-23 CTE확인문제_ 파일로제출하는경우 20261023이름CTE확인문제 , / 코드 &lt;/&gt; 로 제출가능", "CTE확인문제"),
    ("2026-10-23 CTE과제_ 파일로제출하는경우 20261023이름CTE과제, / 코드 &lt;/&gt; 로 제출가능", "CTE과제"),
    ("20261027태블루과제차트기본_ 파일로제출하는경우 20261027이름태블루과제차트기본, / 코드 로 제출가능", "태블루과제차트기본"),
    ("20261027태블루과제3_1계산된필드_ 파일로제출하는경우 20261027이름태블루과제3_1계산된필드, / 코드 로 제출가능",
     "태블루과제3_1계산된필드"),
])
def test_names_without_extension_accept_any_file_or_code(text, name):
    m = {"user": T, "ts": "1.0", "text": text, "files": [f("Chapter09_과제.sql")]}
    got = find_assignments([m], {T})
    assert [(a.name, a.free_form) for a in got] == [(name, True)]
    r = lambda **kw: find_submission([{"user": ME, "ts": "2.0", "thread_ts": "1.0", **kw}], ME, "1.0", True)
    assert r(files=[f("20261023나CTE.sql")]) and r(text="```SELECT 1```") and r(files=[f("", mode="snippet")])
    assert not r(text="질문 있어요") and not r(files=[f("a.sql", mode="tombstone")])


def test_free_form_does_not_loosen_other_posts():
    normal = {"user": T, "ts": "1.0", "text": "20261102이름_파이썬.ipynb 제출"}
    assert [a.free_form for a in find_assignments([normal], {T})] == [False]
    for text in ["20261023이름 순서대로 앉아주세요", "20261023팀원이름CTE과제 제출", "2026-10-23 내일까지 제출"]:
        assert find_assignments([{"user": T, "ts": "1.0", "text": text}], {T}) == []


def test_team_number_in_filename_is_team_homework():
    names = lambda text: [a.name for a in find_assignments([{"user": T, "ts": "1.0", "text": text}], {T})]
    assert names("각 조별 프로젝트 twbx, ppt, 보고서 등 압축하여 제출 해주세요 댓글로 달아주시면됩니다 . 1팀_주제명_20261102.zip") == []
    assert names("2조_발표자료.zip") == [] and names("N팀_주제.zip") == []
    assert names("1조_이름_회귀.ipynb") and names("이름_3조건문.ipynb") and names("이름_회귀.zip")
