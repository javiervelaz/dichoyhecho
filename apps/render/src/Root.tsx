import { Composition, Still } from "remotion";
import { ShortDecision } from "./ShortDecision";
import { ShortBeats } from "./ShortBeats";
import { LongBeats, LongThumb } from "./LongBeats";
import { ShortCover } from "./ShortCover";
import { Thumbnail } from "./Thumbnail";
import type { ShortProps } from "./types";
import type { BeatsProps, BeatsStory } from "./beats";

// Todos los textos llegan por props (story JSON) o por i18n.json: nada hardcodeado (regla 8).
export const FPS = 30;

type ThumbProps = { story: BeatsStory; lang: "es" };

export const Root = () => (
  <>
  <Composition
    id="ShortBeats"
    component={ShortBeats}
    width={1080}
    height={1920}
    fps={FPS}
    durationInFrames={1}
    defaultProps={{} as BeatsProps}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, props.totalFrames ?? 1) })}
  />
  <Composition
    id="LongBeats"
    component={LongBeats}
    width={1920}
    height={1080}
    fps={FPS}
    durationInFrames={1}
    defaultProps={{} as BeatsProps}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, props.totalFrames ?? 1) })}
  />
  <Still id="Thumb16x9" component={Thumbnail} width={1280} height={720} defaultProps={{} as ThumbProps} />
  <Still id="LongThumb" component={LongThumb} width={1280} height={720} defaultProps={{} as ThumbProps} />
  <Still id="Cover9x16" component={ShortCover} width={1080} height={1920} defaultProps={{} as ThumbProps} />
  <Composition
    id="ShortDecision"
    component={ShortDecision}
    width={1080}
    height={1920}
    fps={FPS}
    durationInFrames={1}
    defaultProps={{} as ShortProps}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, props.totalFrames ?? 1) })}
  />
  </>
);
