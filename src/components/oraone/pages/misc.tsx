// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { Search, ArrowUpRight, Users, Settings, BookOpen } from "lucide-react";
import manifest from "@/lib/route-manifest.json";
import { Notice } from "./shared";

export function SearchPage() {
  const [query, setQuery] = useState("");
  return (
    <>
      <label className="search-field full-search">
        <Search />
        <input
          aria-label="Search all workspace pages"
          placeholder="Search all workspace pages"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      <div className="search-results">
        {manifest
          .filter(
            (r) =>
              r.family === "workspace" &&
              !r.path.includes("$") &&
              r.title.toLowerCase().includes(query.toLowerCase()),
          )
          .slice(0, 25)
          .map((r) => (
            <Link className="search-result-row" to={r.path} key={r.path}>
              <Search />
              <div>
                <strong>{r.title}</strong>
                <small>{r.path}</small>
              </div>
              <ArrowUpRight />
            </Link>
          ))}
      </div>
    </>
  );
}

export function ActivityPage() {
  return (
    <>
      <Notice />
      <div className="activity-feed">
        {[
          [
            "Knowledge sources reviewed",
            "Customer Support · 3 sample sources reviewed",
            "12 minutes ago",
          ],
          ["New leads captured", "Website assistant · Sample lead activity", "34 minutes ago"],
          ["Assistant configuration updated", "Sample admin · Sample configuration", "1 hour ago"],
          ["Workspace created", "Acme Corporation · Sample workspace event", "Yesterday"],
        ].map((r, i) => (
          <div className="activity-row" key={r[0]}>
            <span className="activity-icon">
              {i === 0 ? <BookOpen /> : i === 1 ? <Users /> : <Settings />}
            </span>
            <div>
              <h3>{r[0]}</h3>
              <p>{r[1]}</p>
            </div>
            <small>{r[2]}</small>
          </div>
        ))}
      </div>
    </>
  );
}
