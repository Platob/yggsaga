"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  ClipboardCheck,
  DatabaseZap,
  Home,
  Moon,
  Presentation,
  Radio,
  Shuffle,
  Sun,
} from "lucide-react";
import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

const navigation = [
  { href: "/", label: "Overview", icon: Home },
  { href: "/ingestion", label: "Ingestion", icon: DatabaseZap },
  { href: "/trading", label: "Trading", icon: Activity },
  { href: "/trades", label: "Trades", icon: Shuffle },
  { href: "/audit", label: "Audit", icon: ClipboardCheck },
  { href: "/presentation", label: "Presentation", icon: Presentation },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  useEffect(() => {
    const stored = window.localStorage.getItem("saga-theme");
    const selected =
      stored === "light" || stored === "dark"
        ? stored
        : window.matchMedia("(prefers-color-scheme: light)").matches
          ? "light"
          : "dark";
    setTheme(selected);
    document.documentElement.dataset.theme = selected;
  }, []);

  function toggleTheme() {
    const selected = theme === "dark" ? "light" : "dark";
    setTheme(selected);
    document.documentElement.dataset.theme = selected;
    window.localStorage.setItem("saga-theme", selected);
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <Link href="/" className="brand" aria-label="Saga overview">
          <span className="brand-mark">
            <Activity size={19} />
          </span>
          <span>
            <strong>Saga</strong>
            <small>Market operations</small>
          </span>
        </Link>
        <nav className="primary-nav" aria-label="Primary navigation">
          {navigation.map(({ href, label, icon: Icon }) => {
            const active =
              href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link
                className={cn(active && "active")}
                href={href}
                key={href}
              >
                <Icon size={15} />
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="header-runtime">
          <button
            type="button"
            className="theme-toggle"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          >
            {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
          </button>
          <span className="runtime-indicator">
            <Radio size={13} />
            Disk synchronized
          </span>
          <span className="avatar">SG</span>
        </div>
      </header>
      <main>{children}</main>
      <footer className="app-footer">
        <span>Saga / evidence-first market data</span>
        <span>Arrow · Parquet · Polars · Next.js</span>
      </footer>
    </div>
  );
}
