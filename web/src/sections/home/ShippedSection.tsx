import type { Shipped } from "../../api/shipped";
import { ShippedCard, hasShipped, shippedDue } from "../../components/ShippedCard";
import { useShipped } from "../../hooks/useShipped";
import { SHIPPED_HREF, sectionHref } from "../../route";
import { useAnswered } from "../answered";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";

/** How many items the home page lists before linking to the rest. */
const MEDIUM_ITEMS = 5;

interface Data {
  shipped: Shipped;
  now: Date;
  dismiss: () => void;
}

/** The host draws this when the week is due, or when the owner chose Always show. */
function Week({ data, shipped }: { data: Data; shipped: Shipped }) {
  return <ShippedCard shipped={shipped} now={data.now} onDismiss={data.dismiss} force />;
}

const allWeeks = (
  <a className="mini-open" href={SHIPPED_HREF}>
    All weeks
  </a>
);

function Medium({ data }: ViewProps<Data>) {
  const { items } = data.shipped;
  const more = items.length - MEDIUM_ITEMS;
  return (
    <>
      <Week data={data} shipped={{ ...data.shipped, items: items.slice(0, MEDIUM_ITEMS) }} />
      {more > 0 && (
        <p>
          <a href={sectionHref("shipped")}>+{more} more</a>
        </p>
      )}
      {allWeeks}
    </>
  );
}

function Full({ data }: ViewProps<Data>) {
  return (
    <>
      <Week data={data} shipped={data.shipped} />
      {allWeeks}
    </>
  );
}

/** The hub ends a sentence that stands for several changes with their count, which must survive. */
function short(sentence: string): string {
  const count = / \(\+\d+ more\)$/.exec(sentence)?.[0] ?? "";
  return cut(sentence.slice(0, sentence.length - count.length), 48 - count.length) + count;
}

function Mini({ data }: ViewProps<Data>) {
  const { items } = data.shipped;
  return (
    <section className="mini-section" aria-label="New this week">
      <h2 className="mini-title">New this week</h2>
      <p className="mini-line">
        {items.length} {items.length === 1 ? "area" : "areas"} updated
      </p>
      {items.slice(0, 2).map((item) => (
        <p className="mini-line" key={`${item.area}:${item.sentence}`}>
          {short(item.plain ?? item.sentence)}
        </p>
      ))}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const polled = useShipped();
    // "Got it" in any copy counts in all of them, for that week only.
    const [gone, markGone] = useAnswered("shipped");
    const week = polled.shipped?.week;
    const shipped =
      polled.shipped && week != null && gone.has(week) ? { ...polled.shipped, dismissed: true } : polled.shipped;
    const dismiss = () => {
      if (week == null) return;
      polled.dismiss();
      markGone(week);
    };
    const now = useSectionNow();
    const relevant = shippedDue(now) && hasShipped(shipped);
    return {
      data: shipped && { shipped, now, dismiss },
      relevant,
      showWhenAlways: !relevant && !!shipped && shipped.items.length > 0,
    };
  },
  Mini,
  Medium,
  Full,
});
