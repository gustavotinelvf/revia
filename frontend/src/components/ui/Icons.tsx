import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

export function BrandMarkIcon(props: IconProps) {
  return (
    <svg
      width={18}
      height={18}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      {...props}
    >
      <line
        x1="5"
        y1="11"
        x2="27"
        y2="11"
        stroke="#5B8CFF"
        strokeWidth="3.5"
        strokeLinecap="round"
      />
      <line
        x1="5"
        y1="21"
        x2="21"
        y2="21"
        stroke="#3FD0D4"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <circle
        cx="5"
        cy="11"
        r="2.4"
        fill="#0E1624"
        stroke="#E6EDF7"
        strokeWidth="1.6"
      />
      <circle
        cx="17"
        cy="11"
        r="2.4"
        fill="#0E1624"
        stroke="#E6EDF7"
        strokeWidth="1.6"
      />
      <circle
        cx="27"
        cy="11"
        r="2.4"
        fill="#0E1624"
        stroke="#E6EDF7"
        strokeWidth="1.6"
      />
      <circle
        cx="5"
        cy="21"
        r="2.4"
        fill="#0E1624"
        stroke="#E6EDF7"
        strokeWidth="1.6"
      />
      <circle
        cx="21"
        cy="21"
        r="2.4"
        fill="#0E1624"
        stroke="#E6EDF7"
        strokeWidth="1.6"
      />
    </svg>
  );
}

export function RefreshIcon(props: IconProps) {
  return (
    <svg
      width={14}
      height={14}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <path d="M21 12a9 9 0 1 1-2.64-6.36" />
      <path d="M21 3v6h-6" />
    </svg>
  );
}
