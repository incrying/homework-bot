/** 슬랙에서 과제 채널을 읽는다. */
import type { SlackAPIClient } from "deno-slack-sdk/types.ts";
import type { Message } from "./core.ts";

// deno-lint-ignore no-explicit-any
type Response = { ok: boolean; error?: string; [key: string]: any };

export class SlackError extends Error {
  constructor(public code: string) {
    super(code);
  }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** 429 응답이면 기다려야 할 시간(ms), 아니면 null */
function retryAfter(e: unknown): number | null {
  const { status, headers } = e as { status?: number; headers?: Headers };
  if (status !== 429) return null;
  return (Number(headers?.get?.("retry-after")) || 1) * 1000;
}

export async function call(
  request: () => Promise<Response>,
  giveUpAt = 0,
): Promise<Response> {
  while (true) {
    let wait = 1000;
    try {
      const res = await request();
      if (res.ok) return res;
      if (res.error !== "ratelimited") {
        throw new SlackError(res.error ?? "unknown_error");
      }
    } catch (e) {
      const seconds = retryAfter(e);
      if (seconds === null) throw e;
      wait = seconds;
    }
    if (Date.now() + wait >= giveUpAt) throw new SlackError("ratelimited");
    await sleep(wait);
  }
}

/** 한꺼번에 최대 limit개까지만 실행한다 */
function limiter(limit: number) {
  let running = 0;
  const waiting: (() => void)[] = [];
  return async <T>(job: () => Promise<T>): Promise<T> => {
    if (running >= limit) await new Promise<void>((r) => waiting.push(r));
    else running++;
    try {
      return await job();
    } finally {
      const next = waiting.shift();
      if (next) next();
      else running--;
    }
  };
}

export class ChannelReader {
  #replies = new Map<string, Promise<Message[]>>();
  #limit = limiter(5);

  /** budgetMs 안에 요청 한도가 풀리지 않으면 포기한다 */
  constructor(
    private client: SlackAPIClient,
    readonly channel: string,
    budgetMs: number,
    private giveUpAt = Date.now() + budgetMs,
  ) {}

  async #pages(
    // deno-lint-ignore no-explicit-any
    method: (args: any) => Promise<Response>,
    args: Record<string, unknown>,
  ): Promise<Message[]> {
    const messages: Message[] = [];
    let cursor: string | undefined;
    do {
      const page = await call(
        () =>
          method({
            channel: this.channel,
            limit: 200,
            ...args,
            ...(cursor ? { cursor } : {}),
          }),
        this.giveUpAt,
      );
      messages.push(...page.messages);
      cursor = page.response_metadata?.next_cursor;
    } while (cursor);
    return messages;
  }

  /** oldest(초) 이후의 글만 읽는다 */
  history(oldest?: number): Promise<Message[]> {
    return this.#pages(
      (a) => this.client.conversations.history(a),
      oldest === undefined ? {} : { oldest: String(oldest), inclusive: true },
    );
  }

  replies(parent: Message): Promise<Message[]> {
    if (!parent.reply_count) return Promise.resolve([]);
    let found = this.#replies.get(parent.ts);
    if (!found) {
      found = this.#limit(() =>
        this.#pages((a) => this.client.conversations.replies(a), {
          ts: parent.ts,
        })
      );
      this.#replies.set(parent.ts, found);
    }
    return found;
  }

  async linker(): Promise<(ts: string) => string> {
    const { url } = await call(() => this.client.auth.test(), this.giveUpAt);
    return (ts) =>
      `${url.replace(/\/$/, "")}/archives/${this.channel}/p${
        ts.replace(".", "")
      }`;
  }
}
