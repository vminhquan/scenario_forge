"use client";

import {
  motion,
  useMotionTemplate,
  useMotionValue,
  useSpring,
  useTransform,
} from "motion/react";
import { useState, type PointerEvent } from "react";
import { links } from "./content";
import { PromptTyper } from "./PromptTyper";
import { RoadScene, type ScenePhase } from "./RoadScene";
import { ButtonLink } from "./ui";

const ease = [0.22, 1, 0.36, 1] as const;
const headline = ["Hệ thống AI", "Kiểm thử xe tự lái"].map((line) =>
  line.split(" "),
);

export function Hero() {
  const [scene, setScene] = useState<ScenePhase>("idle");
  const mx = useMotionValue(0.5);
  const my = useMotionValue(0.5);
  const rx = useSpring(useTransform(my, [0, 1], [6, -6]), {
    stiffness: 120,
    damping: 18,
  });
  const ry = useSpring(useTransform(mx, [0, 1], [-8, 8]), {
    stiffness: 120,
    damping: 18,
  });
  const glowX = useTransform(mx, (v) => `${v * 100}%`);
  const glowY = useTransform(my, (v) => `${v * 100}%`);
  const glow = useMotionTemplate`radial-gradient(420px circle at ${glowX} ${glowY}, rgba(76,141,255,0.14), transparent 60%)`;

  const onMove = (e: PointerEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    mx.set((e.clientX - r.left) / r.width);
    my.set((e.clientY - r.top) / r.height);
  };

  return (
    <section
      id="top"
      onPointerMove={onMove}
      className="relative overflow-hidden pt-28 pb-20 sm:pt-36 md:pb-28"
    >
      <div aria-hidden className="lp-bg-grid absolute inset-0" />
      <div aria-hidden className="lp-spotlight absolute inset-0" />
      <motion.div
        aria-hidden
        className="absolute inset-0"
        style={{ background: glow }}
      />

      <div className="relative mx-auto grid max-w-6xl items-center gap-14 px-4 sm:px-6 lg:grid-cols-[1.05fr_1fr]">
        <div>
          <motion.p
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.05, ease }}
            className="text-lg font-semibold tracking-tight text-(--lp-sky)"
          >
            Scenario Forge
          </motion.p>
          <h1 className="mt-2 text-4xl leading-[1.05] font-semibold tracking-tight sm:text-5xl lg:text-6xl">
            <span className="sr-only">Hệ thống AI. Kiểm thử xe tự lái </span>
            <span aria-hidden>
              {headline.map((words, line) => (
                <span key={line} className="block">
                  {words.map((w, i) => (
                    <motion.span
                      key={i}
                      className="lp-text-gradient inline-block pr-[0.25em] pb-[0.08em]"
                      initial={{ opacity: 0, y: 28, filter: "blur(10px)" }}
                      animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                      transition={{
                        duration: 0.7,
                        delay: 0.12 + (line * 3 + i) * 0.07,
                        ease,
                      }}
                    >
                      {w}
                    </motion.span>
                  ))}
                </span>
              ))}
            </span>
            <motion.span
              className="mt-1 block text-3xl sm:text-4xl lg:text-[2.75rem]"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.55, ease }}
            >
              <span className="lp-text-brand-gradient">Tình huống đa dạng</span>
              <br />
              <span className="lp-text-brand-gradient">Tránh xa tai nạn</span>
            </motion.span>
          </h1>
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.9, ease }}
            className="mt-8 flex flex-wrap gap-3"
          >
            <ButtonLink href={links.app}>Bắt đầu ngay</ButtonLink>
          </motion.div>
          <motion.p
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.8, delay: 1 }}
            className="mt-5 flex items-center gap-2 text-sm font-medium text-(--lp-fg)"
          >
            <span
              aria-hidden
              className="grid size-5 shrink-0 place-items-center rounded-full bg-(--lp-pass)/12 text-(--lp-pass)"
            >
              <svg viewBox="0 0 16 16" className="size-3" fill="none" stroke="currentColor" strokeWidth="2.2">
                <path d="M3.5 8.5l3 3 6-7" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </span>
            Đáp ứng tiêu chuẩn ISO 34505:2025 về tiêu chuẩn xe tự lái
          </motion.p>
          <motion.ul
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 1, delay: 1.1 }}
            className="mt-10 flex flex-wrap gap-x-6 gap-y-2 text-xs text-(--lp-muted)"
          >
            {[
              "OpenSCENARIO 1.0 (.xosc)",
              "ISO 34505:2025",
              "CARLA 0.9.15 / 0.9.16",
            ].map((t) => (
              <li key={t} className="flex items-center gap-2">
                <span className="size-1 rounded-full bg-(--lp-sky)" /> {t}
              </li>
            ))}
          </motion.ul>
        </div>

        <motion.div
          initial={{ opacity: 0, scale: 0.94, y: 30 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          transition={{ duration: 1, delay: 0.3, ease }}
          style={{ perspective: 1200 }}
          className="relative mx-auto w-full max-w-md"
        >
          <motion.div style={{ rotateX: rx, rotateY: ry }} className="relative">
            <div className="lp-border-beam rounded-3xl bg-(--lp-panel)/60 p-2 shadow-[0_30px_80px_-30px_rgba(0,0,0,0.25)]">
              <div className="flex items-center justify-between px-3 pt-1 pb-2 text-[11px] text-(--lp-muted)">
                <span className="flex items-center gap-1.5">
                  <span className="size-2 rounded-full bg-black/15" />
                  <span className="size-2 rounded-full bg-black/15" />
                  <span className="size-2 rounded-full bg-black/15" />
                </span>
              </div>
              <div className="aspect-[3/4] overflow-hidden rounded-2xl border border-(--lp-line)">
                <RoadScene phase={scene} />
              </div>
            </div>
            <div
              className="absolute -bottom-10 -left-4 w-[88%] sm:-left-14 sm:w-[82%]"
              style={{ transform: "translateZ(60px)" }}
            >
              <PromptTyper onScene={setScene} />
            </div>
          </motion.div>
        </motion.div>
      </div>
    </section>
  );
}
