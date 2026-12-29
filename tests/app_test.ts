/** 가짜 슬랙으로 창을 여는 것부터 버튼을 누르는 것까지 확인한다. */
import assert from "node:assert/strict";
import AdminHandler from "../functions/admin.ts";
import StatusHandler from "../functions/status.ts";

// deno-lint-ignore no-explicit-any
type Any = any;

const HOUR = 3600;
const now = Math.floor(Date.now() / 1000);
const PAST = now - 24 * HOUR, FUTURE = now + 72 * HOUR;
const OLD = `${now - 48 * HOUR}.000100`, NEW = `${now - 2 * HOUR}.000200`;
const env = { CHANNEL_ID: "C1", INSTRUCTOR_IDS: "UT", ADMIN_IDS: "UADMIN" };

function fakeSlack(over: Record<string, Any> = {}) {
  const stores: Record<string, Map<string, Any>> = {
    deadlines: new Map([PAST, FUTURE].map((d) => [String(d), {
      id: String(d),
    }])),
    overrides: new Map(),
  };
  const views: Any[] = [];
  const calls: string[] = [];
  const completed: Any[] = [];
  const submit = (user: string, root: string) => ({
    user,
    ts: `${Number(root) + 60}`,
    thread_ts: root,
    files: [{ name: "나.ipynb" }],
  });
  const show = (kind: string) => (a: Any) => {
    views.push({ kind, ...a });
    return Promise.resolve({ ok: true, view: { id: `V-${kind}` } });
  };
  const client = {
    views: { open: show("open"), update: show("update"), push: show("push") },
    auth: {
      test: () => Promise.resolve({ ok: true, url: "https://ws.slack.com/" }),
    },
    functions: {
      completeSuccess: (a: Any) => {
        completed.push(a);
        return Promise.resolve({ ok: true });
      },
    },
    conversations: {
      history: (a: Any) => {
        calls.push("history");
        const all = [
          { user: "UT", ts: NEW, text: "이름_새과제.ipynb", reply_count: 1 },
          { user: "UT", ts: OLD, text: "이름_옛과제.ipynb", reply_count: 1 },
        ];
        // 두 쪽으로 나눠 준다
        const page = all[a.cursor ? 1 : 0];
        return Promise.resolve({
          ok: true,
          messages: Number(page.ts) >= Number(a.oldest ?? 0) ? [page] : [],
          response_metadata: { next_cursor: a.cursor ? "" : "next" },
        });
      },
      replies: (a: Any) => {
        calls.push(`replies ${a.ts}`);
        return Promise.resolve({ ok: true, messages: [submit("UME", a.ts)] });
      },
      ...over,
    },
    apps: {
      datastore: {
        query: ({ datastore }: Any) =>
          Promise.resolve({ ok: true, items: [...stores[datastore].values()] }),
        put: ({ datastore, item }: Any) => {
          stores[datastore].set(item.id, item);
          return Promise.resolve({ ok: true });
        },
        delete: ({ datastore, id }: Any) => {
          stores[datastore].delete(id);
          return Promise.resolve({ ok: true });
        },
      },
    },
  };
  // SDK가 보내는 요청을 가로채 실제와 같은 형식으로 답한다
  globalThis.fetch = async (url, init) => {
    const method = String(url).split("/api/")[1];
    const args = Object.fromEntries(
      [...new URLSearchParams(String(init?.body))].map((
        [k, v],
      ) => [k, /^[{[]/.test(v) ? JSON.parse(v) : v]),
    );
    const handler = method.split(".").reduce((o: Any, k) => o[k], client);
    const result = await handler(args);
    return result instanceof Response ? result : Response.json(result);
  };
  return { stores, views, calls, completed };
}

const start = (handler: Any, _slack: Any, user: string, e = env) =>
  handler({
    token: "xoxb-test",
    env: e,
    inputs: {
      interactivity: { interactivity_pointer: "p", interactor: { id: user } },
    },
  });

const event = (user: string, more: Any = {}) => ({
  token: "xoxb-test",
  env,
  inputs: {},
  ...more,
  body: {
    user: { id: user },
    view: { id: "V1", root_view_id: "VROOT" },
    interactivity: { interactivity_pointer: "p2" },
    function_data: { execution_id: "Fx1" },
    ...more.body,
  },
});

const press = (
  handler: Any,
  _slack: Any,
  user: string,
  id: string,
  value = "",
) =>
  handler.blockActions(event(user, {
    action: { action_id: id, block_id: "b", value },
    body: { actions: [{ action_id: id, block_id: "b", value }] },
  }));

const submitView = (
  handler: Any,
  _slack: Any,
  user: string,
  id: string,
  values: Any,
) => {
  const view = { callback_id: id, state: { values }, root_view_id: "VROOT" };
  return handler.viewSubmission(
    event(user, { view, body: { type: "view_submission", view } }),
  );
};

const last = (slack: Any) => JSON.stringify(slack.views.at(-1).view);

Deno.test("마감 전 과제만, 누른 사람 기준으로 보여준다", async () => {
  const slack = fakeSlack();
  assert.deepEqual(await start(StatusHandler, slack, "UME"), {
    completed: false,
  });
  assert.deepEqual(slack.views.map((v) => v.kind), ["open", "update"]);
  assert.equal(slack.views[1].view_id, "V-open");
  assert.match(last(slack), /1\/1 제출/);
  assert.match(last(slack), /✅ 새과제/);
  assert.doesNotMatch(last(slack), /옛과제/);
  assert.deepEqual(slack.calls.filter((c) => c.startsWith("replies")), [
    `replies ${NEW}`,
  ]);
  await start(StatusHandler, slack, "U_OTHER");
  assert.match(last(slack), /0\/1 제출/);
  assert.match(last(slack), new RegExp(`C1/p${NEW.replace(".", "")}`));
});

Deno.test("버튼으로 지난 과제까지 본다", async () => {
  const slack = fakeSlack();
  await press(StatusHandler, slack, "U_OTHER", "show_all");
  assert.match(last(slack), /❌ 옛과제/);
  assert.match(last(slack), /⏳ 새과제/);
  assert.match(last(slack), /show_current/);
  await press(StatusHandler, slack, "U_OTHER", "show_usage");
  assert.equal(slack.views.at(-1).kind, "push");
});

Deno.test("사용자별 정보를 저장하지 않는다", async () => {
  const slack = fakeSlack();
  await start(StatusHandler, slack, "UME");
  await press(StatusHandler, slack, "UME", "show_all");
  assert.equal(slack.stores.deadlines.size, 2);
  assert.equal(slack.stores.overrides.size, 0);
});

Deno.test("읽지 못하면 미제출로 보이지 않는다", async () => {
  for (const error of ["not_in_channel", "ratelimited"]) {
    const slack = fakeSlack({
      history: () => Promise.resolve({ ok: false, error }),
    });
    await press(StatusHandler, slack, "UME", "show_current");
    assert.match(last(slack), /확인 실패/);
    assert.doesNotMatch(last(slack), /미제출/);
  }
  const slack = fakeSlack();
  await start(StatusHandler, slack, "UME", { ...env, CHANNEL_ID: "" });
  assert.match(last(slack), /CHANNEL_ID/);
});

Deno.test("관리자만 관리 창을 쓴다", async () => {
  const slack = fakeSlack();
  await start(AdminHandler, slack, "UME");
  assert.match(last(slack), /관리자만/);
  await press(AdminHandler, slack, "UME", "remove_deadline", String(FUTURE));
  assert.equal(slack.stores.deadlines.size, 2);
  const denied = await submitView(AdminHandler, slack, "UME", "deadline_view", {
    when: { value: { selected_date_time: 1 } },
  });
  assert.match(denied.errors.when, /관리자만/);
  assert.equal(slack.stores.deadlines.size, 2);
});

Deno.test("관리자가 마감을 추가하고 삭제한다", async () => {
  const slack = fakeSlack();
  await start(AdminHandler, slack, "UADMIN");
  assert.match(last(slack), /마감 추가/);
  await press(AdminHandler, slack, "UADMIN", "add_deadline");
  assert.match(last(slack), /datetimepicker/);
  const added = FUTURE + HOUR;
  assert.equal(
    await submitView(AdminHandler, slack, "UADMIN", "deadline_view", {
      when: { value: { selected_date_time: added } },
    }),
    undefined,
  );
  assert.ok(slack.stores.deadlines.has(String(added)));
  assert.equal(slack.views.at(-1).view_id, "VROOT");
  await press(AdminHandler, slack, "UADMIN", "remove_deadline", String(added));
  assert.ok(!slack.stores.deadlines.has(String(added)));
});

Deno.test("관리자가 과제를 빼면 모두의 목록에서 빠지고 되돌릴 수 있다", async () => {
  const slack = fakeSlack();
  const save = (link: string) =>
    submitView(AdminHandler, slack, "UADMIN", "override_view", {
      link: { value: { value: link } },
      action: { value: { selected_option: { value: "skip" } } },
      name: { value: { value: null } },
    });
  assert.ok((await save("엉뚱한 글")).errors.link);
  assert.match(
    (await save("https://ws.slack.com/archives/C9/p1766900000123456")).errors
      .link,
    /과제 채널/,
  );
  await save(`https://ws.slack.com/archives/C1/p${NEW.replace(".", "")}`);
  await start(StatusHandler, slack, "U_OTHER");
  assert.match(last(slack), /지금 해야 할 과제가 없어요/);
  await press(AdminHandler, slack, "UADMIN", "remove_override", NEW);
  await start(StatusHandler, slack, "U_OTHER");
  assert.match(last(slack), /새과제/);
});

Deno.test("채널 점검은 제출자 수만 보여준다", async () => {
  const slack = fakeSlack();
  await press(AdminHandler, slack, "UADMIN", "check_channel");
  assert.equal(slack.views.at(-1).view_id, "V-push");
  assert.match(last(slack), /과제 2개/);
  assert.match(last(slack), /제출자 1명/);
  assert.doesNotMatch(last(slack), /UME/);
});

Deno.test("창을 닫으면 실행을 마친다", async () => {
  for (
    const [handler, id] of [[StatusHandler, "status_view"], [
      AdminHandler,
      "admin_view",
    ]] as [Any, string][]
  ) {
    const slack = fakeSlack();
    const view = { callback_id: id };
    await handler.viewClosed(
      event("UME", { view, body: { type: "view_closed", view } }),
    );
    assert.equal(slack.completed[0].function_execution_id, "Fx1");
  }
});

Deno.test("요청 한도에 걸리면 기다렸다가 다시 한다", async () => {
  let tries = 0;
  const slack = fakeSlack({
    replies: ({ ts }: Any) => {
      if (++tries === 1) {
        return new Response("{}", {
          status: 429,
          headers: { "retry-after": "1" },
        });
      }
      return { ok: true, messages: [{ user: "UME", ts }] };
    },
  });
  await press(StatusHandler, slack, "UME", "show_current");
  assert.equal(tries, 2);
  assert.match(last(slack), /⏳ 새과제/);
});

Deno.test("기다릴 시간이 모자라면 바로 실패를 알린다", async () => {
  const slack = fakeSlack({
    history: () =>
      new Response("{}", { status: 429, headers: { "retry-after": "30" } }),
  });
  await press(StatusHandler, slack, "UME", "show_all");
  assert.match(last(slack), /요청이 몰렸어요/);
});
