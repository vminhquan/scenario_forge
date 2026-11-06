// Cảnh minh họa (không phải footage): xe máy tạt đầu ô tô ego dưới trời mưa.
// phase "pass": ego phanh kịp; "fail": ego không phanh kịp và va chạm. Đổi phase là chạy lại cảnh (key).
// Animation viết bằng CSS keyframes trong landing.css để không tốn JS.

export type ScenePhase = "idle" | "pass" | "fail";

const DROPS = Array.from({ length: 46 }, (_, i) => {
  const r = (n: number) =>
    (((Math.sin(i * 12.9898 + n * 78.233) * 43758.5453) % 1) + 1) % 1;
  return {
    x: Math.round(r(1) * 380),
    len: 10 + Math.round(r(2) * 14),
    delay: -Math.round(r(3) * 90) / 100,
    dur: Math.round(60 + r(4) * 50) / 100,
  };
});

export function RoadScene({ phase }: { phase: ScenePhase }) {
  return (
    <svg
      viewBox="0 0 360 480"
      className="h-full w-full"
      role="img"
      aria-label="Minh họa: xe máy tạt đầu ô tô khi trời mưa"
    >
      <defs>
        <linearGradient id="road" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#0b1322" />
          <stop offset="1" stopColor="#141e30" />
        </linearGradient>
        <linearGradient id="beam" x1="0" x2="0" y1="1" y2="0">
          <stop offset="0" stopColor="#cfe6ff" stopOpacity="0.35" />
          <stop offset="1" stopColor="#cfe6ff" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="moto-glow">
          <stop offset="0" stopColor="#f5b83d" stopOpacity="0.55" />
          <stop offset="1" stopColor="#f5b83d" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="impact">
          <stop offset="0" stopColor="#fff7ed" />
          <stop offset="0.35" stopColor="#f97316" stopOpacity="0.9" />
          <stop offset="1" stopColor="#ef4444" stopOpacity="0" />
        </radialGradient>
        <clipPath id="frame">
          <rect width="360" height="480" />
        </clipPath>
      </defs>

      <g clipPath="url(#frame)">
        <rect width="360" height="480" fill="#070d19" />
        <rect x="60" width="240" height="480" fill="url(#road)" />
        <line
          x1="60"
          x2="60"
          y1="0"
          y2="480"
          stroke="#e5edf8"
          strokeOpacity=".55"
          strokeWidth="2"
        />
        <line
          x1="300"
          x2="300"
          y1="0"
          y2="480"
          stroke="#e5edf8"
          strokeOpacity=".55"
          strokeWidth="2"
        />

        {/* vạch chia làn chạy liên tục; dừng lại khi va chạm */}
        <g
          className={
            phase === "fail" ? "lp-road-dash lp-road-stop" : "lp-road-dash"
          }
          key={`dash-${phase}`}
        >
          {Array.from({ length: 12 }, (_, i) => (
            <g key={i}>
              <rect
                x="139"
                y={i * 48 - 48}
                width="2"
                height="24"
                fill="#e5edf8"
                opacity=".45"
              />
              <rect
                x="219"
                y={i * 48 - 48}
                width="2"
                height="24"
                fill="#e5edf8"
                opacity=".45"
              />
            </g>
          ))}
        </g>

        {/* các tác nhân: key theo phase để keyframes chạy lại từ đầu */}
        <g key={phase} className={`lp-scene lp-scene-${phase}`}>
          {phase !== "idle" && (
            <path
              d={
                phase === "pass"
                  ? "M100 500 L100 300 C100 250 180 240 180 200 L180 -20"
                  : "M100 500 L100 340 C100 310 176 300 176 280"
              }
              fill="none"
              stroke="#f5b83d"
              strokeOpacity=".35"
              strokeWidth="1.5"
              strokeDasharray="4 6"
            />
          )}

          {/* ego */}
          <g className="lp-ego">
            <polygon
              points="-16,-34 16,-34 40,-150 -40,-150"
              fill="url(#beam)"
            />
            <rect
              x="-18"
              y="-34"
              width="36"
              height="68"
              rx="9"
              fill="#1d5fd1"
            />
            <rect
              x="-13"
              y="-20"
              width="26"
              height="16"
              rx="3"
              fill="#0a1d3d"
              opacity=".85"
            />
            <rect
              x="-13"
              y="12"
              width="26"
              height="12"
              rx="3"
              fill="#0a1d3d"
              opacity=".7"
            />
            <rect
              x="-15"
              y="-34"
              width="8"
              height="3"
              rx="1.5"
              fill="#e8f3ff"
            />
            <rect x="7" y="-34" width="8" height="3" rx="1.5" fill="#e8f3ff" />
            <g className="lp-brake-light">
              <rect
                x="-16"
                y="31"
                width="9"
                height="3"
                rx="1.5"
                fill="#ff3b3b"
              />
              <rect x="7" y="31" width="9" height="3" rx="1.5" fill="#ff3b3b" />
              <ellipse
                cx="0"
                cy="40"
                rx="26"
                ry="8"
                fill="#ff3b3b"
                opacity=".25"
              />
            </g>
            <text
              y="56"
              textAnchor="middle"
              fill="#9fc0ff"
              fontSize="9"
              fontFamily="ui-monospace, monospace"
            >
              ego
            </text>
          </g>

          {/* xe máy */}
          {phase !== "idle" && (
            <g className="lp-moto">
              <g className="lp-moto-body">
                <circle r="26" fill="url(#moto-glow)" />
                <rect
                  x="-5"
                  y="-16"
                  width="10"
                  height="32"
                  rx="5"
                  fill="#f5b83d"
                />
                <circle
                  r="5.5"
                  fill="#1a1205"
                  stroke="#f5b83d"
                  strokeWidth="1.5"
                />
              </g>
              <text
                x="12"
                y="4"
                fill="#f5b83d"
                fontSize="9"
                fontFamily="ui-monospace, monospace"
              >
                motorcycle
              </text>
            </g>
          )}

          {/* va chạm */}
          {phase === "fail" && (
            <g className="lp-impact" transform="translate(172 294)">
              <circle className="lp-impact-burst" r="30" fill="url(#impact)" />
              <circle
                className="lp-impact-ring"
                r="20"
                fill="none"
                stroke="#ef4444"
                strokeWidth="2"
              />
              <path
                className="lp-impact-burst"
                d="M0 -24 L5 -8 L20 -14 L9 -2 L24 6 L7 6 L10 22 L0 10 L-10 22 L-7 6 L-24 6 L-9 -2 L-20 -14 L-5 -8 Z"
                fill="#fde047"
                fillOpacity=".85"
              />
            </g>
          )}

          {/* kết quả */}
          {phase !== "idle" && (
            <g className="lp-result">
              <rect
                x={phase === "pass" ? 104 : 96}
                y="16"
                width={phase === "pass" ? 152 : 168}
                height="28"
                rx="14"
                fill={phase === "pass" ? "#062814" : "#2a0b0e"}
                stroke={phase === "pass" ? "#22c55e" : "#ef4444"}
                strokeOpacity=".8"
              />
              <circle
                cx={phase === "pass" ? 121 : 113}
                cy="30"
                r="4"
                fill={phase === "pass" ? "#22c55e" : "#ef4444"}
              />
              <text
                x={phase === "pass" ? 133 : 125}
                y="34.5"
                fill={phase === "pass" ? "#bbf7d0" : "#fecaca"}
                fontSize="12"
                fontWeight="700"
              >
                {phase === "pass" ? "PASS · tránh được" : "FAIL · va chạm"}
              </text>
            </g>
          )}
        </g>

        {/* mưa */}
        <g stroke="#bcd6ff" strokeWidth="1" strokeLinecap="round">
          {DROPS.map((d, i) => (
            <line
              key={i}
              className="lp-rain-drop"
              x1={d.x}
              x2={d.x - 3}
              y1="0"
              y2={d.len}
              strokeOpacity=".5"
              style={{
                animationDelay: `${d.delay}s`,
                animationDuration: `${d.dur}s`,
              }}
            />
          ))}
        </g>
      </g>
    </svg>
  );
}
