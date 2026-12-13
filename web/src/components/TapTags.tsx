import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import {
  createTapTag,
  fetchTapTags,
  rotateTapTag,
  setTapTagEnabled,
  type TapTag,
} from "../api/admin";

function describe(tag: TapTag): string {
  if (tag.action === "timer") return `timer, ${tag.timer_minutes} min`;
  if (tag.action === "ack") return `acknowledges ${tag.ack_key}`;
  return "log";
}

/** Admin section "Tap tags": list, enable or disable, create and rotate NFC tags. A token is shown once. */
export default function TapTags() {
  const [tags, setTags] = useState<TapTag[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState<{ label: string; url: string } | null>(
    null,
  );
  const [label, setLabel] = useState("");
  const [action, setAction] = useState<TapTag["action"]>("log");
  const [extra, setExtra] = useState("");

  useEffect(() => {
    const c = new AbortController();
    fetchTapTags(c.signal).then(setTags, () => {
      // Not available (old hub or no admin rights): the section stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!tags) return null;

  const fail = (e: unknown) =>
    setError(e instanceof Error ? e.message : "Something went wrong");

  async function toggle(tag: TapTag) {
    try {
      const updated = await setTapTagEnabled(tag.id, !tag.enabled);
      setTags((cur) => (cur ?? []).map((t) => (t.id === tag.id ? updated : t)));
      setError(null);
    } catch (e) {
      fail(e);
    }
  }

  async function rotate(tag: TapTag) {
    try {
      const r = await rotateTapTag(tag.id);
      setShown({ label: tag.label, url: `${window.location.origin}${r.path}` });
      setError(null);
    } catch (e) {
      fail(e);
    }
  }

  async function create() {
    try {
      const made = await createTapTag({
        label,
        action,
        ...(action === "ack" ? { ack_key: extra } : {}),
        ...(action === "timer" ? { timer_minutes: Number(extra) } : {}),
      });
      setTags((cur) => [...(cur ?? []), made.tag]);
      setShown({
        label: made.tag.label,
        url: `${window.location.origin}${made.path}`,
      });
      setLabel("");
      setExtra("");
      setError(null);
    } catch (e) {
      fail(e);
    }
  }

  return (
    <Fold
      title="Tap tags"
      status={`${tags.filter((t) => t.enabled).length} on`}
      attention={false}
    >
      <section className="adm-dead" aria-label="Tap tags">
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        {shown && (
          <p role="status">
            URL for {shown.label}, shown once, write it to the tag now:{" "}
            <code>{shown.url}</code>
          </p>
        )}
        <ul className="net-list">
          {tags.map((t) => (
            <li key={t.id} className="net-item">
              <strong>{t.label}</strong>{" "}
              <span className="adm-sub">
                {describe(t)}, {t.enabled ? "on" : "off"}
              </span>{" "}
              <button
                className="adm-btn"
                type="button"
                onClick={() => void toggle(t)}
              >
                {t.enabled ? "Disable" : "Enable"}
              </button>{" "}
              <button
                className="adm-btn"
                type="button"
                onClick={() => void rotate(t)}
              >
                Rotate token
              </button>
            </li>
          ))}
        </ul>
        <form
          className="adm-add"
          onSubmit={(e) => {
            e.preventDefault();
            void create();
          }}
        >
          <input
            className="net-input"
            aria-label="Tag label"
            placeholder="Label"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
          />
          <select
            className="net-input"
            aria-label="Tag action"
            value={action}
            onChange={(e) => setAction(e.target.value as TapTag["action"])}
          >
            <option value="log">log</option>
            <option value="ack">acknowledge</option>
            <option value="timer">timer</option>
          </select>
          {action !== "log" && (
            <input
              className="net-input"
              aria-label={action === "ack" ? "Ack key" : "Minutes"}
              placeholder={action === "ack" ? "Nudge key" : "Minutes"}
              value={extra}
              onChange={(e) => setExtra(e.target.value)}
            />
          )}
          <button className="adm-btn" type="submit" disabled={!label.trim()}>
            Create tag
          </button>
        </form>
      </section>
    </Fold>
  );
}
