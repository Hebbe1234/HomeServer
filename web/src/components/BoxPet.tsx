import type { Accessory, BoxPetData, PetMood } from "../api/boxPet";
import { useBoxPet } from "../hooks/useBoxPet";

const BODY: Record<PetMood, string> = {
  happy: "#e9b872",
  sleepy: "#c9b48f",
  hungry: "#e0a56a",
  dirty: "#b59a74",
  unwell: "#b8c2a8",
  unknown: "#cfc8b8",
};

function Eyes({ mood }: { mood: PetMood }) {
  if (mood === "sleepy")
    return (
      <g data-part="eyes" stroke="#25221c" strokeWidth="2.5" strokeLinecap="round" fill="none">
        <path d="M33 50 q5 4 10 0" />
        <path d="M57 50 q5 4 10 0" />
      </g>
    );
  if (mood === "unwell")
    return (
      <g data-part="eyes" stroke="#25221c" strokeWidth="2.5" strokeLinecap="round">
        <path d="M33 47 l10 7 M43 47 l-10 7" />
        <path d="M57 47 l10 7 M67 47 l-10 7" />
      </g>
    );
  if (mood === "unknown")
    return (
      <g data-part="eyes" fill="#25221c">
        <circle cx="38" cy="50" r="2" />
        <circle cx="62" cy="50" r="2" />
      </g>
    );
  return (
    <g data-part="eyes" fill="#25221c">
      <circle cx="38" cy="50" r="4" />
      <circle cx="62" cy="50" r="4" />
    </g>
  );
}

function Mouth({ mood }: { mood: PetMood }) {
  const common = { stroke: "#25221c", strokeWidth: 2.5, strokeLinecap: "round" as const, fill: "none" };
  if (mood === "happy") return <path data-part="mouth" d="M40 62 q10 10 20 0" {...common} />;
  if (mood === "hungry")
    return <ellipse data-part="mouth" cx="50" cy="66" rx="6" ry="7" fill="#25221c" />;
  if (mood === "unwell") return <path data-part="mouth" d="M41 67 q9 -7 18 0" {...common} />;
  if (mood === "dirty") return <path data-part="mouth" d="M42 65 h16" {...common} />;
  if (mood === "sleepy") return <path data-part="mouth" d="M45 65 q5 3 10 0" {...common} />;
  return <path data-part="mouth" d="M43 65 h14" {...common} />;
}

function Extras({ mood }: { mood: PetMood }) {
  if (mood === "sleepy")
    return (
      <g data-part="zzz" fill="#7a7264" fontFamily="Georgia, serif" fontWeight="bold">
        <text x="72" y="30" fontSize="12">z</text>
        <text x="80" y="20" fontSize="9">z</text>
      </g>
    );
  if (mood === "hungry")
    return (
      <g data-part="bowl">
        <path d="M30 94 h40 l-4 -9 h-32 z" fill="#7a7264" />
      </g>
    );
  if (mood === "dirty")
    return (
      <g data-part="smudges" fill="#6b5a40" opacity="0.7">
        <circle cx="28" cy="70" r="3" />
        <circle cx="70" cy="74" r="4" />
        <circle cx="58" cy="38" r="2.5" />
        <circle cx="80" cy="30" r="1.8" />
        <circle cx="18" cy="40" r="1.8" />
      </g>
    );
  if (mood === "unwell")
    return (
      <g data-part="bandage">
        <rect x="52" y="22" width="24" height="9" rx="2" fill="#f5e6d0" stroke="#7a7264" strokeWidth="1.2" transform="rotate(-20 64 26)" />
        <path d="M60 22 l2 9 M66 20 l2 9 M72 18 l2 9" stroke="#b4562f" strokeWidth="1" transform="translate(-3 3)" />
      </g>
    );
  if (mood === "unknown")
    return (
      <text data-part="question" x="72" y="30" fontSize="16" fontFamily="Georgia, serif" fill="#7a7264">?</text>
    );
  return null;
}

