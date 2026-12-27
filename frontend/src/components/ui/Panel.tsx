import type { ReactNode } from "react";

export interface PanelProps {
  readonly title: string;
  readonly caption?: string;
  readonly headerRight?: ReactNode;
  readonly stretch?: boolean;
  readonly children: ReactNode;
}

export function Panel({
  title,
  caption,
  headerRight,
  stretch = false,
  children,
}: PanelProps) {
  return (
    <section className={stretch ? "panel panel--stretch" : "panel"}>
      <header className="panel__header">
        <div>
          <h2 className="panel__title">{title}</h2>
          {caption ? <p className="panel__caption">{caption}</p> : null}
        </div>
        {headerRight ? <div>{headerRight}</div> : null}
      </header>
      {children}
    </section>
  );
}
