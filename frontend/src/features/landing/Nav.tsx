"use client";

import { useEffect, useState } from "react";
import { AnimatePresence, motion, useScroll, useSpring } from "motion/react";
import { useSession } from "@/shared/auth/session-context";
import { projectPath } from "@/shared/ui/project-path";
import { links, nav } from "./content";

export function Nav() {
  const { session } = useSession();
  // Đã đăng nhập: CTA đưa thẳng vào ứng dụng thay vì trang đăng nhập.
  const appHref = session
    ? session.active_project
      ? projectPath(session.active_project.id, "/dashboard")
      : "/projects"
    : links.app;
  const appLabel = session ? "Mở ứng dụng" : "Đăng nhập";
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const { scrollYProgress } = useScroll();
  const progress = useSpring(scrollYProgress, { stiffness: 200, damping: 30 });

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={`fixed inset-x-0 top-0 z-50 transition-colors duration-300 ${
        scrolled || open
          ? "border-b border-(--lp-line) bg-(--lp-ink)/75 backdrop-blur-xl"
          : "border-b border-transparent"
      }`}
    >
      <nav
        className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6"
        aria-label="Chính"
      >
        <a
          href="#top"
          className="flex items-center"
          aria-label="Scenario Forge — về đầu trang"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/landing/logo-lockup.svg"
            alt="Scenario Forge"
            className="h-7 w-auto"
          />
        </a>
        <ul className="hidden items-center gap-1 md:flex">
          {nav.map((n) => (
            <li key={n.href}>
              <a
                href={n.href}
                className="rounded-full px-3 py-2 text-sm text-(--lp-muted) transition-colors hover:text-black"
              >
                {n.label}
              </a>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-2">
          <a
            href={appHref}
            className="hidden h-9 items-center rounded-lg bg-(--lp-fg) px-4 text-sm font-medium text-white transition hover:bg-black/80 sm:inline-flex"
          >
            {appLabel}
          </a>
          <button
            type="button"
            className="inline-flex size-9 items-center justify-center rounded-full border border-(--lp-line) text-(--lp-fg) md:hidden"
            aria-expanded={open}
            aria-controls="mobile-menu"
            aria-label={open ? "Đóng menu" : "Mở menu"}
            onClick={() => setOpen((v) => !v)}
          >
            <svg
              width="16"
              height="16"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
            >
              {open ? (
                <path d="M3 3l10 10M13 3L3 13" />
              ) : (
                <path d="M2 5h12M2 11h12" />
              )}
            </svg>
          </button>
        </div>
      </nav>
      <AnimatePresence>
        {open && (
          <motion.ul
            id="mobile-menu"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden px-4 md:hidden"
          >
            {nav.map((n) => (
              <li key={n.href}>
                <a
                  href={n.href}
                  onClick={() => setOpen(false)}
                  className="block border-b border-(--lp-line) py-3 text-(--lp-fg)"
                >
                  {n.label}
                </a>
              </li>
            ))}
            <li className="py-4">
              <a
                href={appHref}
                className="flex h-11 items-center justify-center rounded-lg bg-(--lp-fg) font-medium text-white"
              >
                {session ? "Mở ứng dụng" : "Đăng nhập ứng dụng"}
              </a>
            </li>
          </motion.ul>
        )}
      </AnimatePresence>
      <motion.div
        aria-hidden
        className="absolute inset-x-0 bottom-0 h-px origin-left bg-gradient-to-r from-(--lp-brand) via-(--lp-sky) to-(--lp-brand-2)"
        style={{ scaleX: progress }}
      />
    </header>
  );
}
