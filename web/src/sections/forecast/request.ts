import { fetchForecastSkill, type ForecastSkill } from "../../api/forecastSkill";
import { shared } from "../shared";

export const skillRequest = shared<ForecastSkill>(() => fetchForecastSkill());
