"""과제 체크 슬랙봇. 실행: python bot.py / 설정 점검: python bot.py --check"""
import html
import logging
import os
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_sdk.errors import SlackApiError
from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler

from core import (KST, build_report, find_assignments, find_submission, is_instructor_post,
                  missing, parse_overrides, split_past, submitters, title_from_text)
from exams import ExamStore, parse_when
from hidden import HiddenStore

HERE = Path(__file__).resolve().parent
log = logging.getLogger("homework-bot")


@dataclass
class Config:
    bot_token: str
    app_token: str
    channel: str
    instructors: set
    admins: set


def load_config():
    load_dotenv(HERE / ".env", encoding="utf-8-sig")
    keys = ["SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "CHANNEL_ID", "INSTRUCTOR_IDS", "ADMIN_IDS"]
    values = [os.environ.get(k, "").strip() for k in keys]
    missing = [k for k, v in zip(keys, values) if not v]
    if missing:
        if (HERE / ".env.txt").exists():
            sys.exit("파일 이름이 .env.txt로 저장됐어요. .env로 바꿔주세요.")
        sys.exit(f".env 파일에 값이 없어요: {', '.join(missing)}")
    for key, value, prefix in zip(keys, values, ["xoxb-", "xapp-", "C"]):
        if not value.startswith(prefix) or value.count(prefix) > 1 and prefix != "C":
            sys.exit(f"{key} 값을 확인해 주세요. {prefix}로 시작하는 값이 한 번만 들어가야 해요.")
    ids = lambda s: {x.strip() for x in s.split(",") if x.strip()}
    return Config(*values[:3], ids(values[3]), ids(values[4]))


class SlackReader:
    """과제 채널을 읽는다. 바뀌지 않은 댓글 목록은 잠깐 재사용해 호출 한도를 아낀다."""

    CACHE_SECONDS = 300

    def __init__(self, client, channel, workspace_url):
        self.client, self.channel = client, channel
        self.workspace_url = workspace_url.rstrip("/")
        self._cache = {}
        self._lock = threading.Lock()

    @staticmethod
    def _pages(method, **kwargs):
        messages, cursor = [], None
        while True:
            page = method(limit=200, cursor=cursor, **kwargs)
            messages += page["messages"]
            cursor = (page.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                return messages

    def history(self):
        return self._pages(self.client.conversations_history, channel=self.channel)

    def replies(self, parent):
        if not parent.get("reply_count"):
            return []
        version = (parent["reply_count"], parent.get("latest_reply"))
        with self._lock:
            hit = self._cache.get(parent["ts"])
            if hit and hit[0] == version and time.monotonic() - hit[1] < self.CACHE_SECONDS:
                return hit[2]
            found = self._pages(self.client.conversations_replies, channel=self.channel, ts=parent["ts"])
            self._cache[parent["ts"]] = (version, time.monotonic(), found)
            return found

    def link(self, ts):
        return f"{self.workspace_url}/archives/{self.channel}/p{ts.replace('.', '')}"


def read_overrides(path):
    return parse_overrides(path.read_text(encoding="utf-8-sig") if path.exists() else "")


ERRORS = {
    "not_in_channel": "봇이 과제 채널에 없어요. 채널에서 `/invite`로 봇을 초대해 주세요.",
    "channel_not_found": "과제 채널을 찾을 수 없어요. 관리자가 채널 ID를 확인해야 해요.",
    "missing_scope": "봇 권한이 부족해요. 관리자가 앱 권한을 확인해야 해요.",
    "ratelimited": "요청이 몰렸어요. 잠시 후 다시 시도해 주세요.",
}


USAGE = """📖 *과제 체크봇 사용법*
• `/과제` 아직 마감 전인 과제 보기
• `/과제 전체` 마감 지난 과제까지 모두 보기
• `/과제 제외 1` 1번 과제를 내 목록에서 숨기기 (여러 개: `/과제 제외 1 3`)
• `/과제 제외목록` 숨긴 과제 보기
• `/과제 복구 1` 제외목록의 1번을 다시 보이기
• `/시험목록` 시험 일정 보기
• `/과제 사용법` 이 안내 다시 보기

*표시*  ✅ 제출  ⚠️ 지각 제출  ⏳ 아직 안 냄  ❌ 마감 지남

*알아두기*
• 봇의 답은 나에게만 보여요.
• 과제 글의 댓글에 `.ipynb`나 `.zip` 파일을 올리면 제출로 세요.
• 팀 과제는 파일을 올린 사람만 제출로 나와요. 팀원이 냈다면 `제외`로 숨기세요.
• 마감은 과제가 올라온 뒤 처음 오는 시험의 시작 시각이에요.
• 명령어는 댓글창 말고 채널이나 DM의 메시지 입력창에 쳐주세요."""

ADMIN_USAGE = """

*관리자용*
• `/시험등록 2027-01-08 09:00`
• `/시험삭제 2027-01-08`"""


class Handlers:
    """명령마다 답할 문장을 만든다."""

    def __init__(self, config, reader, exams, hidden, now=lambda: datetime.now(KST),
                 overrides=HERE / "overrides.txt"):
        self.overrides = overrides
        self.hidden = hidden
        # 사용자가 마지막으로 본 번호. 그사이 과제가 늘어도 엉뚱한 과제가 제외되지 않는다.
        self._shown = {}
        self.config, self.reader, self.exams, self.now = config, reader, exams, now

    def usage(self, user):
        return USAGE + (ADMIN_USAGE if user in self.config.admins else "")

    def status(self, user, text=""):
        action, *numbers = text.split() or [""]
        if action not in ("", "전체", "제외", "복구", "제외목록") or (action in ("", "전체", "제외목록") and numbers):
            return self.usage(user)
        try:
            if action in ("제외", "복구"):
                return self._toggle(user, action, numbers)
            exams = self.exams.all()
            add, skip, _ = read_overrides(self.overrides)
            history = self.reader.history()
            parents = {m["ts"]: m for m in history}
            rows = [(a, find_submission(self.reader.replies(parents[a.ts]), user, a.ts), self.reader.link(a.ts))
                    for a in find_assignments(history, self.config.instructors, self.reader.replies, add, skip)]
            hidden = self.hidden.get(user)
            if action == "제외목록":
                items = [a for a, submitted, _ in rows if not submitted and a.ts in hidden]
                self._shown[user, "복구"] = items
                if not items:
                    return "제외한 과제가 없어요."
                return "\n".join(["*제외한 과제*", *(f"[{n}] {html.escape(a.name, quote=False)}"
                                                 for n, a in enumerate(items, 1)), "_되돌리기: `/과제 복구 번호`_"])
            now = self.now()
            past = []
            if action != "전체":
                rows, past = split_past(rows, exams, now)
            self._shown[user, "제외"] = missing(rows, hidden)
            report = build_report(rows, exams, now, hidden, past)
            if self.hidden.first_visit(user):
                return f"👋 처음 오셨네요! 사용법을 먼저 알려드릴게요.\n\n{self.usage(user)}\n\n{report}"
            return report + "\n_사용법: `/과제 사용법`_"
        except SlackApiError as e:
            log.exception("슬랙 조회 실패")
            return "⚠️ 확인 실패: " + ERRORS.get(e.response["error"], "잠시 후 다시 시도해 주세요.")
        except Exception:
            log.exception("현황 조회 실패")
            return "⚠️ 확인 실패: 봇 관리자에게 알려주세요."

    def _toggle(self, user, action, numbers):
        view = "/과제" if action == "제외" else "/과제 제외목록"
        items = self._shown.get((user, action))
        if items is None:
            return f"먼저 `{view}`로 번호를 확인해 주세요."
        numbers = " ".join(numbers).replace(",", " ").split()
        if not numbers or not all(n.isdecimal() and 1 <= int(n) <= len(items) for n in numbers):
            return f"`{view}`에 나온 번호를 적어주세요. 예: `/과제 {action} 1`"
        picked = [items[i - 1] for i in sorted({int(n) for n in numbers})]
        self.hidden.change(user, [a.ts for a in picked], hide=action == "제외")
        names = ", ".join(html.escape(a.name, quote=False) for a in picked)
        if action == "제외":
            return f"내 목록에서 제외했어요: {names}\n되돌리려면 `/과제 제외목록`에서 번호를 확인하세요."
        return f"다시 목록에 넣었어요: {names}"

    def add_exam(self, user, text):
        return self._change(user, self._add, text, "/시험등록 2027-01-08 09:00")

    def remove_exam(self, user, text):
        return self._change(user, self._remove, text, "/시험삭제 2027-01-08")

    def _change(self, user, action, text, example):
        if user not in self.config.admins:
            return "시험 일정은 봇 관리자만 바꿀 수 있어요."
        try:
            return action(text)
        except ValueError as e:
            log.info("시험 명령 오류: %s", e)
            hint = str(e) if "여러 개" in str(e) else "형식을 확인해 주세요."
            return f"{hint} 예: `{example}`"
        except OSError:
            log.exception("시험 일정 저장 실패")
            return "⚠️ 시험 일정을 저장하지 못했어요."

    def _add(self, text):
        when = parse_when(text)
        label = f"{when.month}/{when.day} {when:%H:%M}"
        return f"시험을 등록했어요: {label}" if self.exams.add(when) else f"이미 등록된 시험이에요: {label}"

    def _remove(self, text):
        gone = self.exams.remove(text)
        return f"시험을 삭제했어요: {gone:%Y-%m-%d %H:%M}" if gone else "그 날짜에 등록된 시험이 없어요."

    def list_exams(self, _user, _text):
        try:
            exams = self.exams.all()
        except Exception:
            log.exception("시험 일정 읽기 실패")
            return "⚠️ 시험 일정을 읽지 못했어요."
        if not exams:
            return "등록된 시험이 없어요."
        return "\n".join(["🗓️ *등록된 시험*", *(f"• {e:%Y-%m-%d %H:%M}" for e in exams)])


def register(app, handlers):
    commands = {
        ("/과제", "/hw"): handlers.status,
        ("/시험등록", "/exam-add"): handlers.add_exam,
        ("/시험목록", "/exam-list"): handlers.list_exams,
        ("/시험삭제", "/exam-del"): handlers.remove_exam,
    }

    def listener(func):
        def run(ack, command, respond):
            ack()  # 슬랙은 3초 안에 응답을 받아야 한다
            respond(text=func(command["user_id"], command.get("text") or ""), response_type="ephemeral")
        return run

    for names, func in commands.items():
        for name in names:
            app.command(name)(listener(func))


def check(config, reader, overrides=HERE / "overrides.txt"):
    """슬랙 설정과 과제 판별 결과를 화면에 보여준다."""
    add, skip, bad = read_overrides(overrides)
    for line in bad:
        print(f"overrides.txt에서 읽을 수 없는 줄: {line}")
    try:
        history = reader.history()
        parents = {m["ts"]: m for m in history}
        found = find_assignments(history, config.instructors, reader.replies, add, skip)
        print(f"채널 글 {len(history)}개 중 과제 {len(found)}개를 찾았어요.")
        for a in found:
            people = submitters(reader.replies(parents[a.ts]), a.ts, config.instructors)
            print(f"- {a.posted:%m/%d} {a.name}: 제출자 {len(people)}명")
        for ts in set(add) - set(parents):
            print(f"overrides.txt에 추가한 글을 채널에서 못 찾았어요: {reader.link(ts)}")

        chosen = {a.ts for a in found}
        others = [m for m in history if is_instructor_post(m, config.instructors)
                  and m["ts"] not in chosen and m["ts"] not in skip and m.get("reply_count")]
        if others:
            print("\n과제로 보지 않은 강사님 글 (과제가 있으면 overrides.txt에 추가하세요):")
        for m in others:
            kinds = Counter()
            for r in reader.replies(m):
                if r["ts"] == m["ts"]:
                    continue
                for f in r.get("files") or []:
                    kinds[Path(f.get("name") or "").suffix.lower() or "기타 파일"] += 1
                if not r.get("files") and "http" in (r.get("text") or ""):
                    kinds["링크"] += 1
            detail = ", ".join(f"{k} {n}개" for k, n in kinds.most_common()) or "파일 없음"
            print(f"- {title_from_text(m.get('text'))} (댓글: {detail})\n  {reader.link(m['ts'])}")
        if any(m.get("reply_count") for m in history) and not any(
                r.get("files") for m in history for r in reader.replies(m)):
            print("댓글에서 파일을 하나도 못 찾았어요. 앱 권한에 files:read를 추가하고 다시 설치해 보세요.")
    except SlackApiError as e:
        sys.exit("실패: " + ERRORS.get(e.response["error"], e.response["error"]))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()
    app = App(token=config.bot_token)
    app.client.retry_handlers.append(RateLimitErrorRetryHandler(max_retry_count=2))
    reader = SlackReader(app.client, config.channel, app.client.auth_test()["url"])
    if "--check" in sys.argv:
        return check(config, reader)
    register(app, Handlers(config, reader, ExamStore(HERE / "exams.json"),
                           HiddenStore(HERE / "hidden.json")))
    SocketModeHandler(app, config.app_token).start()


if __name__ == "__main__":
    main()
