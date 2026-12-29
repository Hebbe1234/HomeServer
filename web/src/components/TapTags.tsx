import { useState } from "react";

import { Fold } from "./Fold";
import { createTapTag, rotateTapTag, setTapTagEnabled, type TapTag } from "../api/admin";
import { tapTagAction, tapTagsStatus, tapTagsStore } from "../sections/admin/panelData";
import { once, useRefused } from "../sections/admin/panelStore";

/** Admin section "Tap tags": list, enable or disable, create and rotate NFC tags. A token is shown once. */
export default function TapTags() {
  const tags = tapTagsStore.useData(); // not available (old hub): the section stays hidden
  const [error, setError] = useState<string | null>(null);
  const [refused, setRefused] = useState<unknown>(null);
  useRefused(refused);
  const [shown, setShown] = useState<{ label: string; url: string } | null>(
    null,
  );
  const [label, setLabel] = useState("");
  const [action, setAction] = useState<TapTag["action"]>("log");
  const [extra, setExtra] = useState("");

  if (!tags) return null;

  const fail = (e: unknown) => {
    setError(e instanceof Error ? e.message : "Something went wrong");
    setRefused(e);
  };

  async function toggle(tag: TapTag) {
    try {
      const updated = await setTapTagEnabled(tag.id, !tag.enabled);
      tapTagsStore.change((cur) => cur.map((t) => (t.id === tag.id ? updated : t)));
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
      tapTagsStore.change((cur) => [...cur, made.tag]);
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
      status={tapTagsStatus(tags)}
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
                {tapTagAction(t)}, {t.enabled ? "on" : "off"}
              </span>{" "}
              <button
                className="adm-btn"
                type="button"
                onClick={() => void once(`tap:toggle:${t.id}`, () => toggle(t))}
              >
                {t.enabled ? "Disable" : "Enable"}
              </button>{" "}
              <button
                className="adm-btn"
                type="button"
                onClick={() => void once(`tap:rotate:${t.id}`, () => rotate(t))}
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
            void once(`tap:create:${label}`, create);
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
