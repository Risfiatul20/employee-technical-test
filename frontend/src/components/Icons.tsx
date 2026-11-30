interface IconProps {
  size?: number;
}

function base(size: number) {
  return {
    width: size,
    height: size,
    viewBox: '0 0 16 16',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  };
}

export function IconAnalyze({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <rect x="2.5" y="2.5" width="11" height="11" rx="1.5" />
      <path d="M5.5 6.5h5M5.5 9.5h3" />
    </svg>
  );
}

export function IconReports({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="M3 4.5h10M3 8h10M3 11.5h6.5" />
    </svg>
  );
}

export function IconChat({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="M13.5 8A5.5 5.5 0 1 1 8 2.5a5.5 5.5 0 0 1 5.5 5.5Z" />
      <path d="M2.5 13.5 4 10.5" />
    </svg>
  );
}

export function IconUpload({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="M8 10.5V2.5M5 5.5 8 2.5l3 3" />
      <path d="M2.5 10v2.5a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1V10" />
    </svg>
  );
}

export function IconCopy({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <rect x="5.5" y="5.5" width="8" height="8" rx="1.2" />
      <path d="M10.5 5.5v-2a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2" />
    </svg>
  );
}

export function IconCheck({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="m3.5 8.5 3 3 6-7" />
    </svg>
  );
}

export function IconClose({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="m4 4 8 8M12 4l-8 8" />
    </svg>
  );
}

export function IconTrash({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.1a1 1 0 0 0 1 .9h3.8a1 1 0 0 0 1-.9l.6-8.1" />
    </svg>
  );
}

export function IconSearch({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <circle cx="7" cy="7" r="4.5" />
      <path d="m10.5 10.5 3 3" />
    </svg>
  );
}

export function IconAlert({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="M8 2.8 14 13H2L8 2.8Z" />
      <path d="M8 6.5v3M8 11.3v.2" />
    </svg>
  );
}

export function IconArrow({ size = 16 }: IconProps) {
  return (
    <svg {...base(size)}>
      <path d="M3 8h10M9 4l4 4-4 4" />
    </svg>
  );
}
