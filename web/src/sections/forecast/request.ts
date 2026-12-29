import { fetchForecastSkill, type ForecastSkill } from "../../api/forecastSkill";
import { shared } from "../shared";

export const SKILL_POLL_MS = 6 * 60 * 60_000; // the report card changes once a day

export const skillRequest = shared<ForecastSkill>(() => fetchForecastSkill());
