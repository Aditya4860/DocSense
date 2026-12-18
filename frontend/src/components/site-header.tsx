"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/utils";

// The Evaluation page carries the charting library; prefetching it would slow the chat page.
const NAV_ITEMS: ReadonlyArray<{ href: string; label: string; prefetch?: false }> = [
  { href: "/", label: "Chat" },
  { href: "/documents", label: "Documents" },
  { href: "/eval", label: "Evaluation", prefetch: false },
];

const GITHUB_URL = process.env.NEXT_PUBLIC_GITHUB_URL;

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

export function SiteHeader() {
  const pathname = usePathname();
  const router = useRouter();

  // Ctrl+K starts a new chat from any page (the chat page handles it itself).
  useEffect(() => {
    if (pathname === "/") return;
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        router.push("/");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [pathname, router]);

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b px-3 sm:gap-6 sm:px-4 lg:px-6">
      <Link href="/" aria-label="DocSense home" className="flex items-center gap-2 font-semibold tracking-tight">
        <span aria-hidden className="text-primary">
          ◆
        </span>
        <span className="hidden sm:inline">DocSense</span>
      </Link>
      <nav aria-label="Main" className="flex items-center gap-1">
        {NAV_ITEMS.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            prefetch={item.prefetch}
            aria-current={isActive(pathname, item.href) ? "page" : undefined}
            className={cn(
              "rounded-md px-2 py-1.5 text-muted-foreground transition-colors hover:text-foreground sm:px-3",
              "focus-visible:ring-ring/50 outline-none focus-visible:ring-3",
              isActive(pathname, item.href) && "bg-accent text-foreground",
            )}
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <div className="ml-auto flex items-center gap-1">
        <ThemeToggle />
        {GITHUB_URL ? (
          <a
            href={GITHUB_URL}
            target="_blank"
            rel="noreferrer"
            className="rounded-md px-3 py-1.5 text-muted-foreground hover:text-foreground"
          >
            GitHub
          </a>
        ) : null}
      </div>
    </header>
  );
}
