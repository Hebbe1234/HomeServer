import { useEffect, useRef } from "react";

import type { AttentionItem } from "../../api/attention";
import { AttentionLine } from "../../components/AttentionLine";
import { useAttention } from "../../hooks/useAttention";
import { topicHref } from "../../route";
import { isPrivateCard } from "../../sensitivity";
import { useDay, useSectionGuest } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";

const MINI_MAX = 70;

function Mini({ data }: ViewProps<AttentionItem[]>) {
  const first = data[0];
  if (!first) return null;
  return (
    <section className="mini-section" aria-label="Attention">
      <h2 className="mini-title">Attention</h2>
      <p className="mini-line">
        <a href={topicHref(first.topic)}>{cut(first.text, MINI_MAX)}</a>
      </p>
      {data.length > 1 && <p className="mini-line">+{data.length - 1} more</p>}
    </section>
  );
}

function Card({ data }: ViewProps<AttentionItem[]>) {
  return <AttentionLine items={data} />;
}

export default defineSection<AttentionItem[]>({
  use: () => {
    const { offset } = useDay();
    const { guestOn, known } = useSectionGuest();
    const { items, refetch } = useAttention();
    // The hub filters for guests too, so ask again when guest mode changes.
    const seen = useRef<boolean | null>(null);
    useEffect(() => {
      if (!known) return; // the first answer is not a change
      if (seen.current !== null && seen.current !== guestOn) refetch();
      seen.current = guestOn;
    }, [known, guestOn, refetch]);
    // Polled slowly, so guest mode (and doubt about it) filters here instead of waiting for a poll.
    const shown = items && items.filter((item) => !(guestOn && isPrivateCard(item.id)));
    return { data: shown, relevant: offset === 0 && (shown?.length ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
