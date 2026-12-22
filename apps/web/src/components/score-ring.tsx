import { cn } from "@/lib/cn";
import { LEVEL } from "@/lib/status";

const TONE: Record<string, string> = {
  success: "stroke-savings",
  info: "stroke-primary",
  warning: "stroke-warning",
  danger: "stroke-danger",
  neutral: "stroke-faint",
  primary: "stroke-primary",
};

/** The Recovery Readiness Score as a ring: the number, and the level in words beside it. */
export function ScoreRing({ score, level, size = 64, className }: { score: number; level: string; size?: number; className?: string }) {
  const r = (size - 8) / 2;
  const c = 2 * Math.PI * r;
  const tone = (LEVEL as Record<string, { tone: string }>)[level]?.tone ?? "neutral";
  return (
    <div
      className={cn("relative inline-flex shrink-0 items-center justify-center", className)}
      style={{ width: size, height: size }}
      role="img"
      aria-label={`Readiness score ${score} out of 100`}
      data-qa="score-ring"
    >
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={6} className="stroke-muted" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth={6}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - Math.min(Math.max(score, 0), 100) / 100)}
          className={TONE[tone] ?? "stroke-faint"}
        />
      </svg>
      <span className="tabular absolute text-[15px] font-semibold tracking-[-0.02em]">{score}</span>
    </div>
  );
}
