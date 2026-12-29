import { DefineWorkflow, Schema } from "deno-slack-sdk/mod.ts";
import { StatusFunction } from "../functions/status.ts";

const StatusWorkflow = DefineWorkflow({
  callback_id: "status_workflow",
  title: "과제",
  description: "내 과제 제출 현황 보기",
  input_parameters: {
    properties: { interactivity: { type: Schema.slack.types.interactivity } },
    required: ["interactivity"],
  },
});

StatusWorkflow.addStep(StatusFunction, {
  interactivity: StatusWorkflow.inputs.interactivity,
});

export default StatusWorkflow;
