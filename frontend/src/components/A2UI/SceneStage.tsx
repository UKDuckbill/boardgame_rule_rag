"use client";

import React, { useMemo } from "react";

import { ActionFlowScene } from "@/components/A2UI/ActionFlowScene";
import { AnatomyScene } from "@/components/A2UI/AnatomyScene";
import { ComponentFocusScene } from "@/components/A2UI/ComponentFocusScene";
import { ConceptScene } from "@/components/A2UI/ConceptScene";
import { TableScene } from "@/components/A2UI/TableScene";
import { TrackScene } from "@/components/A2UI/TrackScene";
import { resolveEffectiveStepScene } from "@/lib/a2ui-helpers";
import type {
  ComponentLayout,
  GameComponentSpec,
  IconLegendEntry,
  Locale,
  SlideStep,
  TrackSpec,
} from "@/types/recipe";

export interface SceneStageProps {
  chapterId: string;
  steps: SlideStep[];
  activeIndex: number;
  playerCount: number;
  locale: Locale;
  components?: GameComponentSpec[];
  componentLayouts?: Record<string, ComponentLayout>;
  iconLegend?: IconLegendEntry[];
  tracks?: TrackSpec[];
  isLandscape?: boolean;
}

/** Declarative A2UI v0.2 scene dispatcher selecting the matching DOM/SVG renderer for the active SlideStep. */
export function SceneStage({
  chapterId,
  steps,
  activeIndex,
  playerCount,
  locale,
  components = [],
  componentLayouts = {},
  iconLegend = [],
  tracks = [],
  isLandscape = false,
}: SceneStageProps) {
  const step = steps[activeIndex];

  const scene = useMemo(() => {
    if (!step) {
      return { type: "table" as const };
    }
    return resolveEffectiveStepScene(step, chapterId, componentLayouts, tracks);
  }, [step, chapterId, componentLayouts, tracks]);

  if (!step) {
    return null;
  }

  if (scene.type === "component_focus") {
    return (
      <ComponentFocusScene
        key={step.step_id}
        step={step}
        scene={scene}
        components={components}
        playerCount={playerCount}
        locale={locale}
        isLandscape={isLandscape}
      />
    );
  }

  if (scene.type === "action_flow") {
    return (
      <ActionFlowScene
        key={step.step_id}
        step={step}
        scene={scene}
        components={components}
        componentLayouts={componentLayouts}
        playerCount={playerCount}
        locale={locale}
        isLandscape={isLandscape}
      />
    );
  }

  if (scene.type === "anatomy") {
    const targetCompId =
      scene.focus_component_ids?.[0] ?? Object.keys(componentLayouts)[0] ?? null;
    const layout = targetCompId ? componentLayouts[targetCompId] : undefined;
    if (layout && (layout.zones?.length ?? 0) > 0) {
      const comp = components.find((c) => c.component_id === targetCompId);
      return (
        <AnatomyScene
          key={step.step_id}
          layout={layout}
          component={comp}
          iconLegend={iconLegend}
          scene={scene}
          locale={locale}
          isLandscape={isLandscape}
        />
      );
    }
  }

  if (scene.type === "track") {
    const track =
      (scene.track_id ? tracks.find((t) => t.track_id === scene.track_id) : undefined) ??
      tracks[0];
    if (track) {
      return (
        <TrackScene
          key={step.step_id}
          track={track}
          scene={scene}
          locale={locale}
          isLandscape={isLandscape}
        />
      );
    }
  }

  if (scene.type === "concept") {
    return (
      <ConceptScene
        key={step.step_id}
        step={step}
        scene={scene}
        components={components}
        playerCount={playerCount}
        locale={locale}
        isLandscape={isLandscape}
      />
    );
  }

  return (
    <TableScene
      steps={steps}
      activeIndex={activeIndex}
      scene={scene}
      components={components}
      componentLayouts={componentLayouts}
      playerCount={playerCount}
      locale={locale}
      isLandscape={isLandscape}
    />
  );
}
