import type { Trigger } from "deno-slack-sdk/types.ts";
import { TriggerContextData, TriggerTypes } from "deno-slack-api/mod.ts";
import AdminWorkflow from "../workflows/admin.ts";

const trigger: Trigger<typeof AdminWorkflow.definition> = {
  type: TriggerTypes.Shortcut,
  name: "과제 관리",
  description: "과제 마감일 등록과 채널 점검 (관리자)",
  workflow: `#/workflows/${AdminWorkflow.definition.callback_id}`,
  inputs: {
    interactivity: { value: TriggerContextData.Shortcut.interactivity },
  },
};

export default trigger;
