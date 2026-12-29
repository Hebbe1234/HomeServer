import { fetchForecastSkill, type ForecastSkill, type VariableSkill } from "../../api/forecastSkill";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";

const POLL_MS = 6 * 60 * 60_000; // the report card changes once a day

const MODEL_NAMES: Record<string, string> = {
  best_match: "Best match",
  dmi_seamless: "DMI",
  ecmwf_ifs025: "ECMWF",
};
const VARIABLE_NAMES: Record<string, string> = { temperature: "Temperature", wind: "Wind", rain: "Rain" };
const UNITS: Record<string, string> = { temperature: " °C", wind: " km/h" };

const modelName = (id: string) => MODEL_NAMES[id] ?? id;

function score(v: VariableSkill, value: number): string {
  if (v.metric === "hit_rate") return `${Math.round(value * 100)} %`;
  return `${value.toFixed(1)}${UNITS[v.variable] ?? ""}`;
}

function Row({ v, days }: { v: VariableSkill; days: number }) {
  const first = v.best[0];
  const names = v.best.map(modelName).join(" and ");
  const verdict =
    first === undefined
      ? ""
      : v.tie
        ? `${names} tied`
        : `${names} best on ${v.best_days[first] ?? 0} of ${days} days`;
  return (
    <section className="forecast-row" aria-label={VARIABLE_NAMES[v.variable] ?? v.variable}>
      <h2 className="forecast-variable">{VARIABLE_NAMES[v.variable] ?? v.variable}</h2>
      <p className="forecast-verdict">{verdict}</p>
      <ul className="forecast-scores">
        {Object.entries(v.scores).map(([model, value]) => (
          <li key={model} className={v.best.includes(model) ? "forecast-best" : undefined}>
            {`${modelName(model)} ${score(v, value)}`}
          </li>
        ))}
      </ul>
    </section>
  );
}

// Module-level so that usePolled's load stays the same function between renders.
function loadSkill(signal: AbortSignal): Promise<ForecastSkill> {
  return fetchForecastSkill(signal);
}

/** The forecast report card (which model was closest at home). */
function Full({ data }: ViewProps<ForecastSkill>) {
  return (
    <>
      <p className="forecast-intro">
        Forecast report card: how close each weather model was to what was measured at home, over {data.days} verified
        days. Temperature and wind show the average error, rain how often the model got rain or no rain right.
      </p>
      {data.variables.map((v) => (
        <Row key={v.variable} v={v} days={data.days} />
      ))}
    </>
  );
}

function Mini({ data }: ViewProps<ForecastSkill>) {
  const first = data.variables[0];
  const names = first ? first.best.map(modelName).join(" and ") : "";
  return (
    <section className="mini-section" aria-label="Forecast report card">
      <h2 className="mini-title">Forecast report card</h2>
      <p className="mini-line">Over {data.days} verified days</p>
      {first && (
        <p className="mini-line">
          {VARIABLE_NAMES[first.variable] ?? first.variable}: {names} {first.tie ? "tied" : "best"}
        </p>
      )}
    </section>
  );
}

export default defineSection<ForecastSkill>({
  use: () => {
    const data = usePolled(loadSkill, POLL_MS);
    return { data, relevant: data !== null && data.enough_data && data.variables.length > 0 };
  },
  Mini,
  Medium: Full,
  Full,
});
