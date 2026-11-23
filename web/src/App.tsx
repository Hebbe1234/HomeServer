import { useEffect, useState } from "react";

type Hub = "checking" | "up" | "down";

// Placeholder page: proves the build, the serving and the API reachability end to end, and shows
// which browser the device runs (used to check the tablets, issue #159). The Day screen replaces it.
export default function App() {
  const [hub, setHub] = useState<Hub>("checking");

  useEffect(() => {
    let cancelled = false;
    fetch("/health")
      .then((response) => {
        if (!cancelled) setHub(response.ok ? "up" : "down");
      })
      .catch(() => {
        if (!cancelled) setHub("down");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const status =
    hub === "checking" ? "Checking the hub..." : hub === "up" ? "Hub reachable" : "Can't reach the hub";

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem", maxWidth: "40rem" }}>
      <h1>HomeServer</h1>
      <p>{status}</p>
      <p style={{ color: "#6b655a", fontSize: "0.9rem" }}>{navigator.userAgent}</p>
    </main>
  );
}
