import assert from "node:assert/strict";
import {
  type Assignment,
  deadlineFor,
  findAssignments,
  findSubmission,
  formatDeadline,
  lastPassed,
  type Message,
  nextSundayNight,
  parseLink,
  reportLines,
} from "../lib/core.ts";

const T = "UT", ME = "UME";
const TEACHERS = new Set([T]);
/** 한국 시간을 초로 */
const at = (iso: string) => Date.parse(`${iso}:00+09:00`) / 1000;
const ts = (iso: string) => at(iso).toFixed(6);
const NOW = at("2026-12-28T09:30");
const DUE = at("2027-01-24T23:59");
const post = (text: string, more: Partial<Message> = {}): Message => ({
  user: T,
  ts: ts("2026-12-24T13:24"),
  text,
  ...more,
});
const file = (name: string, mode?: string) => ({ name, mode });
const none = () => Promise.resolve([]);
const names = async (...args: Parameters<typeof findAssignments>) =>
  (await findAssignments(...args)).map((a: Assignment) => a.name);
const thread = (users: string[], name = "a.ipynb") => (m: Message) =>
  Promise.resolve(users.map((user, i) => ({
    user,
    ts: (Number(m.ts) + i + 1).toFixed(6),
    thread_ts: m.ts,
    files: [file(name)],
  })));

Deno.test("파일명에서 과제 이름을 뽑는다", async () => {
  const cases: [Partial<Message>, string][] = [
    [
      { files: [file("CH09_과제_보스턴주택가격선형회귀_문제.ipynb")] },
      "CH09 보스턴주택가격선형회귀",
    ],
    [
      { text: "이름_20261214_시계열분석_자유주제.ipynb" },
      "시계열분석 자유주제",
    ],
    [{ text: "제출: `이름_2026-12-14_회귀.ipynb`".normalize("NFD") }, "회귀"],
    [{ files: [file("회귀 (1).ipynb")] }, "회귀"],
    [
      {
        files: [
          file("ml_CH02_과제A.ipynb"),
          file("ml_CH02_과제B.ipynb"),
          file("data.zip"),
        ],
      },
      "ml CH02 과제A / 과제B",
    ],
    [{ text: "a&amp;b.zip" }, "a&b"],
  ];
  for (const [more, expected] of cases) {
    assert.deepEqual(await names([post("", more)], TEACHERS, none), [expected]);
  }
});

Deno.test("팀 과제, 정답 글, 수강생 글, 공유된 댓글은 과제가 아니다", async () => {
  for (
    const m of [
      post("공통A_팀원이름.zip"),
      post("", { files: [file("CH02_정답.ipynb")] }),
      post("이름_회귀.ipynb", { user: "U2" }),
      post("이름_회귀.ipynb", { thread_ts: "1.0" }),
      post("그냥 공지"),
    ]
  ) assert.deepEqual(await names([m], TEACHERS, none), []);
  const mixed = post("", {
    files: [file("CH03_회귀_문제.ipynb"), file("CH02_분류_정답.ipynb")],
  });
  assert.deepEqual(await names([mixed], TEACHERS, none), ["CH03 회귀"]);
  const solo = post("팀원과 상의해도 됩니다. 이름_회귀.zip");
  assert.deepEqual(await names([solo], TEACHERS, none), ["회귀"]);
});

Deno.test("파일명이 없어도 수강생 3명이 내면 과제다", async () => {
  const music = post("<https://x/readme.md>\n• 인기 있는 음악은 짧을까?\n둘", {
    reply_count: 9,
  });
  assert.deepEqual(
    await names([music], TEACHERS, thread(["A", "B", "C"])),
    ["인기 있는 음악은 짧을까?"],
  );
  for (
    const replies of [
      thread(["A", "A", "A", "B"]),
      thread(["A", "B", T]),
      thread(["A", "B", "C"], "질문.png"),
    ]
  ) assert.deepEqual(await names([music], TEACHERS, replies), []);
});

Deno.test("관리자가 넣고 뺀 글이 규칙보다 우선한다", async () => {
  const a = post("이름_회귀.ipynb");
  const b = post("공지", { ts: ts("2026-12-25T09:00"), user: "U2" });
  assert.deepEqual(
    await names([a, b], TEACHERS, none, [
      { ts: a.ts, action: "skip", name: "" },
      { ts: b.ts, action: "add", name: "음악 분석" },
    ]),
    ["음악 분석"],
  );
});

Deno.test("본인이 가장 먼저 낸 파일의 시각을 찾는다", () => {
  const r = (t: string, more: Partial<Message>): Message => ({
    user: ME,
    ts: t,
    thread_ts: "100.0",
    ...more,
  });
  const found = (...rs: Message[]) => findSubmission(rs, ME, "100.0");
  assert.equal(
    found(
      r("105.0", { files: [file("b.ipynb")] }),
      r("103.0", { files: [file("A.IPYNB")] }),
    ),
    103,
  );
  assert.equal(found(r("101.0", { files: [file("캡처.png")] })), null);
  assert.equal(
    found(r("101.0", { user: "U2", files: [file("a.ipynb")] })),
    null,
  );
  assert.equal(
    found(r("101.0", { files: [file("a.ipynb", "tombstone")] })),
    null,
  );
  assert.equal(found(r("100.0", { files: [file("a.ipynb")] })), null);
});

Deno.test("마감과 제출 상태를 표시한다", () => {
  const show = (submitted: number | null, now = NOW, deadlines = [DUE]) =>
    reportLines(
      [{
        assignment: { ts: ts("2026-12-24T13:24"), name: "a<b" },
        submitted,
        link: "https://x/p",
      }],
      deadlines,
      now,
    ).join("\n");
  assert.match(show(null), /0\/1 제출/);
  assert.match(show(null), /⏳ a&lt;b · 미제출, 마감 1\/24 23:59 \(D-27\)/);
  assert.match(show(null, DUE - 60), /D-DAY/);
  assert.match(show(null, DUE), /❌/);
  assert.match(show(null, NOW, []), /마감 미정/);
  assert.match(show(DUE - 60), /✅ .*1\/24 제출$/);
  assert.match(show(DUE), /⚠️ .*지각/);
});

Deno.test("과제가 올라온 뒤 처음 오는 마감을 쓴다", () => {
  const all = [at("2026-12-06T23:59"), DUE, at("2027-03-07T23:59")];
  assert.equal(deadlineFor(at("2027-01-18T10:00"), all), DUE);
  assert.equal(deadlineFor(at("2027-01-25T10:00"), all), all[2]);
  assert.equal(deadlineFor(at("2027-05-01T10:00"), all), undefined);
  assert.equal(lastPassed(all, NOW), all[0]);
  assert.equal(lastPassed([DUE], NOW), undefined);
});

Deno.test("마감 기본값은 다가오는 일요일 23:59", () => {
  const next = (iso: string) => formatDeadline(nextSundayNight(at(iso)));
  assert.equal(next("2027-01-20T18:10"), "2027년 1/24 (일) 23:59");
  assert.equal(next("2027-01-24T09:00"), "2027년 1/24 (일) 23:59");
  assert.equal(next("2027-01-24T23:59"), "2027년 1/31 (일) 23:59");
  assert.equal(next("2027-04-16T00:10"), "2027년 4/18 (일) 23:59");
});

Deno.test("슬랙 글 링크를 읽는다", () => {
  assert.deepEqual(
    parseLink(
      "https://ws.slack.com/archives/C1/p1766900000123456?thread_ts=1.2",
    ),
    { channel: "C1", ts: "1766900000.123456" },
  );
  assert.equal(parseLink("https://example.com"), null);
});