function Accessories({ worn }: { worn: readonly Accessory[] }) {
  return (
    <>
      {worn.includes("scarf") && (
        <g data-accessory="scarf">
          <rect x="26" y="72" width="48" height="8" rx="4" fill="#b4562f" />
          <rect x="60" y="76" width="8" height="14" rx="3" fill="#b4562f" />
        </g>
      )}
      {worn.includes("hat") && (
        <g data-accessory="hat">
          <rect x="32" y="22" width="36" height="5" rx="2" fill="#25221c" />
          <rect x="38" y="6" width="24" height="18" rx="3" fill="#25221c" />
        </g>
      )}
      {worn.includes("glasses") && (
        <g data-accessory="glasses" fill="none" stroke="#25221c" strokeWidth="2">
          <circle cx="38" cy="50" r="8" />
          <circle cx="62" cy="50" r="8" />
          <path d="M46 50 h8" />
        </g>
      )}
      {worn.includes("crown") && (
        <g data-accessory="crown">
          <path d="M36 24 l3 -14 l8 8 l3 -10 l3 10 l8 -8 l3 14 z" fill="#d9a520" stroke="#8a6a10" strokeWidth="1.2" />
        </g>
      )}
    </>
  );
}

/** The creature: one inline SVG per mood, accessories drawn on top. */
export function BoxPetArt({ pet, size }: { pet: BoxPetData; size: number }) {
  return (
    <svg
      className="boxpet-art"
      data-mood={pet.mood}
      viewBox="0 0 100 100"
      width={size}
      height={size}
      role="img"
      aria-label={`The box is ${pet.mood}`}
    >
      <g className="boxpet-body">
        <path
          data-part="body"
          d="M18 78 Q10 40 40 28 Q50 24 60 28 Q90 40 82 78 Q80 90 50 90 Q20 90 18 78 Z"
          fill={BODY[pet.mood]}
          stroke="#25221c"
          strokeWidth="2.5"
        />
        <Eyes mood={pet.mood} />
        <Mouth mood={pet.mood} />
        <Extras mood={pet.mood} />
        <Accessories worn={pet.accessories} />
      </g>
    </svg>
  );
}

function CauseLine({ pet }: { pet: BoxPetData }) {
  if (pet.mood === "happy" || !pet.cause) return null;
  return <p className="boxpet-cause">{pet.cause}</p>;
}

/** Compact pet for the Day screen: art and, when not happy, the one-line truth. Hidden on phones by CSS. */
export function BoxPetCompact({ pet }: { pet: BoxPetData | null }) {
  if (!pet) return null;
  return (
    <section className="boxpet boxpet-compact" aria-label="Box pet">
      <BoxPetArt pet={pet} size={72} />
      <CauseLine pet={pet} />
    </section>
  );
}

const METER_LABEL: Record<string, string> = { fed: "Fed", rested: "Rested", clean: "Clean", well: "Well" };

/** Larger card for the Hub page: art, the cause, the four meters and the streak. */
export function BoxPetCard({ pet }: { pet: BoxPetData | null }) {
  if (!pet) return null;
  return (
    <section className="boxpet boxpet-card" aria-label="Box pet">
      <h2>The box</h2>
      <div className="boxpet-row">
        <BoxPetArt pet={pet} size={128} />
        <div>
          <p className="boxpet-mood">{pet.mood === "happy" ? "Happy" : pet.mood}</p>
          <CauseLine pet={pet} />
          <ul className="boxpet-meters">
            {pet.meters.map((m) => (
              <li key={m.name} data-ok={m.ok === null ? "unknown" : String(m.ok)}>
                {METER_LABEL[m.name] ?? m.name}: {m.ok === null ? "unknown" : m.ok ? "ok" : (m.reason ?? "low")}
              </li>
            ))}
          </ul>
          <p className="adm-sub">
            Streak: {pet.streak} {pet.streak === 1 ? "day" : "days"} (longest {pet.longest_streak})
            {pet.accessories.length > 0 && <>, wearing {pet.accessories.join(", ")}</>}
          </p>
        </div>
      </div>
    </section>
  );
}

/** Fetches the pet and shows the compact version (Day screen). */
export function BoxPetSlot() {
  return <BoxPetCompact pet={useBoxPet()} />;
}

/** Fetches the pet and shows the large card (Hub page). */
export function BoxPetHubCard() {
  return <BoxPetCard pet={useBoxPet()} />;
}
