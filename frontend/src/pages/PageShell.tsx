import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowIcon } from "../icons";

interface Props {
  accent: "bags" | "apparel" | "scanner";
  eyebrow: string;
  title: string;
  lede: string;
  icon: ReactNode;
  children: ReactNode;
}

// Shared frame for the three dedicated feature pages: a slim wayfinding bar
// back to the home page, a section header themed to that feature's accent
// colour (set once via data-accent — every existing component underneath,
// buttons/focus rings/badges included, already reads --accent off the
// cascade, so nothing about them had to change), then the feature itself.
export default function PageShell({ accent, eyebrow, title, lede, icon, children }: Props) {
  return (
    <div className="section" data-accent={accent}>
      <div className="section-topbar">
        <Link to="/" className="back-link">
          <ArrowIcon className="back-link-arrow" />
          Hangtag Checker
        </Link>
      </div>
      <header className="section-header">
        <div className="section-header-icon">{icon}</div>
        <div>
          <div className="eyebrow">{eyebrow}</div>
          <h1>{title}</h1>
          <p className="section-lede">{lede}</p>
        </div>
      </header>
      <main className="section-body">{children}</main>
    </div>
  );
}
