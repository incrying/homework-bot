import { DefineDatastore, Schema } from "deno-slack-sdk/mod.ts";

/** 봇이 잘못 판단한 글을 관리자가 직접 넣거나 뺀 기록 */
export default DefineDatastore({
  name: "overrides",
  primary_key: "id",
  attributes: {
    /** 슬랙 글 번호(ts) */
    id: { type: Schema.types.string },
    action: { type: Schema.types.string },
    name: { type: Schema.types.string },
  },
});
