# Self-hosting OpenMontage Drama Studio

Source: https://github.com/charliewwdev/OpenMontage. The full guide is `docs/SELF_HOSTING.md` in the repo.

```bash
git clone https://github.com/charliewwdev/OpenMontage.git
cd OpenMontage
cp studio/.env.example studio/.env      # add an LLM key; add image/video keys as needed
docker compose -f docker-compose.studio.yml up --build
# Studio UI + API on http://127.0.0.1:8787
```

Keys (set them in `studio/.env` or later in Studio → Keys settings, where they are stored per user):

- Text LLM: any configured provider, for example `DEEPSEEK_API_KEY`.
- Images and video:
  - `VOLCENGINE_API_KEY` / `ARK_API_KEY` for Seedream and Seedance (paid, Volcengine Ark).
  - `FAL_KEY` for fal: Seedream 5.0 Pro, Seedance 2.0 and Kling 3.0 (paid, pay-as-you-go).
  - A ComfyUI server URL for a GPU you run yourself.
- Voice: edge-tts works out of the box.

For a private machine-only instance you can set `STUDIO_AUTH_REQUIRED=false`, so the plugin does not
need a token. Do not do this on an instance reachable from the internet.
