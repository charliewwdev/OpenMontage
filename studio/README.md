# OpenMontage Drama Studio

English: [`README.en.md`](README.en.md) · Self-hosting: [`../docs/SELF_HOSTING.md`](../docs/SELF_HOSTING.md) · Examples: [`../docs/examples.md`](../docs/examples.md)

可部署的 AI 短剧制片台。界面吸收行业产品优点：

| 借鉴 | 落地 |
| --- | --- |
| 雪风六步 | 顶部 **剧本 → 角色 → 场景 → 道具 → 分镜 → 剪辑** |
| Bomiio 三台 | **编导台 / 画布 / 剪辑室** |
| 影策 / Dream Canvas | 无限画布节点（主链 · 镜头 DAG · 子图 IR）+ Agent 指令条 |
| 任务队列 | 左侧 ledger `shot_jobs` 状态 |

后端读 `projects/<name>/` 产物（Scheme F），不另起编排器。

## Run (dev)

```bash
# API
python3 studio/server/app.py

# UI
cd studio && npm install && npm run dev
```

http://127.0.0.1:5173 — Vite 将 `/api` 代理到 `8787`。

## Run (production single process)

```bash
cd studio && npm ci && npm run build
HOST=0.0.0.0 PORT=8787 PROJECTS_ROOT=../projects python3 server/app.py
```

## fal.ai 出图 / 出片（可选，付费）

在「密钥设置」填一个 `FAL_KEY`（[fal.ai/dashboard/keys](https://fal.ai/dashboard/keys)），或在环境变量里设置 `FAL_KEY`，然后在顶部模型栏选择 fal 模型：

| 用途 | 模型 | fal 端点 |
| --- | --- | --- |
| 出图 | Seedream 5.0 Pro | `bytedance/seedream/v5/pro/text-to-image`；有参考图时走 `/edit` |
| 出片 | Seedance 2.0 | `bytedance/seedance-2.0/{text,image,reference}-to-video` |
| 出片 | Kling 3.0 Standard | `fal-ai/kling-video/v3/standard/{text,image}-to-video` |

- fal 是按量付费 API，费用由 fal 直接结算；Seedream / Seedance 走火山方舟同样是付费 API。auto 模式下 fal 排在其它已配置后端之后；想固定用 fal，在顶部模型栏切换（或设 `STUDIO_IMAGE_BACKEND=fal` / `STUDIO_VIDEO_BACKEND=fal`）。
- 单镜重拍和现有后端一致：每次重拍追加一个新版本；角色/场景参考图会传给 Seedance 的 reference-to-video（最多 9 张），Kling 则用第一张作首帧；写真对标的首尾帧走 image-to-video。
- 付费任务只提交一次：任务句柄存在镜头上，进程重启后继续轮询，不会重复扣费。
- 可选：`FAL_IMAGE_MODEL=seedream-v5-pro`，`FAL_VIDEO_MODEL=seedance-2.0 | kling-v3-standard`。

## Deploy (Coolify / cicd.dtok.io)

见 [`DEPLOY.md`](DEPLOY.md)。环境变量模板：[`/.env.example`](.env.example)。

```bash
docker compose -f ../docker-compose.studio.yml up --build
```

## API

- `GET /api/health` · `/api/config`
- `GET /api/projects` · `/api/project/bundle?name=`
- `GET /api/project/artifact?name=&kind=`
- `GET /api/pipeline/short-drama` · `/api/subgraphs/...`
- `POST /api/project/storyboard/patch` · `/api/project/ledger/invalidate`
