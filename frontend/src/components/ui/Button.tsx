import type { ButtonHTMLAttributes, ReactNode } from "react";

export type ButtonVariant = "primary" | "secondary";
export type ButtonSize = "default" | "compact";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  readonly variant?: ButtonVariant;
  readonly size?: ButtonSize;
  readonly children: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "default",
  type = "button",
  className,
  children,
  ...rest
}: ButtonProps) {
  const parts = ["btn", `btn--${variant}`];
  if (size === "compact") {
    parts.push("btn--compact");
  }
  if (className) {
    parts.push(className);
  }

  return (
    <button type={type} className={parts.join(" ")} {...rest}>
      {children}
    </button>
  );
}
