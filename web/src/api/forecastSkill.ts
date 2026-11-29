// Mirrors the hub's GET /weather/skill (src/homeserver/api/weather.py).

export interface VariableSkill {
  variable: string; // "temperature", "wind" or "rain"
  metric: string; // "mae" (lower is better) or "hit_rate" (higher is better)
  scores: Record<string, number>;
  best: string[]; // empty until enough data; more than one is a tie
  tie: boolean;
  best_days: Record<string, number>;
}

export interface ForecastSkill {
  enough_data: boolean;
  days: number;
  days_needed: number;
  models: string[];
  message: string;
  variables: VariableSkill[];
}

const TIMEOUT_MS = 15_000;

function isNumberMap(value: unknown): value is Record<string, number> {
  return (
    typeof value === "object" &&
    value !== null &&
    Object.values(value).every((n) => typeof n === "number")
  );
}

function isVariable(value: unknown): value is VariableSkill {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.variable === "string" &&
    typeof v.metric === "string" &&
    isNumberMap(v.scores) &&
    Array.isArray(v.best) &&
    v.best.every((m) => typeof m === "string") &&
    typeof v.tie === "boolean" &&
    isNumberMap(v.best_days)
  );
}

/** Load the forecast report card. Rejects on any failure; the page then shows its error state. */
export async function fetchForecastSkill(signal?: AbortSignal): Promise<ForecastSkill> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/weather/skill", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (
    typeof body.enough_data !== "boolean" ||
    typeof body.days !== "number" ||
    typeof body.days_needed !== "number" ||
    !Array.isArray(body.variables) ||
    !body.variables.every(isVariable)
  ) {
    throw new Error("the hub's answer is not a forecast report card");
  }
  return {
    enough_data: body.enough_data,
    days: body.days,
    days_needed: body.days_needed,
    models: Array.isArray(body.models) ? body.models.filter((m) => typeof m === "string") : [],
    message: typeof body.message === "string" ? body.message : "",
    variables: body.variables,
  };
}
