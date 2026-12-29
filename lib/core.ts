/** 과제 글과 제출을 판별하는 규칙. 슬랙에 접속하지 않으므로 따로 테스트할 수 있다. */

export type SlackFile = { name?: string; mode?: string };
export type Message = {
  ts: string;
  user?: string;
  text?: string;
  thread_ts?: string;
  reply_count?: number;
  files?: SlackFile[];
};
export type Assignment = { ts: string; name: string };
/** 관리자가 직접 넣거나 뺀 글. ts가 열쇠 */
export type Override = { ts: string; action: "add" | "skip"; name: string };
export type RepliesOf = (m: Message) => Promise<Message[]>;
/** submitted는 제출 시각(초). 안 냈으면 null */
export type Row = {
  assignment: Assignment;
  submitted: number | null;
  link: string;
};

/** 글에 파일명이 없어도 이만큼의 수강생이 과제 파일을 올렸으면 과제로 본다 */
export const MIN_SUBMITTERS = 3;

const KST = 9 * 3600;
const DAY = 86400;
const WEEKDAYS = "일월화수목금토";
/** 과제 이름에서 뺄 단어 */
const NOISE = new Set(["이름", "팀원이름", "과제", "문제"]);
const FILENAME = /[^\s`*<>|/]+\.(?:ipynb|zip)(?![A-Za-z0-9])/gi;
const SUBMISSION = /\.(?:ipynb|zip)$/i;
const URL_TEXT = /<https?:\/\/[^>]*>|https?:\/\/\S+/g;
/** 파일명에 이런 말이 있으면 팀 과제로 보고 추적하지 않는다 */
const TEAM = /팀원|팀명|팀이름/;
/** 강사가 올린 정답 파일. 이것만 있는 글은 과제가 아니다 */
const ANSWER = /정답|해설|solution/i;
/** 내려받을 때 붙는 (1), 이름 자리 */
const JUNK = /\s*\(\d+\)$|-(?:팀원)?이름/g;
const DATE = /(?<!\d)20\d{2}[-.]?\d{2}[-.]?\d{2}(?!\d)/g;

/** 맥에서 올린 한글 파일명은 자모가 분리돼 있어 합쳐준다 */
const nfc = (s?: string) => (s ?? "").normalize("NFC");

/** 슬랙은 글 속의 & < > 만 바꿔서 보낸다 */
const unescape = (s: string) =>
  s.replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");

export const escape = (s: string) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

// ---------- 시각 (모두 초 단위, 한국 시간으로 표시) ----------

function kst(seconds: number) {
  const d = new Date((seconds + KST) * 1000);
  const two = (n: number) => String(n).padStart(2, "0");
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    weekday: d.getUTCDay(),
    clock: `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`,
    dayNumber: Math.floor((seconds + KST) / DAY),
  };
}

const monthDay = (seconds: number) => {
  const t = kst(seconds);
  return `${t.month}/${t.day}`;
};

export function formatDeadline(seconds: number): string {
  const t = kst(seconds);
  return `${t.year}년 ${t.month}/${t.day} (${WEEKDAYS[t.weekday]}) ${t.clock}`;
}

/** 이번 주 일요일 23:59. 이미 지났으면 다음 주. 마감 등록 창의 기본값 */
export function nextSundayNight(now: number): number {
  const { weekday, dayNumber } = kst(now);
  const sunday = dayNumber + (7 - weekday) % 7;
  const night = (day: number) => (day + 1) * DAY - KST - 60;
  return night(sunday) > now ? night(sunday) : night(sunday + 7);
}

export function deadlineFor(
  posted: number,
  deadlines: number[],
): number | undefined {
  const after = deadlines.filter((d) => d > posted);
  return after.length ? Math.min(...after) : undefined;
}

/** 가장 최근에 지난 마감. 이 시각 이후에 올라온 과제만 아직 마감 전이다 */
export function lastPassed(
  deadlines: number[],
  now: number,
): number | undefined {
  const passed = deadlines.filter((d) => d <= now);
  return passed.length ? Math.max(...passed) : undefined;
}

// ---------- 과제 이름 ----------

function words(filename: string): string[] {
  const stem = filename.replace(/\.[^.]*$/, "").replace(JUNK, "")
    .replace(DATE, "_");
  return stem.split(/[_\s]+/).filter((w) => w && !NOISE.has(w));
}

const cleanName = (filename: string) => words(filename).join(" ") || filename;

/** 문제 파일이 여러 개면 이름을 함께 적는다. 데이터 zip은 노트북이 있으면 뺀다 */
export function combinedName(filenames: string[]): string {
  const notebooks = filenames.filter((n) => /\.ipynb$/i.test(n));
  const books = notebooks.length ? notebooks : filenames.slice(0, 1);
  const first = words(books[0]);
  const parts = [cleanName(books[0])];
  for (const book of books.slice(1)) {
    const mine = words(book);
    let same = 0;
    while (
      same < Math.min(first.length, mine.length) && first[same] === mine[same]
    ) same++;
    const part = mine.slice(same).join(" ");
    if (part && !parts.includes(part)) parts.push(part);
  }
  return parts.join(" / ");
}

/** 파일명이 없는 글은 링크를 뺀 첫 줄을 이름으로 쓴다 */
export function titleFromText(text?: string): string {
  for (const raw of nfc(text).replace(URL_TEXT, " ").split("\n")) {
    const line = [
      ...unescape(raw).replace(/^[\s•◦*_~`>-]+|[\s•◦*_~`>-]+$/g, ""),
    ];
    if (line.length) {
      return line.length <= 30
        ? line.join("")
        : line.slice(0, 30).join("") + "…";
    }
  }
  return "제목 없는 과제";
}

// ---------- 과제와 제출 판별 ----------

/** 첨부된 .ipynb/.zip 파일명. 삭제된 파일은 뺀다 */
export function submissionFiles(m: Message): string[] {
  return (m.files ?? []).filter((f) => f.mode !== "tombstone")
    .map((f) => nfc(f.name)).filter((n) => SUBMISSION.test(n));
}

const writtenNames = (m: Message) =>
  unescape(nfc(m.text)).match(FILENAME) ?? [];

export const isTeam = (m: Message) =>
  [...writtenNames(m), ...submissionFiles(m)].some((n) => TEAM.test(n));

/** thread_ts가 다르면 채널에도 공유된 댓글이다 */
export const isInstructorPost = (m: Message, instructors: Set<string>) =>
  instructors.has(m.user ?? "") && (m.thread_ts ?? m.ts) === m.ts;

export function submitters(
  replies: Message[],
  root: string,
  instructors: Set<string>,
): Set<string> {
  return new Set(
    replies.filter((r) =>
      r.ts !== root && r.user && !instructors.has(r.user) &&
      submissionFiles(r).length
    ).map((r) => r.user!),
  );
}

/** 강사 글 중 과제 파일명이 있거나 여러 수강생이 과제 파일을 낸 글. 최신순. overrides가 우선한다 */
export async function findAssignments(
  messages: Message[],
  instructors: Set<string>,
  repliesOf: RepliesOf,
  overrides: Override[] = [],
): Promise<Assignment[]> {
  const manual = new Map(overrides.map((o) => [o.ts, o]));
  const judge = async (m: Message): Promise<Assignment | null> => {
    const chosen = manual.get(m.ts);
    if (chosen?.action === "skip") return null;
    const written = writtenNames(m), attached = submissionFiles(m);
    const nameOf = (w: string[], a: string[]) =>
      a.length
        ? combinedName(a)
        : w.length
        ? combinedName(w.slice(0, 1))
        : titleFromText(m.text);
    if (chosen) {
      return { ts: m.ts, name: chosen.name || nameOf(written, attached) };
    }
    if (!isInstructorPost(m, instructors) || isTeam(m)) return null;
    const isProblem = (n: string) => !ANSWER.test(n);
    const w = written.filter(isProblem), a = attached.filter(isProblem);
    if (!w.length && !a.length) {
      if (written.length || attached.length) return null; // 정답 글
      if ((m.reply_count ?? 0) < MIN_SUBMITTERS) return null;
      const people = submitters(await repliesOf(m), m.ts, instructors);
      if (people.size < MIN_SUBMITTERS) return null;
    }
    return { ts: m.ts, name: nameOf(w, a) };
  };
  const found = await Promise.all(messages.map(judge));
  return found.filter((a) => a !== null)
    .sort((a, b) => Number(b.ts) - Number(a.ts));
}

/** user가 댓글에 올린 과제 파일 중 가장 이른 시각. 없으면 null */
export function findSubmission(
  replies: Message[],
  user: string,
  root: string,
): number | null {
  const times = replies.filter((r) =>
    r.ts !== root && r.user === user && submissionFiles(r).length
  ).map((r) => Number(r.ts));
  return times.length ? Math.min(...times) : null;
}

/** 슬랙 글 링크에서 채널과 글 번호를 꺼낸다 */
export function parseLink(
  link: string,
): { channel: string; ts: string } | null {
  const m = link.trim().match(/\/archives\/([A-Z0-9]+)\/p(\d{10})(\d{6})/);
  return m && { channel: m[1], ts: `${m[2]}.${m[3]}` };
}

// ---------- 화면에 보여줄 줄 ----------

function line(row: Row, deadlines: number[], now: number): string {
  const name = escape(row.assignment.name);
  const due = deadlineFor(Number(row.assignment.ts), deadlines);
  if (row.submitted !== null) {
    const when = `${monthDay(row.submitted)} 제출`;
    return due !== undefined && row.submitted >= due
      ? `⚠️ ${name} · ${when} (지각)`
      : `✅ ${name} · ${when}`;
  }
  const go = `<${row.link}|글 바로가기>`;
  if (due === undefined) return `⏳ ${name} · 미제출, 마감 미정 → ${go}`;
  const when = `마감 ${monthDay(due)} ${kst(due).clock}`;
  if (now >= due) return `❌ ${name} · 미제출, ${when} 지남 → ${go}`;
  const days = kst(due).dayNumber - kst(now).dayNumber;
  return `⏳ ${name} · 미제출, ${when} (${
    days ? `D-${days}` : "D-DAY"
  }) → ${go}`;
}

export function reportLines(
  rows: Row[],
  deadlines: number[],
  now: number,
): string[] {
  const done = rows.filter((r) => r.submitted !== null).length;
  return [
    `📋 *과제 현황* (${done}/${rows.length} 제출)`,
    ...rows.map((r) => line(r, deadlines, now)),
  ];
}
