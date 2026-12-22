import { cn } from "@/lib/cn";

/** The BackupVault mark: a vault door with a check, the data you can get back. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 44 44" aria-hidden className={cn("size-7", className)}>
      <rect width="44" height="44" rx="12" className="fill-primary" />
      <g className="stroke-primary-foreground" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round">
        <rect x="9.5" y="10.5" width="25" height="23" rx="4" />
        <circle cx="22" cy="22" r="5.5" />
        <path d="M19.4 22.2l1.9 1.9 3.4-3.8" />
        <path d="M14 34v2.5M30 34v2.5" />
      </g>
    </svg>
  );
}

export function BrandLogo({ collapsed = false, className }: { collapsed?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <BrandMark />
      {!collapsed && <span className="text-[15px] font-semibold tracking-[-0.02em]">BackupVault</span>}
    </span>
  );
}
