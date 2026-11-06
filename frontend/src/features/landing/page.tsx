"use client";

import { MotionConfig } from "motion/react";

import { Cta, Footer } from "./Cta";
import { DemoRun } from "./DemoRun";
import { DemoTabs } from "./DemoTabs";
import { Hero } from "./Hero";
import { Nav } from "./Nav";
import { Pipeline } from "./Pipeline";
import "./landing.css";

export function LandingPage() {
  return (
    <MotionConfig reducedMotion="user">
      <div className="lp">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:rounded-full focus:bg-(--lp-fg) focus:px-4 focus:py-2 focus:text-white"
        >
          Đến nội dung chính
        </a>
        <Nav />
        <main id="main">
          <Hero />
          <Pipeline />
          <DemoRun />
          <DemoTabs />
          <Cta />
        </main>
        <Footer />
      </div>
    </MotionConfig>
  );
}
