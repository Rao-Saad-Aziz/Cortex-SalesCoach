export type Role = "rep" | "customer" | "unknown";
export type Turn = {
  id: string;
  role: Role;
  start: number;
  end: number;
  text: string;
};
export type Finding = {
  text: string;
  evidence: { turn: string; quote: string };
  points?: number;
};
export const criteria = [
  "opening",
  "discovery",
  "objections",
  "next_steps",
] as const;
export const labels: Record<string, string> = {
  goal: "Customer goal",
  objection: "Main concern",
  decision: "Decision",
  next_step: "Next step",
  opening: "Opening",
  discovery: "Discovery",
  objections: "Objections",
  next_steps: "Next steps",
};
export type Report = Record<
  "goal" | "objection" | "next_step" | "decision" | (typeof criteria)[number],
  Finding | null
> & { coaching: Finding[] };
export type Row = {
  id: string;
  title: string;
  owner: string;
  status: string;
  created: string | null;
  duration: number;
  demo?: boolean;
  score: number | null;
};
export type Call = Row & {
  turns: Turn[];
  report: Report | null;
  metrics: {
    rep: number;
    customer: number;
    rep_pct: number;
    sentiment: string;
  } | null;
  error: string | null;
  revision: number;
};
export type Config = {
  user: { name: string; team: string; role: string } | null;
  reps: string[];
  hosted: boolean;
  provider: string;
  max_mb: number;
  max_minutes: number;
  rubric: Record<string, string>;
  scale: string;
};
export async function api<T>(
  path: string,
  body?: FormData | object,
): Promise<T> {
  const form = body instanceof FormData;
  const res = await fetch("/api/" + path, {
    method: body ? "POST" : "GET",
    headers: body
      ? {
          "X-SalesCoach": "1",
          ...(!form ? { "Content-Type": "application/json" } : {}),
        }
      : {},
    body: body ? (form ? body : JSON.stringify(body)) : undefined,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Check the fields and try again.",
    );
  }
  return res.json();
}
export const clock = (n: number) =>
  Math.floor(n / 60) + ":" + String(Math.floor(n % 60)).padStart(2, "0");
export const active = (s: string) =>
  ["Queued", "Transcribing", "Reviewing"].includes(s);
export const msg = (e: unknown) =>
  e instanceof Error ? e.message : "Request failed.";
export function go(route: string) {
  location.hash = route;
}
