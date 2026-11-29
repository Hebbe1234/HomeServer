import { useEffect, useState } from "react";

import { fetchForecastSkill, type ForecastSkill, type VariableSkill } from "../api/forecastSkill";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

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

/** The weather source page: the forecast report card (which model was closest at home). */
export default function WeatherPage() {
  const now = useNow();
  const [data, setData] = useState<ForecastSkill | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchForecastSkill(ctl.signal)
      .then((d) => {
        setData(d);
        setFailed(false);
      })
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  const ready = data !== null && data.enough_data && data.variables.length > 0;

  return (
    <SourcePage
      label="Weather"
      now={now}
      error={failed && data === null}
      empty={data !== null && !ready}
      emptyText="No forecast report card yet"
    >
      {data && ready && (
        <>
          <p className="forecast-intro">
            Forecast report card: how close each weather model was to what was measured at home, over {data.days}{" "}
            verified days. Temperature and wind show the average error, rain how often the model got rain or no rain
            right.
          </p>
          {data.variables.map((v) => (
            <Row key={v.variable} v={v} days={data.days} />
          ))}
        </>
      )}
    </SourcePage>
  );
}
