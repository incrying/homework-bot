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


FLOWER = {"user": T, "ts": ts(2026, 12, 24, 13, 24), "reply_count": 21,
          "text": "ml_CH01_과제_꽃_이름_20261224.ipynb",
          "files": [f("CH01_과제_꽃종류분류_문제.ipynb")]}
WEATHER = {"user": T, "ts": ts(2026, 12, 14, 9, 13), "reply_count": 41,
              "text": "이름_20261214_날씨분석_자유주제.ipynb"}
NOW = datetime(2026, 12, 28, 9, 30, tzinfo=KST)
EXAM = datetime(2027, 1, 8, 9, 0, tzinfo=KST)


def test_both_posts_are_assignments_newest_first():
    got = find_assignments([WEATHER, FLOWER], {T})
    assert [a.name for a in got] == ["CH01 꽃종류분류", "날씨분석 자유주제"]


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


def report(when=None, exams=(EXAM,), now=NOW, msg=FLOWER):
    a = find_assignments([msg], {T})
    return build_report([(a[0], when, "https://x/p")], list(exams), now)


def test_pending_with_deadline():
    out = report()
    assert "0/1 제출" in out
    assert "⏳ CH01 꽃종류분류" in out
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
    assert "마감 12/18" in report(exams=(EXAM, before), msg=WEATHER)


def test_no_exam_and_no_assignments():
    assert "마감 미정" in report(exams=())
    assert "과제 글이 없어요" in build_report([], [], NOW)


def test_slack_markup_in_name_is_escaped():
    m = {"user": T, "ts": "1.0", "text": "이름_회귀.ipynb", "files": [f("a&b<!channel>.ipynb")]}
    assert "a&amp;b&lt;!channel&gt;" in report(msg=m)


BOOKS = {"user": T, "ts": ts(2026, 12, 10, 11, 37), "reply_count": 32,
         "text": "<https://example.com/readme.md>\n"
                 "• 두꺼운 책은 인기가 많을까?\n• 표지가 밝을수록 잘 팔릴까?"}


def thread(*users, name="a.ipynb"):
    return lambda m: [{"user": u, "ts": f"{float(m['ts']) + i + 1:.6f}", "thread_ts": m["ts"], "files": [f(name)]}
                      for i, u in enumerate(users)]


def test_post_without_filename_counts_when_students_submit():
    got = find_assignments([BOOKS], {T}, thread("A", "B", "C"))
    assert [a.name for a in got] == ["두꺼운 책은 인기가 많을까?"]
    assert find_assignments([BOOKS], {T}, thread("A", "A", "A", "B")) == []
    assert find_assignments([BOOKS], {T}, thread("A", "B", T)) == []
    assert find_assignments([BOOKS], {T}, thread("A", "B", "C", name="질문.png")) == []


def test_overrides_win_over_rules():
    from core import parse_overrides
    link = lambda m: "https://ws.slack.com/archives/C1/p" + m["ts"].replace(".", "")
    add, skip, bad = parse_overrides(
        f"# 설명\n추가 {link(BOOKS)} 책 인기 분석\n제외 {link(FLOWER)}?thread_ts=1\n추가 이상한줄\n")
    assert bad == ["추가 이상한줄"]
    got = find_assignments([BOOKS, FLOWER, WEATHER], {T}, add=add, skip=skip)
    assert [a.name for a in got] == ["날씨분석 자유주제", "책 인기 분석"]


def test_team_posts_are_not_tracked_unless_added():
    msgs = [{"user": T, "ts": f"{i}.0", "text": t, "reply_count": 16} for i, t in enumerate([
        "연습A_팀원이름.zip", "연습B_팀원이름.zip",
        "자유주제_팀원이름.zip"], 1)]
    assert find_assignments(msgs, {T}, thread("A", "B", "C")) == []
    assert [a.name for a in find_assignments(msgs, {T}, add={"1.0": ""})] == ["연습A"]
    solo = {"user": T, "ts": "5.0", "text": "팀원과 상의해도 됩니다. 이름_회귀.zip"}
    assert [a.name for a in find_assignments([solo], {T})] == ["회귀"]


