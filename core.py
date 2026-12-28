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
_URL = re.compile(r"<https?://[^>]*>|https?://\S+")
_LINK_TS = re.compile(r"/p(\d{10})(\d{6})")
# 글에 파일명이 없어도 이만큼의 수강생이 댓글에 과제 파일을 올렸으면 과제로 본다
MIN_SUBMITTERS = 3

_DATE = re.compile(r"(?<!\d)20\d{2}[-.]?\d{2}[-.]?\d{2}(?!\d)")


@dataclass(frozen=True)
class Assignment:
    ts: str
    name: str
    posted: datetime


def _nfc(s):
    # 맥에서 올린 한글 파일명은 자모가 분리돼 있어 합쳐준다
    return unicodedata.normalize("NFC", s or "")


def to_time(ts):
    return datetime.fromtimestamp(float(ts), KST)


def submission_files(message):
    """메시지에 첨부된 .ipynb/.zip 파일명. 삭제된 파일은 뺀다."""
    return [_nfc(f.get("name")) for f in message.get("files") or []
            if f.get("mode") != "tombstone" and _nfc(f.get("name")).lower().endswith(EXTS)]


def clean_name(filename):
    stem = _DATE.sub("_", filename.rsplit(".", 1)[0])
    words = [w for w in re.split(r"[_\s]+", stem) if w and w not in NOISE]
    return " ".join(words) or filename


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


def submitters(replies, thread_ts, instructor_ids=()):
    return {r.get("user") for r in replies
            if r["ts"] != thread_ts and submission_files(r) and r.get("user") not in instructor_ids}


def find_assignments(messages, instructor_ids, replies_of=lambda m: [], add=None, skip=()):
    """강사 글 중 과제 파일명이 있거나 여러 수강생이 과제 파일을 낸 글. 최신순. add/skip이 우선한다."""
    add = add or {}
    found = []
    for m in messages:
        if m["ts"] in skip:
            continue
        if m["ts"] not in add and not is_instructor_post(m, instructor_ids):
            continue
        names = submission_files(m) or _FILENAME.findall(html.unescape(_nfc(m.get("text"))))
        if not names and m["ts"] not in add:
            if m.get("reply_count", 0) < MIN_SUBMITTERS:
                continue
            if len(submitters(replies_of(m), m["ts"], instructor_ids)) < MIN_SUBMITTERS:
                continue
        name = add.get(m["ts"]) or (clean_name(names[0]) if names else title_from_text(m.get("text")))
        found.append(Assignment(m["ts"], name, to_time(m["ts"])))
    return sorted(found, key=lambda a: a.posted, reverse=True)


def find_submission(replies, user_id, thread_ts):
    """user_id가 댓글에 올린 과제 파일 중 가장 이른 시각. 없으면 None."""
    times = [float(r["ts"]) for r in replies
             if r["ts"] != thread_ts and r.get("user") == user_id and submission_files(r)]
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


def missing(rows, hidden=()):
    """번호를 붙여 보여줄 미제출 과제. 본인이 제외한 과제는 뺀다."""
    return [a for a, submitted, _ in rows if not submitted and a.ts not in hidden]


def split_past(rows, exams, now):
    """(아직 마감 전인 과제, 마감이 지난 과제)로 나눈다. 마감 미정은 앞쪽에 둔다."""
    current, past = [], []
    for r in rows:
        due = deadline_for(r[0].posted, exams)
        (past if due and due <= now else current).append(r)
    return current, past


def build_report(rows, exams, now, hidden=(), past=()):
    """rows: (Assignment, 제출 시각 또는 None, 글 링크) 목록. 제외했더라도 제출했으면 보여준다.
    past는 목록 대신 개수만 알려준다."""
    if not rows and not past:
        return "채널에 과제 글이 없어요."
    numbers = {a.ts: n for n, a in enumerate(missing(rows, hidden), 1)}
    shown = [r for r in rows if r[1] or r[0].ts in numbers]
    done = len(shown) - len(numbers)
    lines = [f"📋 *과제 현황* ({done}/{len(shown)} 제출)"] if rows else ["🎉 지금 해야 할 과제가 없어요."]
    for a, submitted, link in shown:
        prefix = "" if submitted else f"[{numbers[a.ts]}] "
        lines.append(prefix + _line(a, submitted, link, exams, now))
    if numbers:
        lines.append("_팀원이 냈거나 해당 없는 과제는 `/과제 제외 번호`로 숨길 수 있어요._")
    if len(shown) < len(rows):
        lines.append(f"_제외한 과제 {len(rows) - len(shown)}개 · `/과제 제외목록`_")
    if past:
        unsent = len(missing(past, hidden))
        note = f" (미제출 {unsent}개)" if unsent else ""
        lines.append(f"_마감 지난 과제 {len(past)}개{note} · `/과제 전체`_")
    return "\n".join(lines)
