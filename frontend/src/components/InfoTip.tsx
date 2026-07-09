/** A small ⓘ that reveals a help bubble on hover/focus (CSS-only, accessible). */
export default function InfoTip({ text }: { text: string }) {
  return (
    <span className="infotip" tabIndex={0} role="note" aria-label={text}>
      <span className="infotip-icon">i</span>
      <span className="infotip-bubble">{text}</span>
    </span>
  );
}
