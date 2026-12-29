import { Manifest } from "deno-slack-sdk/mod.ts";
import Deadlines from "./datastores/deadlines.ts";
import Overrides from "./datastores/overrides.ts";
import AdminWorkflow from "./workflows/admin.ts";
import StatusWorkflow from "./workflows/status.ts";

export default Manifest({
  name: "homework-bot-hosted",
  description: "내 과제 제출 현황을 알려줘요",
  icon: "assets/icon.png",
  workflows: [StatusWorkflow, AdminWorkflow],
  outgoingDomains: [],
  datastores: [Deadlines, Overrides],
  botScopes: [
    "commands",
    "channels:history",
    "datastore:read",
    "datastore:write",
  ],
});
