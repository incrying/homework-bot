"""과제 글과 제출을 판별하는 규칙. 슬랙에 접속하지 않으므로 따로 테스트할 수 있다."""
import html
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
EXTS = (".ipynb", ".zip")  # 과제와 제출로 인정할 파일
# 과제 이름에서 뺄 단어
NOISE = {"이름", "팀원이름", "과제", "문제"}

_FILENAME = re.compile(r"[^\s`*<>|/]+\.(?:ipynb|zip)(?![A-Za-z0-9])", re.IGNORECASE)
# 확장자 없이 적은 제출 이름: 20261023이름CTE과제, / 코드 </> 로 제출가능
_FREE_NAME = re.compile(r"(?<!\d)20\d{6}[_\s]*이름[_\s]*([^,/\n]*)")
_URL = re.compile(r"<https?://[^>]*>|https?://\S+")
_LINK_TS = re.compile(r"/p(\d{10})(\d{6})")
# 글에 파일명이 없어도 이만큼의 수강생이 댓글에 과제 파일을 올렸으면 과제로 본다
MIN_SUBMITTERS = 3

# 파일명에 이런 말이 있으면 팀 과제로 보고 추적하지 않는다
_TEAM = re.compile(r"팀원|팀명|팀이름")
# 1팀_주제명.zip, 2조_발표.zip. 1조_이름_회귀.ipynb처럼 이름이 있으면 개인 과제다
_TEAM_NUMBER = re.compile(r"(?:^|[_\s-])(?:\d+|[NnXxOo○])(?:팀|조)(?![가-힣])")
# 강사가 올린 정답 파일. 이것만 있는 글은 과제가 아니다
_ANSWER = re.compile(r"정답|해설|solution", re.IGNORECASE)
_JUNK = re.compile(r"\s*\(\d+\)$|-(?:팀원)?이름")  # 내려받을 때 붙는 (1), 이름 자리

_DATE = re.compile(r"(?<!\d)20\d{2}[-.]?\d{2}[-.]?\d{2}(?!\d)")


@dataclass(frozen=True)
class Assignment:
    ts: str
    name: str
    posted: datetime
    free_form: bool = False  # 파일 종류와 상관없이, 코드로도 낼 수 있는 과제


def _nfc(s):
    # 맥에서 올린 한글 파일명은 자모가 분리돼 있어 합쳐준다
    return unicodedata.normalize("NFC", s or "")


def to_time(ts):
    return datetime.fromtimestamp(float(ts), KST)


def submission_files(message):
    """메시지에 첨부된 .ipynb/.zip 파일명. 삭제된 파일은 뺀다."""
    return [_nfc(f.get("name")) for f in message.get("files") or []
            if f.get("mode") != "tombstone" and _nfc(f.get("name")).lower().endswith(EXTS)]


def is_submission(message, free_form=False):
    """과제 파일을 올렸는지. 자유 형식 과제는 아무 파일이나 코드 블록도 제출로 본다."""
    if not free_form:
        return bool(submission_files(message))
    files = [f for f in message.get("files") or [] if f.get("mode") != "tombstone"]
    return bool(files) or "```" in (message.get("text") or "")


def free_form_name(message):
    """확장자 없이 제출 이름만 적은 글이면 과제 이름, 아니면 None"""
    text = html.unescape(_nfc(message.get("text")))
    found = _FREE_NAME.search(text)
    if not found or "제출" not in text or _FILENAME.search(text):
        return None
    return found[1].strip(" _*`~") or title_from_text(message.get("text"))


def _words(filename):
    stem = _DATE.sub("_", _JUNK.sub("", filename.rsplit(".", 1)[0]))
    return [w for w in re.split(r"[_\s]+", stem) if w and w not in NOISE]


def clean_name(filename):
    return " ".join(_words(filename)) or filename


def combined_name(filenames):
    """문제 파일이 여러 개면 이름을 함께 적는다. 데이터 zip은 노트북이 있으면 뺀다."""
    books = [n for n in filenames if n.lower().endswith(".ipynb")] or filenames[:1]
    first, parts = _words(books[0]), [clean_name(books[0])]
    for n in books[1:]:
        words = _words(n)
        same = 0
        while same < min(len(first), len(words)) and first[same] == words[same]:
            same += 1
        part = " ".join(words[same:])
        if part and part not in parts:
            parts.append(part)
    return " / ".join(parts)


def posted_names(message):
    """강사 글에 적힌 과제 파일명과 첨부된 과제 파일명"""
    return _FILENAME.findall(html.unescape(_nfc(message.get("text")))), submission_files(message)


def is_team(message):
    written, attached = posted_names(message)
    return any(_TEAM.search(n) or (_TEAM_NUMBER.search(n) and "이름" not in n)
               for n in written + attached)


def title_from_text(text):
    """파일명이 없는 글은 링크를 뺀 첫 줄을 이름으로 쓴다."""
    for line in _URL.sub(" ", _nfc(text)).splitlines():
        line = html.unescape(line).strip(" \t•◦*_~`->")
        if line:
            return line if len(line) <= 30 else line[:30] + "…"
    return "제목 없는 과제"