def test_two_problems_in_one_post():
    m = {"user": T, "ts": "1.0", "text": "ml_CH02_과제A_고양이분류-이름_20261218.ipynb",
         "files": [f("CH02_과제A_고양이분류_문제 (2).ipynb"), f("CH02_과제B_강아지그룹_문제 (1).ipynb"),
                   f("data.zip")]}
    got = find_assignments([m], {T})
    assert [a.name for a in got] == ["CH02 과제A 고양이분류 / 과제B 강아지그룹"]
    b_only = {"user": ME, "ts": "9.0", "thread_ts": "1.0", "files": [f("ml_CH02_과제B_나.ipynb")]}
    assert find_submission([b_only], ME, "1.0").timestamp() == 9
    del m["files"]
    assert find_assignments([m], {T})[0].name == "ml CH02 과제A 고양이분류"


def test_answers_and_polls_are_not_assignments():
    answer = {"user": T, "ts": "1.0", "text": "", "reply_count": 9,
              "files": [f("과제1_책_정답_(6).ipynb")]}
    poll = {"user": T, "ts": "2.0", "text": "내일 보강 가능하신 분 이모지 눌러주세요", "reply_count": 5}
    assert find_assignments([answer], {T}, thread("A", "B", "C")) == []
    chat = lambda m: [{"user": u, "ts": f"3{i}.0", "thread_ts": "2.0", "text": "네"} for i, u in enumerate("ABCDE")]
    assert find_assignments([poll], {T}, chat) == []
    both = {**answer, "files": [f("CH03_회귀_문제.ipynb"), f("CH02_분류_정답.ipynb")]}
    assert [a.name for a in find_assignments([both], {T}, thread("A", "B", "C"))] == ["CH03 회귀"]
    assert len(find_assignments([answer], {T}, add={"1.0": ""})) == 1


def test_files_only_post_counts_only_when_students_submit_there():
    files = {"user": T, "ts": "1.0", "text": "", "reply_count": 4, "files": [
        f("1_연습장 기초_과제_심화.ipynb"), f("1_연습장 기초_과제_기본.ipynb"),
        f("1_연습장_기초_실습문제.ipynb")]}
    submit = {"user": T, "ts": "2.0", "text": "연습 1 과제 제출 - 이름_20270107_연습기본1.ipynb (댓글로 제출해주세요)"}
    assert [a.name for a in find_assignments([files, submit], {T})] == ["연습기본1"]
    assert len(find_assignments([files], {T}, thread("A", "B"))) == 0
    assert len(find_assignments([files], {T}, thread("A", "B", "C"))) == 1


@pytest.mark.parametrize("text, name", [
    ("2027-01-05 예시확인문제_ 파일로제출하는경우 20270105이름예시확인문제 , / 코드 &lt;/&gt; 로 제출가능", "예시확인문제"),
    ("2027-01-05 예시과제_ 파일로제출하는경우 20270105이름예시과제, / 코드 &lt;/&gt; 로 제출가능", "예시과제"),
    ("20270106도표과제기본_ 파일로제출하는경우 20270106이름도표과제기본, / 코드 로 제출가능", "도표과제기본"),
    ("20270106도표과제3_1색칠_ 파일로제출하는경우 20270106이름도표과제3_1색칠, / 코드 로 제출가능",
     "도표과제3_1색칠"),
])
def test_names_without_extension_accept_any_file_or_code(text, name):
    m = {"user": T, "ts": "1.0", "text": text, "files": [f("예시.sql")]}
    got = find_assignments([m], {T})
    assert [(a.name, a.free_form) for a in got] == [(name, True)]
    r = lambda **kw: find_submission([{"user": ME, "ts": "2.0", "thread_ts": "1.0", **kw}], ME, "1.0", True)
    assert r(files=[f("20270105나예시.sql")]) and r(text="```SELECT 1```") and r(files=[f("", mode="snippet")])
    assert not r(text="질문 있어요") and not r(files=[f("a.sql", mode="tombstone")])


def test_free_form_does_not_loosen_other_posts():
    normal = {"user": T, "ts": "1.0", "text": "20270107이름_연습.ipynb 제출"}
    assert [a.free_form for a in find_assignments([normal], {T})] == [False]
    for text in ["20270105이름 순서대로 앉아주세요", "20270105팀원이름예시과제 제출", "2027-01-05 내일까지 제출"]:
        assert find_assignments([{"user": T, "ts": "1.0", "text": text}], {T}) == []


def test_team_number_in_filename_is_team_homework():
    names = lambda text: [a.name for a in find_assignments([{"user": T, "ts": "1.0", "text": text}], {T})]
    assert names("조별로 압축해서 댓글로 제출해주세요. 1팀_주제명_20270107.zip") == []
    assert names("2조_발표자료.zip") == [] and names("N팀_주제.zip") == []
    assert names("1조_이름_회귀.ipynb") and names("이름_3연습.ipynb") and names("이름_회귀.zip")
