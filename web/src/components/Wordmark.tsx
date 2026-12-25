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
      <g>
        <path
          d="M25.4 23.8C29 23.6 31.2 21.4 32.4 17.4C32.8 21.4 31.2 25.4 27.4 27.2Z"
          fill="var(--logo-fg, #FFB400)"
        />
        <path
          d="M9.8 23.2C6.6 22.6 5 20.2 5.8 17.9C6.4 16.1 8.4 15.7 10 16.9"
          stroke="var(--logo-fg, #FFB400)"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path
          d="M7.2 22.4C7.8 27 12 30.2 18 30.2C24 30.2 28.2 27 28.8 22.4C25.2 23.6 21.6 24.1 18 24.1C14.4 24.1 10.8 23.6 7.2 22.4Z"
          fill="var(--logo-fg, #FFB400)"
        />
        <path
          d="M13.8 31.6H22.2"
          stroke="var(--logo-fg, #FFB400)"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path
          d="M14.4 23.3C14.8 20.3 16.2 18.4 18 17.5C19.8 18.4 21.2 20.3 21.6 23.3Z"
          fill="var(--logo-fg, #FFB400)"
        />
        <circle cx="18" cy="16.5" r="1.4" fill="var(--logo-fg, #FFB400)" />
        <path
          d="M27 4.3C27.5 7 29 8.5 31.7 8.9C29 9.3 27.5 10.8 27 13.5C26.5 10.8 25 9.3 22.3 8.9C25 8.5 26.5 7 27 4.3Z"
          fill="var(--paper, #FFFCF2)"
        />
        <path
          d="M12.6 6.4C12.9 8 13.8 8.9 15.4 9.2C13.8 9.5 12.9 10.4 12.6 12C12.3 10.4 11.4 9.5 9.8 9.2C11.4 8.9 12.3 8 12.6 6.4Z"
          fill="var(--logo-fg, #FFB400)"
          opacity=".9"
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
        Twiggy<span>Genie</span>
      </span>
    </span>
  );
}
