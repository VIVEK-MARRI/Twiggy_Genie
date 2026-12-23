export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect width="32" height="32" rx="9" fill="currentColor" />
      <g className="logo-twig">
        <path
          d="M10 25.5c0-7.6 4.6-12 12.5-16.5"
          stroke="var(--logo-fg, #FFB400)"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
        <path
          d="M13.9 17.4c-3.6.7-6-1.1-6.7-4.6 3.6-.7 6 1.1 6.7 4.6Z"
          fill="var(--logo-fg, #FFB400)"
        />
        <path
          d="M18.4 12.5c3.3 1.4 5.9.4 7.4-2.8-3.3-1.4-5.9-.4-7.4 2.8Z"
          fill="var(--logo-fg, #FFB400)"
        />
      </g>
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="wordmark">
      <LogoMark />
      <span className="wordmark-text">
        twiggy<span>genie</span>
      </span>
    </span>
  );
}
