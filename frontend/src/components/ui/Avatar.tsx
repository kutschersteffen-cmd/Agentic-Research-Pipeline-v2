import "./ui.css";

const initials = (name: string): string => name.split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase();

/** The initials of a person or a company in front of the written name; a screen reader hears only the name. */
export const Avatar = ({ name }: { name: string }) => <span className="ui-avatar" aria-hidden="true">{initials(name)}</span>;
