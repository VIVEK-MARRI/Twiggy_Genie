export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect width="36" height="36" rx="10" fill="currentColor" />
      <g className="logo-twig">
        <path
          d="M9.8 28.2C10.6 21.4 14.8 15 23 10.4"
          stroke="var(--logo-fg, #FFB400)"
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <path
          d="M12.7 21.8C8.6 22.2 5.4 20 4.2 15.8C8.4 15.3 11.6 17.5 12.7 21.8Z"
          fill="var(--logo-fg, #FFB400)"
        />
        <path
          d="M16.2 17.4C18 13.8 21.4 12.4 25.8 13.4C23.8 16.9 20.4 18.3 16.2 17.4Z"
          fill="var(--logo-fg, #FFB400)"
        />
        <path
          d="M28.9 3.6C29.3 6 30.6 7.3 33 7.7C30.6 8.1 29.3 9.4 28.9 11.8C28.5 9.4 27.2 8.1 24.8 7.7C27.2 7.3 28.5 6 28.9 3.6Z"
          fill="var(--paper, #FFFCF2)"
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
