"use client";
/* eslint-disable react-hooks/set-state-in-effect */

import { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { heroPrompt } from "./content";
import type { ScenePhase } from "./RoadScene";

// Kịch bản của thẻ: gõ mô tả -> sinh 10 test case -> case 1 PASS -> case 2 FAIL (va chạm) -> thông điệp.
type Step = "typing" | "generating" | "case1" | "case2" | "check" | "safer";

const SCENE: Record<Step, ScenePhase> = {
  typing: "idle",
  generating: "idle",
  case1: "pass",
  case2: "fail",
  check: "fail",
  safer: "fail",
};
const CASE_MS = 4600; // cảnh chạy 3.6s, rồi giữ kết quả thêm ~1s để kịp đọc
// Kết quả chỉ hiện khi cảnh tới đó: PASS sau khi ego phanh xong và dừng lại, FAIL đúng lúc hai xe va chạm.
const PASS_AT_MS = 2800;
const FAIL_AT_MS = 2500;

const fade = {
  initial: { opacity: 0, y: 6 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -6 },
  transition: { duration: 0.3 },
};

export function PromptTyper({
  onScene,
}: {
  onScene: (phase: ScenePhase) => void;
}) {
  const reduce = useReducedMotion();
  const [text, setText] = useState("");
  const [step, setStep] = useState<Step>("typing");
  const [count, setCount] = useState(0);
  const [resolved, setResolved] = useState(0); // số test case đã có kết quả

  useEffect(() => {
    onScene(SCENE[step]);
  }, [step, onScene]);

  useEffect(() => {
    if (reduce) {
      setText(heroPrompt);
      setCount(10);
      setResolved(2);
      setStep("case2");
      return;
    }
    let cancelled = false;
    let timers: ReturnType<typeof setTimeout>[] = [];
    const at = (ms: number, fn: () => void) =>
      timers.push(setTimeout(() => !cancelled && fn(), ms));

    const run = () => {
      timers = [];
      setText("");
      setCount(0);
      setResolved(0);
      setStep("typing");
      let t = 300;
      for (let i = 1; i <= heroPrompt.length; i++) {
        at(t, () => setText(heroPrompt.slice(0, i)));
        t += 34 + (heroPrompt[i - 1] === " " ? 36 : 0);
      }
      t += 350;
      at(t, () => setStep("generating"));
      for (let i = 1; i <= 10; i++) at(t + i * 200, () => setCount(i));
      t += 10 * 200 + 300;
      at(t, () => setStep("case1"));
      at(t + PASS_AT_MS, () => setResolved(1));
      t += CASE_MS;
      at(t, () => setStep("case2"));
      at(t + FAIL_AT_MS, () => setResolved(2));
      t += CASE_MS;
      at(t, () => setStep("check"));
      t += 2400;
      at(t, () => setStep("safer"));
      t += 3200;
      at(t, run);
    };
    run();
    return () => {
      cancelled = true;
      timers.forEach(clearTimeout);
    };
  }, [reduce]);

  const showCases = step === "case1" || step === "case2";

  return (
    <div className="w-full rounded-2xl border border-(--lp-line-strong) bg-(--lp-ink-2)/90 p-4 shadow-2xl shadow-black/10 backdrop-blur-xl">
      <div className="flex items-center gap-2 text-[11px] font-medium tracking-wider text-(--lp-muted) uppercase">
        <span className="size-1.5 rounded-full bg-(--lp-brand-2)" /> Test Case
        Builder
      </div>
      <p className="mt-3 min-h-[2.75rem] text-[15px] leading-snug text-(--lp-fg)">
        {text}
        {step === "typing" && (
          <span className="ml-0.5 inline-block h-4 w-[2px] translate-y-0.5 animate-pulse bg-(--lp-brand-2)" />
        )}
      </p>

      <div className="mt-3 h-[76px]">
        <AnimatePresence mode="wait" initial={false}>
          {(step === "typing" || step === "generating") && (
            <motion.div key="gen" {...fade}>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-(--lp-muted)">
                <span className="rounded-full border border-(--lp-line) px-2 py-0.5">
                  Bản đồ · 12
                </span>
                <span className="rounded-full border border-(--lp-line) px-2 py-0.5">
                  Mưa
                </span>
                <span className="rounded-full border border-(--lp-line) px-2 py-0.5">
                  Nghiêm trọng
                </span>
              </div>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-black/5">
                <motion.div
                  className="h-full rounded-full bg-gradient-to-r from-(--lp-brand) to-(--lp-sky)"
                  animate={{ width: `${count * 10}%` }}
                  transition={{ type: "spring", stiffness: 120, damping: 20 }}
                />
              </div>
              <p className="mt-2 text-xs text-(--lp-muted)">
                {step === "generating" ? (
                  <>
                    Đang sinh 10 test case{" "}
                    <span className="font-mono text-(--lp-fg)">{count}/10</span>
                  </>
                ) : (
                  "Mô tả tình huống cần kiểm thử…"
                )}
              </p>
            </motion.div>
          )}

          {showCases && (
            <motion.ul key="cases" {...fade} className="space-y-2">
              <CaseRow no={1} pass done={resolved >= 1} />
              {step === "case2" && <CaseRow no={2} done={resolved >= 2} />}
            </motion.ul>
          )}

          {step === "check" && (
            <motion.p
              key="check"
              {...fade}
              className="flex h-full items-center gap-2 text-[15px] font-medium text-(--lp-fg)"
            >
              <span className="grid size-6 place-items-center rounded-full bg-(--lp-brand) text-xs text-white">
                ✓
              </span>
              Chúng tôi giúp bạn kiểm tra xe tự lái
            </motion.p>
          )}

          {step === "safer" && (
            <motion.p
              key="safer"
              {...fade}
              className="flex h-full items-center text-xl font-semibold tracking-tight"
            >
              <span className="lp-text-brand-gradient">
                An toàn hơn với Scenario Forge
              </span>
            </motion.p>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

function CaseRow({
  no,
  pass = false,
  done,
}: {
  no: number;
  pass?: boolean;
  done: boolean;
}) {
  return (
    <motion.li
      initial={{ opacity: 0, x: -8 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.3 }}
      className="flex items-center justify-between rounded-lg border border-(--lp-line) bg-white px-3 py-2 text-sm"
    >
      <span className="min-w-0 truncate text-(--lp-fg)">
        Test case {no}
        {done && (
          <span className="ml-2 hidden text-xs text-(--lp-muted) sm:inline">
            {pass ? "phanh kịp" : "không kịp phanh"}
          </span>
        )}
      </span>
      <AnimatePresence mode="wait" initial={false}>
        {done ? (
          <motion.span
            key="result"
            initial={{ opacity: 0, scale: 0.6 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ type: "spring", stiffness: 420, damping: 18 }}
            className={`shrink-0 rounded-full px-2 py-0.5 font-mono text-xs font-semibold whitespace-nowrap ${
              pass
                ? "bg-(--lp-pass)/10 text-(--lp-pass)"
                : "bg-(--lp-fail)/10 text-(--lp-fail)"
            }`}
          >
            {pass ? "PASS" : "FAIL · va chạm"}
          </motion.span>
        ) : (
          <motion.span
            key="running"
            exit={{ opacity: 0 }}
            className="flex shrink-0 items-center gap-1.5 text-xs whitespace-nowrap text-(--lp-muted)"
          >
            <span className="size-1.5 animate-pulse rounded-full bg-(--lp-brand-2)" />
            Đang chạy…
          </motion.span>
        )}
      </AnimatePresence>
    </motion.li>
  );
}
