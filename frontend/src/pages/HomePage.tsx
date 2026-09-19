import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { ApparelIcon, ArrowIcon, BagIcon, ScannerIcon } from "../icons";

const FEATURES = [
  {
    to: "/bags",
    accent: "bags",
    icon: <BagIcon />,
    label: "Bags",
    desc: "Multi-page hangtag PDF → scan every colour variant → check against the POS masterlist.",
    meta: "PDF upload",
  },
  {
    to: "/apparel",
    accent: "apparel",
    icon: <ApparelIcon />,
    label: "Apparel",
    desc: "Same idea as Bags, plus SIZE — validated against the SIZE reference sheet.",
    meta: "PDF upload",
  },
  {
    to: "/scanner",
    accent: "scanner",
    icon: <ScannerIcon />,
    label: "Barcode Scanner",
    desc: "Scan one physical tag live with your camera — no PDF, checked on the spot.",
    meta: "Live camera",
  },
] as const;

export default function HomePage() {
  return (
    <div className="home">
      <header className="home-hero">
        <div className="eyebrow">Product Ops · SKU capture</div>
        <h1>Hangtag Checker</h1>
        <p className="home-lede">
          Pick a tag family below. Each one scans, cross-checks the item name against the filename,
          and validates every field against the POS masterlist.
        </p>
      </header>

      <nav className="tag-grid" aria-label="Hangtag features">
        {FEATURES.map((f, i) => (
          <Link
            key={f.to}
            to={f.to}
            className="tag-card"
            data-accent={f.accent}
            style={{ "--tilt": `${i % 2 === 0 ? -1 : 1}deg` } as CSSProperties}
          >
            <span className="tag-card-hole" aria-hidden="true" />
            <span className="tag-card-icon">{f.icon}</span>
            <span className="tag-card-label">{f.label}</span>
            <span className="tag-card-desc">{f.desc}</span>
            <span className="tag-card-foot">
              <span className="tag-card-meta">{f.meta}</span>
              <span className="tag-card-cta">
                Open
                <ArrowIcon className="tag-card-cta-arrow" />
              </span>
            </span>
          </Link>
        ))}
      </nav>
    </div>
  );
}
