/** The way back on a page below a menu entry, as the first line under the page bar: links, then where you are. */
export function Crumbs({ links, here }: { links: [label: string, href: string][]; here: string }) {
  return (
    <nav className="page-what crumbs" aria-label="Breadcrumb">
      {links.map(([label, href]) => <span key={href}><a href={href}>{label}</a> <span aria-hidden="true">/</span> </span>)}
      <span aria-current="page">{here}</span>
    </nav>
  );
}
