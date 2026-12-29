/** 관리자가 마감일을 등록하고, 잘못 판단한 과제를 고치고, 채널을 점검하는 창 */
import { DefineFunction, Schema, SlackFunction } from "deno-slack-sdk/mod.ts";
import type { SlackAPIClient } from "deno-slack-sdk/types.ts";
import { ConfigError, readConfig } from "../lib/config.ts";
import {
  escape,
  findAssignments,
  formatDeadline,
  isInstructorPost,
  isTeam,
  nextSundayNight,
  parseLink,
  submitters,
  titleFromText,
} from "../lib/core.ts";
import { call, ChannelReader } from "../lib/slack.ts";
import {
  addDeadline,
  readDeadlines,
  readOverrides,
  removeDeadline,
  removeOverride,
  saveOverride,
} from "../lib/store.ts";
import {
  actions,
  type Block,
  button,
  errorText,
  modal,
  plain,
  section,
  sections,
} from "../lib/views.ts";

export const AdminFunction = DefineFunction({
  callback_id: "manage_homework",
  title: "과제 마감일 관리",
  source_file: "functions/admin.ts",
  input_parameters: {
    properties: { interactivity: { type: Schema.slack.types.interactivity } },
    required: ["interactivity"],
  },
  output_parameters: { properties: {}, required: [] },
});

const VIEW = "admin_view";
const DEADLINE_VIEW = "deadline_view";
const OVERRIDE_VIEW = "override_view";
const CHECK_VIEW = "check_view";
const ADD_DEADLINE = "add_deadline";
const REMOVE_DEADLINE = "remove_deadline";
const ADD_OVERRIDE = "add_override";
const REMOVE_OVERRIDE = "remove_override";
const CHECK = "check_channel";
/** 창 하나에 담을 수 있는 블록 수가 정해져 있어 최근 것만 보여준다 */
const MAX_LISTED = 40;

function requireAdmin(env: Record<string, string>, user: string) {
  const config = readConfig(env);
  if (!config.admins.has(user)) {
    throw new ConfigError("마감 일정은 봇 관리자만 바꿀 수 있어요.");
  }
  return config;
}

async function adminView(client: SlackAPIClient) {
  const [deadlines, overrides] = await Promise.all([
    readDeadlines(client),
    readOverrides(client),
  ]);
  const confirm = {
    title: plain("삭제할까요?"),
    text: plain("이 마감을 삭제하면 과제의 마감이 다시 계산돼요."),
    confirm: plain("삭제"),
    deny: plain("취소"),
  };
  return modal(VIEW, "과제 관리", [
    section("🗓️ *과제 마감 일정*"),
    ...(deadlines.length
      ? deadlines.slice(-MAX_LISTED).map((d) =>
        section(
          formatDeadline(d),
          button("삭제", REMOVE_DEADLINE, { value: String(d), confirm }),
        )
      )
      : [section("등록된 마감이 없어요.")]),
    actions(button("마감 추가", ADD_DEADLINE, { style: "primary" })),
    { type: "divider" },
    section("🔧 *직접 고친 과제*\n봇이 과제를 잘못 판단했을 때만 쓰세요."),
    ...overrides.slice(0, MAX_LISTED).map((o) =>
      section(
        `${o.action === "add" ? "넣음" : "뺌"}: ${escape(o.name || o.ts)}`,
        button("되돌리기", REMOVE_OVERRIDE, { value: o.ts }),
      )
    ),
    actions(
      button("과제 넣기/빼기", ADD_OVERRIDE),
      button("채널 점검", CHECK),
    ),
  ]);
}

const failed = (e: unknown) =>
  modal(VIEW, "과제 관리", [section(errorText(e))]);

async function refresh(client: SlackAPIClient, view_id: string) {
  const view = await adminView(client);
  await call(() => client.views.update({ view_id, view }));
}

const input = (
  block_id: string,
  label: string,
  element: Block,
  extra: Block = {},
): Block => ({
  type: "input",
  block_id,
  label: plain(label),
  element: { ...element, action_id: "value" },
  ...extra,
});

/** 봇이 찾은 과제와 제출자 수, 과제로 보지 않은 강사님 글을 보여준다 */
async function checkLines(
  client: SlackAPIClient,
  env: Record<string, string>,
): Promise<string[]> {
  const config = readConfig(env);
  const reader = new ChannelReader(client, config.channel, 6_000);
  const overrides = await readOverrides(client);
  const history = await reader.history();
  const parents = new Map(history.map((m) => [m.ts, m]));
  const found = await findAssignments(
    history,
    config.instructors,
    (m) => reader.replies(m),
    overrides,
  );
  const link = await reader.linker();
  const lines = await Promise.all(found.map(async (a) => {
    const replies = await reader.replies(parents.get(a.ts)!);
    const count = submitters(replies, a.ts, config.instructors).size;
    return `• <${link(a.ts)}|${escape(a.name)}> 제출자 ${count}명`;
  }));
  const known = new Set([
    ...found.map((a) => a.ts),
    ...overrides.map((o) => o.ts),
  ]);
  const others = history.filter((m) =>
    isInstructorPost(m, config.instructors) && !known.has(m.ts) && m.reply_count
  );
  return [
    `*채널 글 ${history.length}개 중 과제 ${found.length}개*`,
    ...lines,
    ...(others.length ? ["", "*과제로 보지 않은 강사님 글*"] : []),
    ...others.map((m) =>
      `• ${isTeam(m) ? "[팀 과제] " : ""}<${link(m.ts)}|${
        escape(titleFromText(m.text))
      }> 댓글 ${m.reply_count}개`
    ),
  ];
}

