import { exposureRequest, feedRequest, loadProblem, sessionsRequest, tokensRequest } from "./requests";

/** Said once for the whole page: that signing in is needed, or what went wrong with the hub. */
export function AccessNotice() {
  const outcomes = [
    tokensRequest.useOutcome(),
    sessionsRequest.useOutcome(),
    feedRequest.useOutcome(),
    exposureRequest.useOutcome(),
  ];
  if (outcomes.some((o) => o.value?.signin)) {
    return (
      <p className="adm-sub">
        Tokens and sessions can only be managed from a browser signed in with Google. Sign in with Google at
        /auth/login (the tablets on the home network cannot).
      </p>
    );
  }
  if (outcomes.some((o) => o.failed)) {
    return (
      <p className="failure" role="alert">
        {loadProblem()}
      </p>
    );
  }
  return null;
}
