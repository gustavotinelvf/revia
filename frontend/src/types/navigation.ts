export type WorkspaceStage = "plan" | "optimize" | "analyze";

export interface StageDefinition {
  readonly id: WorkspaceStage;
  readonly label: string;
  readonly description: string;
}
