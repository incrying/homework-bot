import { DefineWorkflow, Schema } from "deno-slack-sdk/mod.ts";
import { AdminFunction } from "../functions/admin.ts";

const AdminWorkflow = DefineWorkflow({
  callback_id: "admin_workflow",
  title: "과제 관리",
  description: "과제 마감일 등록과 채널 점검 (관리자)",
  input_parameters: {
    properties: { interactivity: { type: Schema.slack.types.interactivity } },
    required: ["interactivity"],
  },
});

AdminWorkflow.addStep(AdminFunction, {
  interactivity: AdminWorkflow.inputs.interactivity,
});

export default AdminWorkflow;
