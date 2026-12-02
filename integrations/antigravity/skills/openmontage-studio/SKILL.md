---
name: openmontage-studio
description: >-
  Drive the user's own self-hosted OpenMontage Drama Studio over its HTTP API:
  check which image/video backends are ready, turn a one-line idea or pasted
  script into a short drama (script, characters, storyboard, shot videos, dub,
  export), watch progress, re-render a single shot, and download the mp4. Use
  when the user mentions OpenMontage Studio, Drama Studio, a short drama /
  vertical series to generate, or a Studio URL such as http://127.0.0.1:8787.
compatibility: Python 3.9+ (stdlib only) and network access to the user's Studio instance.
---

# OpenMontage Drama Studio

All calls go through `scripts/studio_api.py` (stdlib only), run from this skill directory.

## Configure

- `OPENMONTAGE_STUDIO_URL`: the user's **own** Studio, default `http://127.0.0.1:8787`.
  Ask for the URL if the default is unreachable. The public demo is for trying the UI in a
  browser; do not point generation at it.
- `OPENMONTAGE_STUDIO_TOKEN`: optional Bearer token. It is needed when the Studio has
  `STUDIO_AUTH_REQUIRED` on (the default). Ask the user to copy it from their logged-in
  session, or to run a private local instance with `STUDIO_AUTH_REQUIRED=false`.
  Never print the token back.
- No Studio yet? Follow `references/self-hosting.md`.

## Paid APIs: always confirm first

Image and video generation runs on the paid APIs that the user configured in their Studio. These
include Seedream / Seedance through Volcengine Ark, and fal (Seedream, Seedance, Kling). Before
`produce`, `resume` or `rerender`:

1. Run `config` and tell the user which backends are ready (`imageBackend`, `videoBackend`).
2. State what will run, for example "1 episode, up to 12 shots, 720p, video backend seedance".
   Make clear that the provider bills it.
3. Add `--yes` only after the user explicitly agrees. The script refuses without it.

Never invent prices. If the user asks about cost, point them to their provider's pricing page.

## Commands

```bash
python3 scripts/studio_api.py health                 # is the Studio up?
python3 scripts/studio_api.py config                 # capabilities: imageReady/videoReady/llmReady, backends
python3 scripts/studio_api.py projects               # list projects (id, title)
python3 scripts/studio_api.py produce --brief "一句话想法或整段剧本" \
    --ratio 9:16 --episodes 1 --max-shots 12 --resolution 720p [--model fal:seedance-2.0] --yes
python3 scripts/studio_api.py status  <projectId>    # job status, steps, shot counts, export URL
python3 scripts/studio_api.py pause   <projectId>
python3 scripts/studio_api.py resume  <projectId> --yes
python3 scripts/studio_api.py shots   <projectId>    # shot ids, status, error, number of takes
python3 scripts/studio_api.py rerender <projectId> <shotId> [--model ...] --yes   # new take for one shot
python3 scripts/studio_api.py download <projectId> media/exports/<file>.mp4 ./out.mp4
```

## Workflow

1. Run `health`, then `config`. If `llmReady` is false or neither `imageReady` nor `videoReady` is
   true, stop. Tell the user which key is missing (they add keys in Studio → Keys settings).
2. Confirm the plan and cost owner (see above), then run `produce`. Save the returned `projectId`.
3. Poll `status` every 30–60 s. Report step changes: brief → script → confirm → entities →
   storyboard → videos → audio → export. Do not spam the user with identical updates.
4. When shots fail QA, show `shots` output. Offer `rerender` for specific shots, which adds a take
   and keeps the old ones, or `resume` for the whole job.
5. When `export` is set, give the user `exportUrl`, or `download` it if they want a local file.

## Errors

- `401`: token missing or expired. See Configure.
- `400` with a message about the video backend: no video backend is configured in that Studio.
- `该镜头正在生成`: the shot is already rendering. Wait and poll `status`, and do not resubmit.
