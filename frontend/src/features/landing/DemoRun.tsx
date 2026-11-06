"use client";

import { motion } from "motion/react";
import { demoRun } from "./content";
import { Reveal, SectionHeading, SectionDivider } from "./ui";

export function DemoRun() {
  const total = demoRun.results.pass + demoRun.results.fail;
  const failAt = new Set<number>(demoRun.results.failAt);
  const cells = Array.from({ length: total }, (_, i) => (failAt.has(i) ? "fail" : "pass"));

  return (
    <section className="relative py-24 sm:py-32">
      <SectionDivider />
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading title={ 
          <>
          <div>Một mô tả, 30 test case, chạy trên</div>
          <span className="lp-text-brand-gradient">CARLA</span>
          </>
        }
        />

        <div className="mt-14 grid gap-4 lg:grid-cols-[1fr_1.1fr]">
          <div className="grid grid-cols-2 gap-4">
            {demoRun.stats.map((s, i) => (
              <Reveal
                key={s.note}
                delay={i * 0.08}
                className="flex flex-col justify-between gap-6 rounded-2xl border border-(--lp-line) bg-gradient-to-b from-white to-transparent p-6"
              >
                <p className="text-sm text-(--lp-muted)">{s.note}</p>
                <p className="flex items-baseline gap-1.5">
                  <span className="text-5xl font-semibold tracking-tight text-(--lp-fg) sm:text-6xl">
                    {s.big}
                  </span>
                  <span className="text-sm text-(--lp-sky)">{s.small}</span>
                </p>
              </Reveal>
            ))}
          </div>

          <Reveal
            delay={0.15}
            className="lp-border-beam rounded-2xl bg-(--lp-panel) p-6 sm:p-8"
          >
            <div className="flex items-center justify-between text-sm">
              <span className="font-medium text-(--lp-fg)">
                Kết quả phiên chạy
              </span>
              <span className="font-mono text-xs text-(--lp-muted)">
                <span className="text-(--lp-pass)">
                  {demoRun.results.pass} Pass
                </span>{" "}
                ·{" "}
                <span className="text-(--lp-fail)">
                  {demoRun.results.fail} Fail
                </span>
              </span>
            </div>
            <div className="mt-6 grid grid-cols-6 gap-1.5 sm:grid-cols-10 sm:gap-2">
              {cells.map((c, i) => (
                <motion.div
                  key={i}
                  initial={{ opacity: 0, scale: 0.6, rotateX: 60 }}
                  whileInView={{ opacity: 1, scale: 1, rotateX: 0 }}
                  viewport={{ once: true, margin: "-60px" }}
                  transition={{
                    type: "spring",
                    stiffness: 200,
                    damping: 16,
                    delay: 0.2 + i * 0.03,
                  }}
                  role="img"
                  aria-label={`Ca ${i + 1}: ${c === "pass" ? "Pass" : "Fail"}`}
                  className={`grid aspect-square place-items-center rounded-lg border ${
                    c === "pass"
                      ? "border-(--lp-pass)/30 bg-(--lp-pass)/10 text-(--lp-pass)"
                      : "border-(--lp-fail)/50 bg-(--lp-fail)/15 text-(--lp-fail) shadow-[0_0_16px_-4px_rgba(239,68,68,0.6)]"
                  }`}
                >
                  <svg aria-hidden viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                    {c === "pass" ? <path d="M3.5 8.5l3 3 6-7" /> : <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" />}
                  </svg>
                </motion.div>
              ))}
            </div>
            <p className="mt-4 flex items-center gap-2 text-xs text-(--lp-fail)">
              <span className="size-1.5 animate-pulse rounded-full bg-(--lp-fail)" />
              {demoRun.failNote}
            </p>
            <div className="mt-6 border-t border-(--lp-line) pt-5">
              <p className="text-xs text-(--lp-muted)">
                Bản đồ có kết quả trong lượt chạy
              </p>
              <ul className="mt-3 flex flex-wrap gap-2">
                {demoRun.maps.map((m, i) => (
                  <motion.li
                    key={m}
                    initial={{ opacity: 0, y: 6 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true }}
                    transition={{ delay: 1 + i * 0.06 }}
                    className="rounded-full border border-(--lp-line) bg-white px-3 py-1 font-mono text-xs text-(--lp-fg)"
                  >
                    {m}
                  </motion.li>
                ))}
              </ul>
            </div>
          </Reveal>
        </div>
      </div>
    </section>
  );
}
