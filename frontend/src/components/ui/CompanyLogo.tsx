import type { ReactNode } from "react";
import { useCompanyLogo } from "../../lib/companyLogos";
import { companyInitials } from "../../lib/initials";
import "./ui.css";

type Props = {
  /** Its registry id, an older key or its ISIN. Without one the tile shows the initials. */
  company?: string | null;
  name: string;
  /** `page`: in front of the heading of a page. */
  size?: "row" | "page";
};

/** The logo of a company, or its initials, in a square tile in front of the written name; a screen reader hears only the name.
 * The tile has its size from the start and is empty until the answer is there. */
export function CompanyLogo({ company, name, size = "row" }: Props) {
  const { tile, logo } = useCompanyLogo(company ?? undefined);
  const shown = logo && !(logo.wide && size === "row") ? logo : null; // a wide logo cannot be read at 20 px
  return (
    <span ref={tile} className="ui-logo" data-size={size} data-logo={shown ? true : undefined} aria-hidden="true">
      {shown ? <img src={shown.image} alt="" /> : logo !== undefined && companyInitials(name)}
    </span>
  );
}

/** A company's name in a row, behind its logo. `children`: the name as a link or button, or with something after it. */
export const CompanyCell = ({ company, name, children = name }: { company?: string | null; name: string; children?: ReactNode }) => (
  <span className="ui-company"><CompanyLogo company={company} name={name} /><span>{children}</span></span>
);
