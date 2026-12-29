// One shared request per route, and what the Access sections and page notice know about them.
import {
  AccessError,
  type AccessSession,
  type AccessToken,
  fetchExposure,
  fetchFeedSettings,
  fetchSessions,
  fetchTokens,
  type FeedSettings,
  type WeekExposure,
} from "../../api/access";
import { shared, type Shared } from "../shared";

export const ACCESS_POLL_MS = 5 * 60_000;

/** `signin`: this browser may not see it, which is an answer and not a failure. */
export type Answer<T> = { signin: true } | { signin: false; value: T };

let lastProblem = "Something went wrong";

/** What the last failed load said. */
export function loadProblem(): string {
  return lastProblem;
}

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

function access<T>(request: () => Promise<T>): Shared<Answer<T>> {
  const inner = shared<Answer<T>>(async () => {
    try {
      return { signin: false, value: await request() };
    } catch (e) {
      if (e instanceof AccessError && e.kind === "signin") return { signin: true };
      throw e;
    }
  });
  // Noted here and not above: a request that never answers is given up by shared(), outside of it.
  const load = () => {
    const answer = inner.load();
    answer.catch((e: unknown) => {
      lastProblem = errorText(e);
    });
    return answer;
  };
  return { ...inner, load };
}

export const tokensRequest = access<AccessToken[]>(fetchTokens);
export const sessionsRequest = access<AccessSession[]>(fetchSessions);
export const feedRequest = access<FeedSettings>(fetchFeedSettings);
export const exposureRequest = access<WeekExposure>(fetchExposure);

/** For tests. */
export function resetAccess(): void {
  for (const request of [tokensRequest, sessionsRequest, feedRequest, exposureRequest]) request.forget();
  lastProblem = "Something went wrong";
}
