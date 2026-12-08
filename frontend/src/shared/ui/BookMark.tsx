export function BookMark({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      width="34"
      height="32"
      viewBox="0 0 34 32"
      aria-hidden="true"
    >
      <path fill="currentColor" d="M1 3l14 5v22L1 24zm17 4L32 1v21l-14 7z" />
      <path
        stroke="var(--g-materials-paper)"
        strokeWidth="2"
        d="m3 9 10 4m8-1 9-4"
      />
    </svg>
  );
}
