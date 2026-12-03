import React from "react";
import { AbsoluteFill, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { UtlyzeReceiptsProps } from "../types";

const PALETTE = {
  obsidian: "#06070A",
  ink: "#F4F6F9",
  cobalt: "#3B7BFF",
  ember: "#FF5A36",
  ash: "#11141B",
  fogLine: "rgba(244, 246, 249, 0.16)",
  muted: "#A8B0BF",
};

const MorseDot: React.FC<{ startFrame: number }> = ({ startFrame }) => {
  const frame = useCurrentFrame();
  const rel = frame - startFrame;
  // Deterministic Morse pulse for "AI" (.- ..) at 30fps, then solid hold
  const lit =
    rel < 0 ||
    (rel >= 6 && rel < 10) ||
    (rel >= 13 && rel < 22) ||
    (rel >= 28 && rel < 32) ||
    rel >= 35;

  return (
    <span
      style={{
        display: "inline-block",
        width: 24,
        height: 24,
        borderRadius: 999,
        marginLeft: 8,
        backgroundColor: PALETTE.cobalt,
        opacity: lit ? 1 : 0.2,
      }}
    />
  );
};

export const UtlyzeReceiptsShort: React.FC<UtlyzeReceiptsProps> = ({
  pillarBadge,
  seriesNumber,
  hookHeadline,
  mythClaim,
  receiptLabel,
  receiptValue,
  receiptSource,
  saveSteps,
  handle,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const hookPunch = spring({ frame, fps, config: { damping: 18, stiffness: 220 } });
  const strikeProgress = interpolate(frame, [105, 111], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const receiptSlide = interpolate(frame, [114, 130], [60, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const receiptOpacity = interpolate(frame, [114, 126], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Universal 9:16 safe zone: x: 80..888 (width 808), y: 288..1248
  return (
    <AbsoluteFill
      style={{
        backgroundColor: PALETTE.obsidian,
        color: PALETTE.ink,
        fontFamily: "'Atkinson Hyperlegible Next', system-ui, sans-serif",
      }}
    >
      {/* 0s - 3s: HookFrame */}
      <Sequence from={0} durationInFrames={90}>
        <div
          style={{
            position: "absolute",
            left: 80,
            top: 288,
            width: 808,
            display: "flex",
            flexDirection: "column",
            gap: 28,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div
              style={{
                backgroundColor: PALETTE.cobalt,
                color: PALETTE.ink,
                padding: "10px 22px",
                borderRadius: 6,
                fontFamily: "'Atkinson Hyperlegible Mono', monospace",
                fontWeight: 700,
                fontSize: 28,
                letterSpacing: "0.06em",
                textTransform: "uppercase",
              }}
            >
              {pillarBadge}
            </div>
            <div
              style={{
                color: PALETTE.muted,
                fontFamily: "'Atkinson Hyperlegible Mono', monospace",
                fontSize: 28,
                fontWeight: 600,
              }}
            >
              {seriesNumber}
            </div>
          </div>

          <h1
            style={{
              margin: 0,
              fontFamily: "'Newsreader', Georgia, serif",
              fontStyle: "italic",
              fontWeight: 600,
              fontSize: 88,
              lineHeight: 1.08,
              transform: `scale(${0.96 + hookPunch * 0.04})`,
              transformOrigin: "left top",
            }}
          >
            {hookHeadline}
          </h1>

          <div
            style={{
              backgroundColor: PALETTE.ash,
              border: `1px solid ${PALETTE.fogLine}`,
              borderRadius: 14,
              padding: "26px 30px",
            }}
          >
            <div
              style={{
                fontFamily: "'Atkinson Hyperlegible Mono', monospace",
                fontSize: 22,
                color: PALETTE.cobalt,
                marginBottom: 10,
              }}
            >
              4K RAW DISPLAY · REDACTION SHIELD ON
            </div>
            <div style={{ fontSize: 32, fontWeight: 600, lineHeight: 1.3 }}>
              Notifications, sidebars, and browser tabs masked automatically.
            </div>
          </div>
        </div>
      </Sequence>

      {/* 3s - 7s: MythStrike */}
      <Sequence from={90} durationInFrames={120}>
        <div
          style={{
            position: "absolute",
            left: 80,
            top: 288,
            width: 808,
            display: "flex",
            flexDirection: "column",
            gap: 30,
          }}
        >
          <div
            style={{
              alignSelf: "flex-start",
              backgroundColor: PALETTE.ember,
              color: PALETTE.obsidian,
              padding: "10px 22px",
              borderRadius: 6,
              fontFamily: "'Atkinson Hyperlegible Mono', monospace",
              fontWeight: 700,
              fontSize: 28,
            }}
          >
            MYTH ✕
          </div>

          <div
            style={{
              position: "relative",
              backgroundColor: PALETTE.ash,
              border: "1px solid rgba(255, 90, 54, 0.45)",
              borderRadius: 14,
              padding: "28px 30px",
            }}
          >
            <div
              style={{
                fontFamily: "'Newsreader', Georgia, serif",
                fontStyle: "italic",
                fontWeight: 600,
                fontSize: 62,
                lineHeight: 1.15,
                opacity: 1 - strikeProgress * 0.5,
              }}
            >
              {mythClaim}
            </div>
            <div
              style={{
                position: "absolute",
                left: 24,
                right: 24,
                top: "50%",
                height: 8,
                borderRadius: 4,
                backgroundColor: PALETTE.ember,
                transform: `scaleX(${strikeProgress})`,
                transformOrigin: "left center",
              }}
            />
          </div>

          <div
            style={{
              backgroundColor: PALETTE.ash,
              border: `2px solid ${PALETTE.cobalt}`,
              borderRadius: 14,
              padding: "28px 32px",
              transform: `translateY(${receiptSlide}px)`,
              opacity: receiptOpacity,
            }}
          >
            <div
              style={{
                fontFamily: "'Atkinson Hyperlegible Mono', monospace",
                fontSize: 22,
                color: PALETTE.cobalt,
                marginBottom: 10,
              }}
            >
              {receiptLabel}
            </div>
            <div
              style={{
                fontFamily: "'Atkinson Hyperlegible Mono', monospace",
                fontSize: 108,
                fontWeight: 700,
                color: PALETTE.cobalt,
                lineHeight: 1.0,
              }}
            >
              {receiptValue}
            </div>
            <div style={{ fontSize: 32, fontWeight: 600, marginTop: 12 }}>{receiptSource}</div>
          </div>
        </div>
      </Sequence>

      {/* 7s - 14s: SaveCard (Instagram 1:1 / 3:4 safe cover friendly) */}
      <Sequence from={210} durationInFrames={210}>
        <div
          style={{
            position: "absolute",
            left: 80,
            top: 320,
            width: 808,
            backgroundColor: PALETTE.ash,
            border: `1px solid ${PALETTE.fogLine}`,
            borderRadius: 16,
            padding: "40px 38px",
            display: "flex",
            flexDirection: "column",
            gap: 24,
          }}
        >
          <div
            style={{
              fontFamily: "'Atkinson Hyperlegible Mono', monospace",
              fontSize: 24,
              color: PALETTE.cobalt,
            }}
          >
            SCREENSHOT THIS · SAVECARD
          </div>
          <div
            style={{
              fontFamily: "'Newsreader', Georgia, serif",
              fontStyle: "italic",
              fontWeight: 600,
              fontSize: 64,
              lineHeight: 1.1,
            }}
          >
            Daily 5-video workflow
          </div>
          {saveSteps.map((step, idx) => (
            <div
              key={idx}
              style={{
                backgroundColor: PALETTE.obsidian,
                borderLeft: `5px solid ${PALETTE.cobalt}`,
                borderRadius: 8,
                padding: "20px 24px",
                fontSize: 32,
                fontWeight: 700,
              }}
            >
              {step}
            </div>
          ))}
        </div>
      </Sequence>

      {/* 14s - 18s: EndLockup with Utlyze Morse Dot */}
      <Sequence from={420} durationInFrames={120}>
        <div
          style={{
            position: "absolute",
            left: 80,
            top: 660,
            width: 808,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 24,
          }}
        >
          <div
            style={{
              fontFamily: "'Newsreader', Georgia, serif",
              fontSize: 124,
              fontWeight: 500,
              display: "flex",
              alignItems: "baseline",
            }}
          >
            <span>Utlyze</span>
            <MorseDot startFrame={432} />
          </div>
          <div
            style={{
              fontFamily: "'Atkinson Hyperlegible Mono', monospace",
              fontSize: 28,
              color: PALETTE.muted,
            }}
          >
            {handle}
          </div>
        </div>
      </Sequence>
    </AbsoluteFill>
  );
};
