import React from "react";
import { AbsoluteFill } from "remotion";
import type { YoutubeFlagshipCoverProps } from "../types";

export const YoutubeFlagshipCover: React.FC<YoutubeFlagshipCoverProps> = ({
  pillarBadge,
  seriesNumber,
  headline,
  highlightWord,
  receiptMetric,
  receiptCaption,
  domainLabel,
}) => {
  // 1280x720 16:9 YouTube thumbnail: keeps bottom-right duration pill (x:1080..1280, y:620..720) 100% clear!
  const parts = headline.split(highlightWord);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#06070A",
        color: "#F4F6F9",
        padding: "56px 64px",
        fontFamily: "'Atkinson Hyperlegible Next', system-ui, sans-serif",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div
          style={{
            backgroundColor: "#3B7BFF",
            color: "#F4F6F9",
            padding: "10px 22px",
            borderRadius: 6,
            fontFamily: "'Atkinson Hyperlegible Mono', monospace",
            fontSize: 26,
            fontWeight: 700,
            letterSpacing: "0.06em",
            textTransform: "uppercase",
          }}
        >
          {pillarBadge}
        </div>
        <div
          style={{
            fontFamily: "'Atkinson Hyperlegible Mono', monospace",
            fontSize: 28,
            color: "#A8B0BF",
          }}
        >
          {seriesNumber}
        </div>
      </div>

      <div style={{ display: "flex", gap: 48, alignItems: "center" }}>
        <div style={{ flex: 1 }}>
          <h1
            style={{
              margin: 0,
              fontFamily: "'Newsreader', Georgia, serif",
              fontStyle: "italic",
              fontWeight: 600,
              fontSize: 96,
              lineHeight: 1.04,
            }}
          >
            {parts.length > 1 ? (
              <>
                {parts[0]}
                <span style={{ color: "#3B7BFF" }}>{highlightWord}</span>
                {parts.slice(1).join(highlightWord)}
              </>
            ) : (
              headline
            )}
          </h1>
        </div>

        <div
          style={{
            width: 390,
            backgroundColor: "#11141B",
            border: "1px solid rgba(244, 246, 249, 0.16)",
            borderTop: "6px solid #3B7BFF",
            borderRadius: 16,
            padding: "32px 30px",
            marginBottom: 48,
          }}
        >
          <div
            style={{
              fontFamily: "'Atkinson Hyperlegible Mono', monospace",
              fontSize: 20,
              color: "#A8B0BF",
              marginBottom: 8,
            }}
          >
            MEASURED RECEIPT
          </div>
          <div
            style={{
              fontFamily: "'Atkinson Hyperlegible Mono', monospace",
              fontSize: 96,
              fontWeight: 700,
              color: "#3B7BFF",
              lineHeight: 1.0,
            }}
          >
            {receiptMetric}
          </div>
          <div style={{ fontSize: 24, fontWeight: 600, marginTop: 12, lineHeight: 1.25 }}>
            {receiptCaption}
          </div>
        </div>
      </div>

      {/* Bottom-left domain tag only; bottom-right 200x100 kept completely clear for YouTube duration badge */}
      <div
        style={{
          fontFamily: "'Atkinson Hyperlegible Mono', monospace",
          fontSize: 24,
          color: "#A8B0BF",
        }}
      >
        {domainLabel}
      </div>
    </AbsoluteFill>
  );
};
