import { DefineDatastore, Schema } from "deno-slack-sdk/mod.ts";

/** 과제 마감 시각 */
export default DefineDatastore({
  name: "deadlines",
  primary_key: "id",
  attributes: {
    /** 마감 시각(유닉스 초)을 글자로 적은 값 */
    id: { type: Schema.types.string },
  },
});
