interface Props {
  line: string | null;
  now: Date;
}

/** One quiet line on Sundays about the person you have not seen for longest. Hidden otherwise. */
export function CircleNote({ line, now }: Props) {
  if (!line || now.getDay() !== 0) return null;
  return <p className="circle-note">{line}</p>;
}