def parse_overrides(text):
    """'추가 링크 이름' / '제외 링크' 줄을 읽는다. (추가 {ts: 이름}, 제외 {ts}, 잘못된 줄)"""
    add, skip, bad = {}, set(), []
    for line in text.splitlines():
        line = _nfc(line).strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=2)
        link = _LINK_TS.search(parts[1]) if len(parts) > 1 else None
        if not link or parts[0] not in ("추가", "제외"):
            bad.append(line)
            continue
        ts = f"{link[1]}.{link[2]}"
        if parts[0] == "추가":
            add[ts] = parts[2] if len(parts) > 2 else ""
        else:
            skip.add(ts)
    return add, skip, bad


def is_instructor_post(m, instructor_ids):
    # thread_ts가 다르면 채널에도 공유된 댓글이다
    return m.get("user") in instructor_ids and m.get("thread_ts", m["ts"]) == m["ts"]


def submitters(replies, thread_ts, instructor_ids=(), free_form=False):
    return {r.get("user") for r in replies
            if r["ts"] != thread_ts and is_submission(r, free_form) and r.get("user") not in instructor_ids}


def find_assignments(messages, instructor_ids, replies_of=lambda m: [], add=None, skip=()):
    """강사 글 중 제출 파일명이 적혀 있거나 여러 수강생이 과제 파일을 낸 글. 최신순. add/skip이 우선한다.

    파일만 첨부한 글은 문제 배포일 수 있어, 수강생이 거기에 냈을 때만 과제로 본다.
    """
    add = add or {}
    found = []
    for m in messages:
        if m["ts"] in skip:
            continue
        if m["ts"] not in add and not is_instructor_post(m, instructor_ids):
            continue
        if m["ts"] not in add and is_team(m):
            continue
        free_name = free_form_name(m)
        if free_name:
            found.append(Assignment(m["ts"], add.get(m["ts"]) or free_name, to_time(m["ts"]), True))
            continue
        written, attached = posted_names(m)
        if m["ts"] not in add:
            every = written + attached
            written, attached = ([n for n in ns if not _ANSWER.search(n)] for ns in (written, attached))
            if every and not written and not attached:
                continue
        names = attached or written[:1]
        if not written and m["ts"] not in add:
            if m.get("reply_count", 0) < MIN_SUBMITTERS:
                continue
            if len(submitters(replies_of(m), m["ts"], instructor_ids)) < MIN_SUBMITTERS:
                continue
        name = add.get(m["ts"]) or (combined_name(names) if names else title_from_text(m.get("text")))
        found.append(Assignment(m["ts"], name, to_time(m["ts"])))
    return sorted(found, key=lambda a: a.posted, reverse=True)


def find_submission(replies, user_id, thread_ts, free_form=False):
    """user_id가 댓글에 낸 과제 중 가장 이른 시각. 없으면 None."""
    times = [float(r["ts"]) for r in replies
             if r["ts"] != thread_ts and r.get("user") == user_id and is_submission(r, free_form)]
    return to_time(min(times)) if times else None


def deadline_for(posted, exams):
    return min((e for e in exams if e > posted), default=None)


def _md(t):
    return f"{t.month}/{t.day}"


def _line(a, submitted, link, exams, now):
    name = html.escape(a.name, quote=False)
    due = deadline_for(a.posted, exams)
    if submitted:
        if due and submitted >= due:
            return f"⚠️ {name} · {_md(submitted)} 제출 (지각)"
        return f"✅ {name} · {_md(submitted)} 제출"
    go = f"<{link}|글 바로가기>"
    if due is None:
        return f"⏳ {name} · 미제출, 마감 미정 → {go}"
    when = f"마감 {_md(due)} {due:%H:%M}"
    if now >= due:
        return f"❌ {name} · 미제출, {when} 지남 → {go}"
    days = (due.date() - now.date()).days
    return f"⏳ {name} · 미제출, {when} ({f'D-{days}' if days else 'D-DAY'}) → {go}"


def split_past(rows, exams, now):
    """(아직 마감 전인 과제, 마감이 지난 과제)로 나눈다. 마감 미정은 앞쪽에 둔다."""
    current, past = [], []
    for r in rows:
        due = deadline_for(r[0].posted, exams)
        (past if due and due <= now else current).append(r)
    return current, past


def build_report(rows, exams, now, past=()):
    """rows: (Assignment, 제출 시각 또는 None, 글 링크) 목록. past는 목록 대신 개수만 알려준다."""
    if not rows and not past:
        return "채널에 과제 글이 없어요."
    done = sum(1 for r in rows if r[1])
    lines = [f"📋 *과제 현황* ({done}/{len(rows)} 제출)"] if rows else ["🎉 지금 해야 할 과제가 없어요."]
    lines += [_line(a, submitted, link, exams, now) for a, submitted, link in rows]
    if past:
        unsent = sum(1 for r in past if not r[1])
        note = f" (미제출 {unsent}개)" if unsent else ""
        lines.append(f"_마감 지난 과제 {len(past)}개{note} · `/과제 전체`_")
    return "\n".join(lines)
