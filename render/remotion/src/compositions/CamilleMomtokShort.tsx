import React from "react";
import { AbsoluteFill, Sequence, interpolate, useCurrentFrame } from "remotion";
import type { CamilleMomtokProps } from "../types";

const WARM_SHADOW = "0 2px 10px rgba(20, 16, 12, 0.55), 0 0 2px rgba(0, 0, 0, 0.65)";

export const CamilleMomtokShort: React.FC<CamilleMomtokProps> = ({
  hookTitle,
  commentAuthor,
  commentBody,
  captions,
  showCommentSticker,
}) => {
  const frame = useCurrentFrame();
  const stickerOpacity = interpolate(frame, [0, 8, 125, 135], [0.2, 1, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Clean transparent overlay architecture: zero dark Kallaway boxes, zero Hormozi bounce
  return (
    <AbsoluteFill
      style={{
        backgroundColor: "transparent",
        fontFamily: "Inter, system-ui, sans-serif",
      }}
    >
      {/* Upper-third Editorial White Serif Hook (y = 280..460) */}
      <div
        style={{
          position: "absolute",
          left: 88,
          top: 280,
          width: 792,
          textAlign: "center",
          fontFamily: "'Newsreader', Georgia, serif",
          fontWeight: 600,
          fontSize: 54,
          lineHeight: 1.15,
          color: "#FFFFFF",
          textShadow: WARM_SHADOW,
        }}
      >
        {hookTitle}
      </div>

      {/* Native White TikTok Comment-Reply Sticker */}
      {showCommentSticker ? (
        <Sequence from={0} durationInFrames={135}>
          <div
            style={{
              position: "absolute",
              left: 88,
              top: 500,
              width: 680,
              backgroundColor: "#FFFFFF",
              color: "#161823",
              borderRadius: 16,
              padding: "20px 24px",
              boxShadow: "0 10px 28px rgba(0, 0, 0, 0.22)",
              opacity: stickerOpacity,
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}
          >
            <div style={{ fontSize: 22, fontWeight: 600, color: "#5B5F6B" }}>{commentAuthor}</div>
            <div style={{ fontSize: 32, fontWeight: 700, lineHeight: 1.24 }}>{commentBody}</div>
          </div>
        </Sequence>
      ) : null}

      {/* Unobtrusive Clean MomTok Subtitles (NO dark boxes, NO red/green word coloring) */}
      {captions.map((line, idx) => (
        <Sequence key={idx} from={idx * 110 + 12} durationInFrames={110}>
          <div
            style={{
              position: "absolute",
              left: 96,
              top: 1120,
              width: 776,
              textAlign: "center",
              fontSize: 40,
              fontWeight: 600,
              lineHeight: 1.25,
              color: "#FFFFFF",
              textShadow: WARM_SHADOW,
            }}
          >
            {line}
          </div>
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
