import React from "react";
import { Composition, Still } from "remotion";
import { CamilleMomtokShort } from "./compositions/CamilleMomtokShort";
import { UtlyzeReceiptsShort } from "./compositions/UtlyzeReceiptsShort";
import { YoutubeFlagshipCover } from "./compositions/YoutubeFlagshipCover";
import type { CamilleMomtokProps, UtlyzeReceiptsProps, YoutubeFlagshipCoverProps } from "./types";

const defaultUtlyzeProps: UtlyzeReceiptsProps = {
  pillarBadge: "PROOF ●",
  seriesNumber: "#014",
  hookHeadline: "Four times faster. Same real screen.",
  mythClaim: "Yelling at your AI makes it listen.",
  receiptLabel: "MEASURED · LIVE SESSION",
  receiptValue: "1.77x",
  receiptSource: "Efficiency gain measured on $200 vs $500 resets",
  saveSteps: [
    "1. Cut raw 4K display + separate mic",
    "2. Mask notifications, sidebars, and tabs",
    "3. Ship 5 clips from one flagship build",
  ],
  handle: "@utlyzelabs · utlyze.com",
};

const defaultCamilleProps: CamilleMomtokProps = {
  hookTitle: "Marrying a man with 2 kids means a big family with half the pregnancies",
  commentAuthor: "Replying to @momtok_viewer",
  commentBody: "Wait how do you actually post every day with four kids and real life chaos?",
  captions: [
    "I finally dropped the need to look put together.",
    "Laundry is still on the stairs and that is fine.",
    "Real life wins every single time.",
  ],
  showCommentSticker: true,
};

const defaultYoutubeCoverProps: YoutubeFlagshipCoverProps = {
  pillarBadge: "PROOF ●",
  seriesNumber: "#014",
  headline: "5 daily videos from 1 recording",
  highlightWord: "5 daily videos",
  receiptMetric: "5/day",
  receiptCaption: "Open-source pipeline + skills",
  domainLabel: "Utlyze. · utlyze.com",
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="UtlyzeReceiptsShort"
        component={UtlyzeReceiptsShort}
        durationInFrames={540}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultUtlyzeProps}
      />
      <Composition
        id="CamilleMomtokShort"
        component={CamilleMomtokShort}
        durationInFrames={360}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultCamilleProps}
      />
      <Still
        id="YoutubeFlagshipCover"
        component={YoutubeFlagshipCover}
        width={1280}
        height={720}
        defaultProps={defaultYoutubeCoverProps}
      />
    </>
  );
};
