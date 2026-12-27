export type StatusTone = "cyan" | "cobalt" | "amber" | "neutral";

export interface StatusIndicatorProps {
  readonly tone: StatusTone;
  readonly label: string;
}

export function StatusIndicator({ tone, label }: StatusIndicatorProps) {
  return (
    <span className={`status-indicator status-indicator--${tone}`}>
      <span className="status-indicator__mark" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