export default SlackFunction(AdminFunction, async ({ inputs, client, env }) => {
  const { interactivity_pointer, interactor } = inputs.interactivity;
  const opened = await client.views.open({
    interactivity_pointer,
    view: modal(VIEW, "과제 관리", [section("⏳ 불러오고 있어요…")]),
  });
  if (!opened.ok) return { error: `창을 열지 못했어요: ${opened.error}` };
  let view;
  try {
    requireAdmin(env, interactor.id);
    view = await adminView(client);
  } catch (e) {
    view = failed(e);
  }
  await call(() => client.views.update({ view_id: opened.view.id, view }));
  return { completed: false };
}).addBlockActionsHandler(
  [REMOVE_DEADLINE, REMOVE_OVERRIDE],
  async ({ action, body, client, env }) => {
    const view_id = body.view.id;
    try {
      requireAdmin(env, body.user.id);
      if (action.action_id === REMOVE_DEADLINE) {
        await removeDeadline(client, action.value);
      } else await removeOverride(client, action.value);
      await refresh(client, view_id);
    } catch (e) {
      await client.views.update({ view_id, view: failed(e) });
    }
  },
).addBlockActionsHandler(ADD_DEADLINE, async ({ body, client }) => {
  await call(() =>
    client.views.push({
      interactivity_pointer: body.interactivity.interactivity_pointer,
      view: modal(DEADLINE_VIEW, "마감 추가", [
        input("when", "마감 시각", {
          type: "datetimepicker",
          initial_date_time: nextSundayNight(Date.now() / 1000),
        }, {
          hint: plain(
            "시험 시각이 아니라 과제 마감 시각이에요. 지난 마감도 등록해야 이전 과제의 마감이 맞아요.",
          ),
        }),
      ], { submit: plain("추가"), notify_on_close: false }),
    })
  );
}).addBlockActionsHandler(ADD_OVERRIDE, async ({ body, client }) => {
  const option = (text: string, value: string) => ({
    text: plain(text),
    value,
  });
  const skip = option("과제에서 빼기", "skip");
  await call(() =>
    client.views.push({
      interactivity_pointer: body.interactivity.interactivity_pointer,
      view: modal(OVERRIDE_VIEW, "과제 넣기/빼기", [
        input("link", "슬랙 글 링크", { type: "plain_text_input" }, {
          hint: plain("과제 채널의 글에서 ⋮ → 링크 복사"),
        }),
        input("action", "어떻게 할까요?", {
          type: "radio_buttons",
          options: [skip, option("과제로 넣기", "add")],
          initial_option: skip,
        }),
        input("name", "과제 이름", {
          type: "plain_text_input",
          max_length: 100,
        }, {
          optional: true,
          hint: plain("비워두면 넣는 글의 이름은 봇이 정해요."),
        }),
      ], { submit: plain("저장"), notify_on_close: false }),
    })
  );
}).addBlockActionsHandler(CHECK, async ({ body, client, env }) => {
  const show = (lines: string[]) =>
    modal(CHECK_VIEW, "채널 점검", sections(lines), { notify_on_close: false });
  const pushed = await call(() =>
    client.views.push({
      interactivity_pointer: body.interactivity.interactivity_pointer,
      view: show(["⏳ 채널을 확인하고 있어요…"]),
    })
  );
  let lines: string[];
  try {
    requireAdmin(env, body.user.id);
    lines = await checkLines(client, env);
  } catch (e) {
    lines = [errorText(e)];
  }
  await call(() =>
    client.views.update({ view_id: pushed.view.id, view: show(lines) })
  );
}).addViewSubmissionHandler(
  DEADLINE_VIEW,
  async ({ body, view, client, env }) => {
    try {
      requireAdmin(env, body.user.id);
      const when = view.state.values.when.value.selected_date_time;
      await addDeadline(client, when);
      await refresh(client, body.view.root_view_id);
    } catch (e) {
      return { response_action: "errors", errors: { when: errorText(e) } };
    }
  },
).addViewSubmissionHandler(
  OVERRIDE_VIEW,
  async ({ body, view, client, env }) => {
    const errors = (link: string) => ({
      response_action: "errors",
      errors: { link },
    });
    try {
      const config = requireAdmin(env, body.user.id);
      const { link, action, name } = view.state.values;
      const post = parseLink(link.value.value);
      if (!post) return errors("슬랙 글 링크를 붙여넣어 주세요.");
      if (post.channel !== config.channel) {
        return errors("과제 채널의 글 링크가 아니에요.");
      }
      await saveOverride(client, {
        ts: post.ts,
        action: action.value.selected_option.value,
        name: name.value.value?.trim() ?? "",
      });
      await refresh(client, body.view.root_view_id);
    } catch (e) {
      return errors(errorText(e));
    }
  },
).addViewClosedHandler(VIEW, async ({ body, client }) => {
  await client.functions.completeSuccess({
    function_execution_id: body.function_data.execution_id,
    outputs: {},
  });
});
