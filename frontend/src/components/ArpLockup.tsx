import { OrbMark } from "./OrbMark";

/** The brand lockup (spec linear-a-brand): the flat Orb mark and `ARP` in Geist. The link or span around it carries the accessible name. */
export function ArpLockup({ size }: { size: 16 | 24 }) {
  return (
    <span className="arp-lockup" data-size={size}>
      <OrbMark size={size} className="arp-mark" />
      <span className="arp-lockup-text">ARP</span>
    </span>
  );
}
