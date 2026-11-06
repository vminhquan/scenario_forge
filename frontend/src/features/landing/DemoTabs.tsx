"use client";

import Image from "next/image";
import { AnimatePresence, motion, useInView } from "motion/react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { features } from "./content";
import { Reveal, SectionHeading, SectionDivider } from "./ui";

const DURATION = 6000;

export function DemoTabs() {
  const [active, setActive] = useState(0);
  const [paused, setPaused] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: "-120px" });
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const running = inView && !paused;

  useEffect(() => {
    if (!running) return;
    const t = setTimeout(
      () => setActive((a) => (a + 1) % features.length),
      DURATION,
    );
    return () => clearTimeout(t);
  }, [active, running]);

  const select = useCallback((i: number, focus = false) => {
    setActive(i);
    setPaused(true);
    if (focus) tabRefs.current[i]?.focus();
  }, []);

  const onKey = (e: KeyboardEvent) => {
    const n = features.length;
    if (e.key === "ArrowDown" || e.key === "ArrowRight")
      select((active + 1) % n, true);
    else if (e.key === "ArrowUp" || e.key === "ArrowLeft")
      select((active - 1 + n) % n, true);
    else return;
    e.preventDefault();
  };

  const f = features[active];

  return (
    <section id="demo" className="relative py-24 sm:py-32">
      <SectionDivider />
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading title="Các bước vận hành hệ thống" />

        <Reveal className="mt-14">
          <div
            ref={ref}
            className="grid gap-6 lg:grid-cols-[320px_1fr]"
            onMouseEnter={() => setPaused(true)}
            onMouseLeave={() => setPaused(false)}
          >
            <div
              role="tablist"
              aria-label="Tính năng"
              aria-orientation="vertical"
              onKeyDown={onKey}
              className="flex flex-col gap-2"
            >
              {features.map((item, i) => {
                const on = i === active;
                return (
                  <button
                    key={item.title}
                    ref={(el) => {
                      tabRefs.current[i] = el;
                    }}
                    role="tab"
                    id={`tab-${i}`}
                    aria-selected={on}
                    aria-controls="demo-panel"
                    tabIndex={on ? 0 : -1}
                    onClick={() => select(i)}
                    className={`relative overflow-hidden rounded-xl border p-4 text-left transition-colors duration-300 ${
                      on
                        ? "border-(--lp-line-strong) bg-white shadow-sm"
                        : "border-transparent hover:bg-black/[0.03]"
                    }`}
                  >
                    {on && (
                      <motion.span
                        layoutId="tab-glow"
                        className="absolute inset-0 -z-10 bg-gradient-to-r from-(--lp-brand)/[0.06] to-transparent"
                        transition={{
                          type: "spring",
                          stiffness: 300,
                          damping: 30,
                        }}
                      />
                    )}
                    <div className="flex items-center gap-3">
                      <span
                        className={`font-mono text-xs ${on ? "text-(--lp-sky)" : "text-(--lp-muted)"}`}
                      >
                        0{i + 1}
                      </span>
                      <span
                        className={`font-medium ${on ? "text-(--lp-fg)" : "text-(--lp-muted)"}`}
                      >
                        {item.title}
                      </span>
                    </div>
                    <AnimatePresence initial={false}>
                      {on && (
                        <motion.p
                          initial={{ height: 0, opacity: 0 }}
                          animate={{ height: "auto", opacity: 1 }}
                          exit={{ height: 0, opacity: 0 }}
                          transition={{ duration: 0.35 }}
                          className="overflow-hidden pl-7 text-sm text-(--lp-muted)"
                        >
                          <span className="block pt-2">{item.body}</span>
                        </motion.p>
                      )}
                    </AnimatePresence>
                    {on && (
                      <span className="absolute inset-x-0 bottom-0 h-0.5 bg-black/5">
                        <span
                          key={`${active}-${running}`}
                          className="lp-tab-progress block h-full bg-gradient-to-r from-(--lp-brand) to-(--lp-sky)"
                          style={{
                            animationDuration: `${DURATION}ms`,
                            animationPlayState: running ? "running" : "paused",
                          }}
                        />
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            <div
              id="demo-panel"
              role="tabpanel"
              aria-labelledby={`tab-${active}`}
              className="lp-border-beam relative overflow-hidden rounded-2xl bg-(--lp-panel) p-2"
            >
              <div className="flex items-center gap-2 px-3 pb-2 text-[11px] text-(--lp-muted)">
                <span className="size-2 rounded-full bg-black/15" />
                <span className="size-2 rounded-full bg-black/15" />
                <span className="size-2 rounded-full bg-black/15" />
                <span className="ml-3 truncate rounded-md bg-black/5 px-3 py-0.5 font-mono">
                  c4-app-065.io.vn
                </span>
              </div>
              <div className="relative aspect-[3/2] overflow-hidden rounded-xl bg-white">
                <AnimatePresence mode="popLayout" initial={false}>
                  <motion.div
                    key={f.image}
                    className="absolute inset-0"
                    initial={{ opacity: 0, scale: 1.04, filter: "blur(8px)" }}
                    animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
                    exit={{ opacity: 0, scale: 0.98 }}
                    transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
                  >
                    <Image
                      src={f.image}
                      alt={`${f.title} — ảnh từ ứng dụng`}
                      fill
                      sizes="(min-width: 1024px) 760px, 100vw"
                      className={
                        f.w / f.h > 2
                          ? "bg-black object-contain"
                          : "object-cover object-top"
                      }
                      priority={active === 0}
                    />
                  </motion.div>
                </AnimatePresence>
              </div>
              <p className="px-3 pt-3 pb-1 text-xs text-(--lp-muted)">
                Ảnh trực tiếp từ ứng dụng và phiên mô phỏng của team.
              </p>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}
