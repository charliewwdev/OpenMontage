---
name: openmontage-pipeline
description: >-
  Produce a video with the OpenMontage agent pipelines inside a local clone of
  the OpenMontage repository (explainers, documentary montage, talking head,
  short drama, clip factory, localization and more). Use when the workspace
  contains AGENT_GUIDE.md and pipeline_defs/, or when the user asks to make a
  video with OpenMontage pipelines, tools or director skills.
---

# OpenMontage agent pipelines

OpenMontage is instruction-driven: the agent reads pipeline manifests and stage director skills,
then calls Python tools. Work only inside a clone of the repository.

## Before anything else

1. Confirm the workspace is an OpenMontage clone: `AGENT_GUIDE.md`, `pipeline_defs/` and `skills/`
   exist at the root. If not, offer `git clone https://github.com/charliewwdev/OpenMontage.git`.
2. Read `AGENT_GUIDE.md` in full and follow its routing rules. It is the source of truth and
   overrides this summary.
3. Vague request ("what can you do?") → read `skills/meta/onboarding.md`.
   A reference video ("make one like this") → read `skills/meta/video-reference-analyst.md`.

## Rule Zero: every production goes through a pipeline

1. Pick the pipeline in `pipeline_defs/<name>.yaml`. Ask the user if two could fit.
2. Read the manifest: stages, tools, quality gates.
3. Run preflight. Discover which tools are available through the registry and show the
   capability menu. Missing keys simply mean fewer providers.
4. Before each stage, read `skills/pipelines/<pipeline>/<stage>-director.md`.
5. Before calling a tool that lists `agent_skills`, read the referenced Layer 3 skill.
6. Checkpoint and present to the user at each review gate. Do not write ad-hoc scripts that
   skip the pipeline.

## Paid providers

Many generation tools call paid APIs. Examples: fal (`FAL_KEY`), Seedance / Seedream on Volcengine
Ark, Kling, Runway and ElevenLabs. Show the user which paid tools a stage will use and get a yes before
running them. Use only cost figures that the tool itself reports (`estimate_cost`). Never make up
prices.

## Handy references in the repo

- `docs/PROVIDERS.md`: every provider, its env var and the tools it unlocks.
- `PROJECT_CONTEXT.md`: architecture, key files and conventions.
- `studio/`: the Drama Studio web app. To drive a running Studio, use the `openmontage-studio` skill.
