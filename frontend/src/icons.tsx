// Small hand-drawn line icons for the three tag families — kept inline
// (no icon package) so they can inherit currentColor and stay pixel-tight
// at the sizes used on the home page's tag cards and section headers.

export function BagIcon(props: { className?: string }) {
  return (
    <svg viewBox="0 0 40 40" fill="none" className={props.className} aria-hidden="true">
      <path
        d="M12 14V11a8 8 0 0 1 16 0v3"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <rect x="7" y="14" width="26" height="20" rx="3" stroke="currentColor" strokeWidth="2" />
      <path d="M7 21h26" stroke="currentColor" strokeWidth="1.5" opacity="0.5" />
    </svg>
  );
}

export function ApparelIcon(props: { className?: string }) {
  return (
    <svg viewBox="0 0 40 40" fill="none" className={props.className} aria-hidden="true">
      <path
        d="M15 8l5 4 5-4 7 5-4 5-3-2v16H15V16l-3 2-4-5 7-5z"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function ScannerIcon(props: { className?: string }) {
  return (
    <svg viewBox="0 0 40 40" fill="none" className={props.className} aria-hidden="true">
      <path
        d="M9 12V9a2 2 0 0 1 2-2h3M9 28v3a2 2 0 0 0 2 2h3M31 12V9a2 2 0 0 0-2-2h-3M31 28v3a2 2 0 0 1-2 2h-3"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path d="M13 14v12M17 14v12M20.5 14v12M24 14v12M27.5 14v12" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

export function ArrowIcon(props: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" className={props.className} aria-hidden="true">
      <path d="M3 8h9.5M8.5 3.5 13 8l-4.5 4.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
