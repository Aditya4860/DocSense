export type DependencyState = "ok" | "unreachable" | "not_configured";

export interface Health {
  status: "ok";
  qdrant: DependencyState;
  llm: DependencyState;
  demo_mode: boolean;
}
