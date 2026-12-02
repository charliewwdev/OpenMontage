# OpenMontage for Antigravity

Make AI short dramas and videos with [OpenMontage](https://github.com/charliewwdev/OpenMontage) from Antigravity.

## What's included

| Skill | What it does |
| --- | --- |
| `openmontage-studio` | Drives **your own** self-hosted OpenMontage Drama Studio over HTTP. It checks which backends are ready, turns a one-liner or a pasted script into a short drama (script → characters → storyboard → shot videos → dub → export), polls progress, re-renders one shot as a new take and downloads the mp4. It uses `scripts/studio_api.py` (Python stdlib, no extra installs). |
| `openmontage-pipeline` | Works inside a clone of the OpenMontage repo. It follows `AGENT_GUIDE.md`, picks a pipeline from `pipeline_defs/`, runs preflight and reads each stage director skill before running tools. |

No MCP server, hooks or always-on rules are included. The plugin is skills only.

## Prerequisites

- Python 3.9+.
- For `openmontage-studio`, a running Studio that you host yourself. With Docker:

  ```bash
  git clone https://github.com/charliewwdev/OpenMontage.git && cd OpenMontage
  cp studio/.env.example studio/.env   # add your LLM + image/video keys
  docker compose -f docker-compose.studio.yml up --build   # http://127.0.0.1:8787
  ```

  Then set `OPENMONTAGE_STUDIO_URL` if it isn't `http://127.0.0.1:8787`. Set `OPENMONTAGE_STUDIO_TOKEN`
  if your Studio requires login.

## Costs

Image and video generation runs on the paid APIs that you configure in your own Studio or `.env`:
Seedream / Seedance through Volcengine Ark, fal (Seedream, Seedance, Kling) and others. Those
providers bill you directly. The skills always ask before starting paid generation, and the helper
script refuses to start a job without `--yes`.

## Install

```bash
git clone https://github.com/charliewwdev/OpenMontage.git
agy plugin validate --strict OpenMontage/integrations/antigravity
agy plugin install OpenMontage/integrations/antigravity
agy plugin list
```

You can also validate straight from GitHub:
`agy plugin validate https://github.com/charliewwdev/OpenMontage/tree/main/integrations/antigravity`.

## Example prompts

- "Check my OpenMontage Studio at http://127.0.0.1:8787 and tell me which image and video backends are ready"
- "Turn this idea into a 1-episode vertical short drama in my Studio: a delivery rider finds a lost ring"
- "Shot 7 looks off. Re-render just that shot with fal Seedance 2.0"
- "In this OpenMontage clone, pick the right pipeline for a 60-second explainer and walk me through preflight"

## License

AGPL-3.0, same as the OpenMontage repository.
