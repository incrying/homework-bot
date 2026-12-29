/** 팝업창을 만드는 공통 함수 */
import { ConfigError } from "./config.ts";
import { SlackError } from "./slack.ts";

// deno-lint-ignore no-explicit-any
export type Block = Record<string, any>;

const MAX_BLOCKS = 100;
const MAX_TEXT = 2900;

export const plain = (text: string) => ({ type: "plain_text", text });

export const section = (text: string, accessory?: Block): Block => ({
  type: "section",
  text: { type: "mrkdwn", text },
  ...(accessory ? { accessory } : {}),
});

export const button = (
  text: string,
  action_id: string,
  extra: Block = {},
): Block => ({ type: "button", text: plain(text), action_id, ...extra });

export const actions = (...elements: Block[]): Block => ({
  type: "actions",
  elements,
});

export function modal(
  callback_id: string,
  title: string,
  blocks: Block[],
  extra: Block = {},
) {
  return {
    type: "modal",
    callback_id,
    title: plain(title),
    close: plain("닫기"),
    notify_on_close: true,
    blocks: blocks.slice(0, MAX_BLOCKS),
    ...extra,
  };
}

/** 한 블록의 글자 수 제한을 넘지 않게 줄을 나눠 담는다 */
export function sections(lines: string[]): Block[] {
  const chunks: string[] = [];
  for (const line of lines) {
    const last = chunks.length - 1;
    if (last >= 0 && chunks[last].length + line.length + 1 <= MAX_TEXT) {
      chunks[last] += "\n" + line;
    } else chunks.push(line);
  }
  return chunks.map((c) => section(c));
}

const ERRORS: Record<string, string> = {
  not_in_channel:
    "봇이 과제 채널에 없어요. 채널에서 `/invite`로 봇을 초대해 주세요.",
  channel_not_found:
    "과제 채널을 찾을 수 없어요. 관리자가 채널 ID를 확인해야 해요.",
  missing_scope: "봇 권한이 부족해요. 관리자가 앱 권한을 확인해야 해요.",
  ratelimited: "요청이 몰렸어요. 잠시 후 다시 시도해 주세요.",
};

export function errorText(e: unknown): string {
  console.error(e);
  if (e instanceof ConfigError) return `⚠️ ${e.message}`;
  const reason = e instanceof SlackError
    ? ERRORS[e.code] ?? "잠시 후 다시 시도해 주세요."
    : "봇 관리자에게 알려주세요.";
  return `⚠️ 확인 실패: ${reason}`;
}
