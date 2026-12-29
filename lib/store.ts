/** 슬랙 저장소에서 마감일과 직접 고친 과제를 읽고 쓴다. 사용자별 정보는 저장하지 않는다. */
import type { SlackAPIClient } from "deno-slack-sdk/types.ts";
import Deadlines from "../datastores/deadlines.ts";
import Overrides from "../datastores/overrides.ts";
import type { Override } from "./core.ts";
import { call } from "./slack.ts";

type Item = { id: string; action?: string; name?: string };

const RETRY_MS = 4000;

async function all(client: SlackAPIClient, datastore: string): Promise<Item[]> {
  const items: Item[] = [];
  let cursor: string | undefined;
  do {
    const page = await call(
      () =>
        client.apps.datastore.query({
          datastore,
          ...(cursor ? { cursor } : {}),
        }),
      Date.now() + RETRY_MS,
    );
    items.push(...page.items);
    cursor = page.response_metadata?.next_cursor;
  } while (cursor);
  return items;
}

const put = (client: SlackAPIClient, datastore: string, item: Item) =>
  call(
    () => client.apps.datastore.put({ datastore, item }),
    Date.now() + RETRY_MS,
  );

const remove = (client: SlackAPIClient, datastore: string, id: string) =>
  call(
    () => client.apps.datastore.delete({ datastore, id }),
    Date.now() + RETRY_MS,
  );

export const readDeadlines = async (client: SlackAPIClient) =>
  (await all(client, Deadlines.name)).map((i) => Number(i.id))
    .sort((a, b) => a - b);

export const addDeadline = (client: SlackAPIClient, seconds: number) =>
  put(client, Deadlines.name, { id: String(seconds) });

export const removeDeadline = (client: SlackAPIClient, id: string) =>
  remove(client, Deadlines.name, id);

export const readOverrides = async (
  client: SlackAPIClient,
): Promise<Override[]> =>
  (await all(client, Overrides.name)).map((i): Override => ({
    ts: i.id,
    action: i.action === "add" ? "add" : "skip",
    name: i.name ?? "",
  })).sort((a, b) => Number(b.ts) - Number(a.ts));

export const saveOverride = (client: SlackAPIClient, o: Override) =>
  put(client, Overrides.name, { id: o.ts, action: o.action, name: o.name });

export const removeOverride = (client: SlackAPIClient, ts: string) =>
  remove(client, Overrides.name, ts);
