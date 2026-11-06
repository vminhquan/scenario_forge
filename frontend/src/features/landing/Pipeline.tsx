"use client";

import { motion, useMotionValueEvent, useScroll, useSpring, type MotionValue } from "motion/react";
import { useRef, useState } from "react";

import { Icon } from "@/shared/ui/icons";
import { pipeline } from "./content";
import { SectionHeading, SectionDivider } from "./ui";

function PipelineStep({
  step: s,
  index,
  at,
  fill,
}: {
  step: (typeof pipeline)[number];
  index: number;
  at: number;
  fill: MotionValue<number>;
}) {
  const [reached, setReached] = useState(false);
  // Chừa 2% để số sáng lên ngay khi đường vừa chạm tới vòng tròn.
  useMotionValueEvent(fill, "change", (v) => setReached(v >= at - 0.02));

  return (
    <motion.li
      initial={{ opacity: 0, y: 20 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{
        duration: 0.6,
        delay: index * 0.1,
        ease: [0.22, 1, 0.36, 1],
      }}
      className="flex items-start gap-4 md:flex-col md:items-center md:text-center"
    >
      <span
        className={`relative grid size-12 shrink-0 place-items-center rounded-full border font-mono text-xs shadow-[0_0_0_6px_var(--lp-ink)] transition-colors duration-300 ${
          reached
            ? "border-(--lp-sky) bg-(--lp-sky) font-semibold text-white"
            : "border-(--lp-line-strong) bg-(--lp-ink) text-(--lp-sky)"
        }`}
      >
        <motion.span
          aria-hidden
          className="absolute inset-0 rounded-full border border-(--lp-sky)/60"
          initial={{ scale: 1, opacity: 0 }}
          whileInView={{ scale: [1, 1.5], opacity: [0.8, 0] }}
          viewport={{ once: true }}
          transition={{ duration: 1.2, delay: 0.3 + index * 0.15 }}
        />
        {s.k}
      </span>
      <div className="pt-1 md:pt-3">
        <p className="font-medium text-(--lp-fg)">{s.title}</p>
        <p className="mt-1 text-sm text-(--lp-muted)">{s.body}</p>
      </div>
    </motion.li>
  );
}

export function Pipeline() {
  const ref = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({
    target: ref,
    offset: ["start 80%", "end 55%"],
  });
  const fill = useSpring(scrollYProgress, { stiffness: 90, damping: 22 });

  return (
    <section id="quy-trinh" className="relative py-24 sm:py-32">
      <SectionDivider />
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading
          title={
            <>
              Một mô tả
              <Icon
                name="arrowRight"
                strokeWidth={2}
                className="mx-[0.25em] inline-block size-[0.75em] align-[-0.04em] text-(--lp-muted)"
              />
              <span className="lp-text-brand-gradient">Một bộ kiểm thử</span>
            </>
          }
        />

        <div ref={ref} className="relative mt-16">
          {/* đường nối: ngang trên desktop, dọc trên mobile */}
          <div
            aria-hidden
            className="absolute top-6 right-[8%] left-[8%] hidden h-px bg-(--lp-line-strong) md:block"
          >
            <motion.div
              className="h-full origin-left bg-gradient-to-r from-(--lp-brand) via-(--lp-sky) to-(--lp-brand-2)"
              style={{ scaleX: fill }}
            />
          </div>
          <div
            aria-hidden
            className="absolute top-0 bottom-0 left-6 w-px bg-(--lp-line-strong) md:hidden"
          >
            <motion.div
              className="w-full origin-top bg-gradient-to-b from-(--lp-brand) via-(--lp-sky) to-(--lp-brand-2)"
              style={{ scaleY: fill, height: "100%" }}
            />
          </div>

          <ol className="relative grid gap-8 md:grid-cols-6 md:gap-4">
            {pipeline.map((s, i) => (
              <PipelineStep
                key={s.k}
                step={s}
                index={i}
                // Vị trí của bước trên đường nối (0 → 1): đường tô tới đâu, số tô đậm tới đó.
                at={i / (pipeline.length - 1)}
                fill={fill}
              />
            ))}
          </ol>
        </div>

      </div>
    </section>
  );
}
