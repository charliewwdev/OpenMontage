# OpenMontage Drama Studio

Self-hostable AI studio for short dramas, viral shorts, and product ads.

The UI borrows patterns from popular short-drama tools:

| Inspiration | How it shows up here |
| --- | --- |
| Six-step workshop | Top flow **Script → Characters → Scenes → Props → Storyboard → Edit** |
| Multi-desk layouts | **Director desk / Canvas / Edit room** |
| Infinite canvas | Node graph of the production chain + Agent command bar |
| Job queue | Left ledger `shot_jobs` status |

The backend reads artifacts under `projects/<name>/` (Scheme F). It does not invent a second orchestrator.

中文版：[README.md](README.md)

## Run (dev)

```bash
# API
python3 studio/server/app.py

# UI
cd studio && npm install && npm run dev
```

Open http://127.0.0.1:5173 — Vite proxies `/api` to port `8787`.

## Run (production, single process)

```bash
cd studio && npm ci && npm run build
HOST=0.0.0.0 PORT=8787 PROJECTS_ROOT=../projects python3 server/app.py
```

## fal.ai images & video (optional, paid)

Paste a `FAL_KEY` ([fal.ai/dashboard/keys](https://fal.ai/dashboard/keys)) in **Keys settings** (stored per user like the other keys), or set `FAL_KEY` in the environment, then pick a fal model in the header model bar:

| Use | Model | fal endpoint |
| --- | --- | --- |
| Stills | Seedream 5.0 Pro | `bytedance/seedream/v5/pro/text-to-image`; `/edit` when a reference still is attached |
| Clips | Seedance 2.0 | `bytedance/seedance-2.0/{text,image,reference}-to-video` |
| Clips | Kling 3.0 Standard | `fal-ai/kling-video/v3/standard/{text,image}-to-video` |

- fal is a paid, pay-as-you-go API billed by fal (Seedream / Seedance through Volcengine Ark are paid APIs too). In `auto`, fal is tried after the other configured backends; to pin it, switch in the header (or set `STUDIO_IMAGE_BACKEND=fal` / `STUDIO_VIDEO_BACKEND=fal`).
- Shot-level re-render works like the other backends: each retake appends a new version. Character/scene reference stills go to Seedance reference-to-video (up to 9); Kling uses the first one as its start frame; portrait first/last frames use image-to-video.
- Paid jobs are submitted once. The job handle is stored on the shot, so a restart resumes polling instead of submitting (and paying) again.
- Optional: `FAL_IMAGE_MODEL=seedream-v5-pro`, `FAL_VIDEO_MODEL=seedance-2.0 | kling-v3-standard`.

## Deploy (Docker one-shot)

Full standalone guide (Demo auth + bundled MinIO): [`docs/SELF_HOSTING.md`](../docs/SELF_HOSTING.md).  
Coolify / hosted notes: [`DEPLOY.md`](DEPLOY.md). Env template: [`.env.example`](.env.example).

```bash
# from repo root
cp studio/.env.example .env
docker compose -f docker-compose.studio.yml up --build
# http://127.0.0.1:8787 → click Demo
```

## Starter prompts

One-line ideas for short drama / viral short / product ad: [`docs/examples.md`](../docs/examples.md).

## API (selected)

- `GET /api/health` · `/api/config`
- `GET /api/projects` · `/api/project/bundle?name=`
- `GET /api/project/artifact?name=&kind=`
- `GET /api/pipeline/short-drama` · `/api/subgraphs/...`
- `POST /api/project/storyboard/patch` · `/api/project/ledger/invalidate`
