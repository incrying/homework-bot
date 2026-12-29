import type { Trigger } from "deno-slack-sdk/types.ts";
import { TriggerContextData, TriggerTypes } from "deno-slack-api/mod.ts";
import StatusWorkflow from "../workflows/status.ts";

const trigger: Trigger<typeof StatusWorkflow.definition> = {
  type: TriggerTypes.Shortcut,
  name: "과제",
  description: "내 과제 제출 현황 보기",
  workflow: `#/workflows/${StatusWorkflow.definition.callback_id}`,
  inputs: {
    interactivity: { value: TriggerContextData.Shortcut.interactivity },
  },
};

export default trigger;
