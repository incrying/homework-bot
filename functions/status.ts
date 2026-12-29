/** 내 과제 현황을 나만 보이는 팝업창으로 보여준다. */
import { DefineFunction, Schema, SlackFunction } from "deno-slack-sdk/mod.ts";
import type { SlackAPIClient } from "deno-slack-sdk/types.ts";
import { readConfig } from "../lib/config.ts";
import {
  findAssignments,
  findSubmission,
  lastPassed,
  reportLines,
} from "../lib/core.ts";
import { call, ChannelReader } from "../lib/slack.ts";
import { readDeadlines, readOverrides } from "../lib/store.ts";
import {
  actions,
  button,
  errorText,
  modal,
  section,
  sections,
} from "../lib/views.ts";

export const StatusFunction = DefineFunction({
  callback_id: "show_status",
  title: "내 과제 현황 보기",
  source_file: "functions/status.ts",
  input_parameters: {
    properties: { interactivity: { type: Schema.slack.types.interactivity } },
    required: ["interactivity"],
  },
  output_parameters: { properties: {}, required: [] },
});

const VIEW = "status_view";
const USAGE_VIEW = "usage_view";
const SHOW_ALL = "show_all";
const SHOW_CURRENT = "show_current";
const SHOW_USAGE = "show_usage";

const USAGE = [
  "*표시*  ✅ 제출  ⚠️ 지각 제출  ⏳ 아직 안 냄  ❌ 마감 지남",
  "",
  "*알아두기*",
  "• 이 창은 나에게만 보여요.",
  "• 과제 글의 댓글에 `.ipynb`나 `.zip` 파일을 올리면 제출로 세요.",
  "• 팀 과제는 목록에 나오지 않아요.",
  "• 과제가 아닌 글이 과제로 표시될 수도 있어요. 그럴 땐 봇 제작자에게 알려주세요.",
  "• 마감은 재평가가 있는 주의 일요일 23:59까지예요. 과제가 올라온 뒤 처음 오는 마감이 적용돼요.",
].join("\n");

const loading = () =>
  modal(VIEW, "과제 현황", [section("⏳ 과제를 확인하고 있어요…")]);

async function statusView(
  client: SlackAPIClient,
  env: Record<string, string>,
  user: string,
  everything: boolean,
  budgetMs: number,
) {
  try {
    const config = readConfig(env);
    const now = Date.now() / 1000;
    const reader = new ChannelReader(client, config.channel, budgetMs);
    const [deadlines, overrides] = await Promise.all([
      readDeadlines(client),
      readOverrides(client),
    ]);
    const passed = lastPassed(deadlines, now);
    const history = await reader.history(everything ? undefined : passed);
    const parents = new Map(history.map((m) => [m.ts, m]));
    const found = await findAssignments(
      history,
      config.instructors,
      (m) => reader.replies(m),
      overrides,
    );
    const link = found.length ? await reader.linker() : () => "";
    const rows = await Promise.all(found.map(async (assignment) => ({
      assignment,
      submitted: findSubmission(
        await reader.replies(parents.get(assignment.ts)!),
        user,
        assignment.ts,
      ),
      link: link(assignment.ts),
    })));
    const lines = rows.length ? reportLines(rows, deadlines, now) : [
      everything || passed === undefined
        ? "채널에 과제 글이 없어요."
        : "🎉 지금 해야 할 과제가 없어요.",
    ];
    const toggle = everything
      ? [button("마감 전 과제만 보기", SHOW_CURRENT)]
      : passed === undefined
      ? []
      : [button("마감 지난 과제까지 보기", SHOW_ALL)];
    return modal(VIEW, "과제 현황", [
      ...sections(lines),
      actions(...toggle, button("사용법", SHOW_USAGE)),
    ]);
  } catch (e) {
    return modal(VIEW, "과제 현황", [
      section(errorText(e)),
      actions(button("다시 시도", everything ? SHOW_ALL : SHOW_CURRENT)),
    ]);
  }
}

export default SlackFunction(
  StatusFunction,
  async ({ inputs, client, env }) => {
    const { interactivity_pointer, interactor } = inputs.interactivity;
    // 창을 여는 권한은 몇 초면 사라지므로 먼저 열고 내용을 채운다
    const opened = await client.views.open({
      interactivity_pointer,
      view: loading(),
    });
    if (!opened.ok) return { error: `창을 열지 못했어요: ${opened.error}` };
    const view = await statusView(client, env, interactor.id, false, 40_000);
    await call(() => client.views.update({ view_id: opened.view.id, view }));
    return { completed: false }; // 창의 버튼이 계속 동작하도록 열어둔다
  },
).addBlockActionsHandler(
  [SHOW_ALL, SHOW_CURRENT],
  async ({ action, body, client, env }) => {
    const view_id = body.view.id;
    await call(() => client.views.update({ view_id, view: loading() }));
    const view = await statusView(
      client,
      env,
      body.user.id,
      action.action_id === SHOW_ALL,
      6_000, // 버튼 처리는 10초 안에 끝나야 한다
    );
    await call(() => client.views.update({ view_id, view }));
  },
).addBlockActionsHandler(SHOW_USAGE, async ({ body, client }) => {
  await call(() =>
    client.views.push({
      interactivity_pointer: body.interactivity.interactivity_pointer,
      view: modal(USAGE_VIEW, "사용법", [section(USAGE)], {
        notify_on_close: false,
      }),
    })
  );
}).addViewClosedHandler(VIEW, async ({ body, client }) => {
  await client.functions.completeSuccess({
    function_execution_id: body.function_data.execution_id,
    outputs: {},
  });
});
