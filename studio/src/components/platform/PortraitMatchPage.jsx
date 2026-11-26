import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, Clapperboard, Film, Loader2, Play, RefreshCw, Share2, Sparkles } from "lucide-react";
import { api } from "../../api";
import { toast } from "../../lib/toast";
import { requireGithubStar } from "../../lib/githubStar";
import { requireCapability, toastMaybeKeys } from "../../lib/keys";
import { openShareToX } from "../../lib/shareToX";
import { SkillExpertBadge } from "../SkillExpertBadge";
import { PageShell } from "./PageShell";

import { tr, useLocale } from "../../lib/i18n";

function mediaUrl(projectId, path) {
  if (!path) return null;
  if (String(path).startsWith("http") || String(path).startsWith("/api/")) return path;
  return `/api/media/${projectId}/${path}`;
}

function ShotCard({ projectId, shot }) {
  useLocale();
  const start = mediaUrl(projectId, shot.startFramePath);
  const end = mediaUrl(projectId, shot.endFramePath);
  const vid = shot.selectedVideo?.url || mediaUrl(projectId, shot.selectedVideo?.path);
  const status = shot.status || "pending";
  return (
    <article className="overflow-hidden rounded-2xl border border-[var(--line)] bg-white/[.03]">
      <div className="grid grid-cols-2 gap-px bg-[var(--line)]">
        <div className="bg-[var(--stage)] p-2">
          <p className="mb-1 text-[10px] uppercase tracking-wide text-white/40">{tr("ui_portrait_match_first_frame")}</p>
          {start ? <img src={start} alt="" className="aspect-[9/16] w-full rounded-lg object-cover" /> : null}
        </div>
        <div className="bg-[var(--stage)] p-2">
          <p className="mb-1 text-[10px] uppercase tracking-wide text-white/40">{tr("ui_portrait_match_last_frame")}</p>
          {end ? <img src={end} alt="" className="aspect-[9/16] w-full rounded-lg object-cover" /> : null}
        </div>
      </div>
      <div className="flex items-center justify-between gap-2 p-3">
        <div>
          <p className="text-sm font-medium text-white/90">{shot.title || shot.id}</p>
          <p className="text-[11px] text-white/45">
            {status === "success" ? tr("ui_portrait_match_generated") : status === "generating" ? tr("ui_portrait_match_generating") : status === "failed" ? shot.error || tr("ui_portrait_match_failed") : tr("ui_portrait_match_pending")}
          </p>
        </div>
        {vid ? (
          <video src={vid} className="h-16 w-10 rounded object-cover" muted playsInline controls />
        ) : status === "generating" ? (
          <Loader2 className="h-4 w-4 animate-spin text-[#7c6cff]" />
        ) : null}
      </div>
    </article>
  );
}

export function PortraitMatchPage({
  config,
  projectId: initialProjectId = "",
  preferredTemplate = "",
  seedRef = null,
  onBack,
  onOpenDrama,
  /** After template create: enter 影视工坊 (same short-video shell). */
  onEnterWorkshop,
  onNeedKeys,
}) {
  useLocale();
  const [templates, setTemplates] = useState([]);
  const [matchModes, setMatchModes] = useState({});
  const [qualityDiagnosis, setQualityDiagnosis] = useState("");
  const [matchMode, setMatchMode] = useState("gen-likeness");
  const [loadingTemplates, setLoadingTemplates] = useState(true);
  const [creating, setCreating] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [assembling, setAssembling] = useState(false);
  const [bundle, setBundle] = useState(null);
  const [projectId, setProjectId] = useState(initialProjectId || "");
  const [comfyStatus, setComfyStatus] = useState({ probing: true, reachable: false, error: "" });
  const hasSeed = Boolean(seedRef?.refId || seedRef?.refImageUrl || seedRef?.prompt || seedRef?.promptZh);

  const project = bundle?.project;
  const shots = useMemo(
    () =>
      [...(bundle?.shots || [])]
        .filter((s) => !s.deletedAt)
        .sort((a, b) => (a.shotOrder || a.order || 0) - (b.shotOrder || b.order || 0)),
    [bundle],
  );
  const sampleEdit = (bundle?.edits || []).find((e) => e.kind === "portrait-sample");
  const assembled = [...(bundle?.edits || [])].reverse().find((e) => e.kind === "portrait-assemble");
  const doneCount = shots.filter((s) => s.status === "success" && s.selectedVideoId).length;
  const genCount = shots.filter((s) => s.status === "generating").length;

  const refresh = useCallback(async (pid = projectId) => {
    if (!pid) return;
    const data = await api(`/api/projects/${pid}`);
    setBundle(data);
    setProjectId(pid);
  }, [projectId]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoadingTemplates(true);
      try {
        const data = await api("/api/portrait-match/templates");
        if (!cancelled) {
          setTemplates(data.templates || []);
          setMatchModes(data.matchModes || {});
          setQualityDiagnosis(data.qualityDiagnosis || "");
        }
      } catch (err) {
        if (!cancelled) toast.error(err.message || tr("ui_portrait_match_failed_to_load_templates"));
      } finally {
        if (!cancelled) setLoadingTemplates(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Live-probe Comfy so reachable:false is honest before generate (not just configured).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setComfyStatus({ probing: true, reachable: false, error: "" });
      try {
        const data = await api("/api/settings/keys?probe=1");
        const comfy = data?.keys?.comfyui || {};
        if (!cancelled) {
          setComfyStatus({
            probing: false,
            reachable: Boolean(comfy.reachable),
            error: comfy.error || "",
            serverUrl: comfy.serverUrl || comfy.videoUrl || "",
          });
        }
      } catch (err) {
        if (!cancelled) {
          setComfyStatus({
            probing: false,
            reachable: false,
            error: String(err.message || err || tr("ui_portrait_match_probe_failed")),
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const ensureComfy = () => {
    if (comfyStatus.probing) {
      toast.info(tr("ui_portrait_match_checking_zhichuan_cloud_comfyui_connectivity"));
      return false;
    }
    if (!comfyStatus.reachable) {
      toast.error(
        comfyStatus.error
          ? tr("ui_portrait_match_comfyui_unreachable", {
          error: comfyStatus.error
        })
          : tr("ui_portrait_match_comfyui_not_connected_test_the_connection"),
      );
      onNeedKeys?.();
      return false;
    }
    return true;
  };

  useEffect(() => {
    if (!initialProjectId) return;
    void refresh(initialProjectId).catch((err) => toast.error(err.message || tr("ui_portrait_match_failed_to_load_project")));
  }, [initialProjectId]);

  // Poll while generating
  useEffect(() => {
    if (!projectId || genCount === 0) return undefined;
    const t = setInterval(() => {
      void refresh(projectId).catch(() => {});
    }, 4000);
    return () => clearInterval(t);
  }, [projectId, genCount, refresh]);

  const onCreate = async (templateId) => {
    // 极像生成才需要 Comfy；重拍企划只产出分镜/妆造/卡点表。
    if (matchMode === "gen-likeness") {
      if (!requireCapability(config?.capabilities, "videoReady", onNeedKeys, tr("ui_portrait_match_video_backend_comfyui_h3"))) return;
      if (!ensureComfy()) return;
    }
    setCreating(true);
    try {
      const res = await api("/api/portrait-match/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          templateId,
          includeSample: true,
          matchMode,
          ...(hasSeed
            ? {
                seedRef: {
                  refId: seedRef.refId || "",
                  refKind: seedRef.refKind || "",
                  title: seedRef.title || "",
                  prompt: seedRef.prompt || "",
                  promptZh: seedRef.promptZh || "",
                  refImageUrl: seedRef.refImageUrl || "",
                },
              }
            : {}),
        }),
      });
      const pid = res.project?.id || res.bundle?.project?.id || "";
      setBundle(res.bundle);
      setProjectId(pid);
      toast.success(
        matchMode === "reshoot" ? tr("ui_portrait_match_reshoot_plan_created_open_the_film") : tr("ui_portrait_match_look_alike_project_created_open_the"),
      );
      if (pid && (onEnterWorkshop || onOpenDrama)) {
        (onEnterWorkshop || onOpenDrama)(pid);
        return;
      }
    } catch (err) {
      toastMaybeKeys(err, onNeedKeys);
    } finally {
      setCreating(false);
    }
  };

  const onGenerateAll = async () => {
    if (!projectId) return;
    if (!(await requireGithubStar())) return;
    if (!requireCapability(config?.capabilities, "videoReady", onNeedKeys, tr("ui_portrait_match_video_backend_comfyui_h3"))) return;
    if (!ensureComfy()) return;
    setGenerating(true);
    try {
      const res = await api(`/api/projects/${projectId}/portrait-match/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ onlyMissing: true, resolution: "1080p" }),
      });
      setBundle(res.bundle);
      if (res.blocked) {
        const q = res.quality || {};
        toast.error(
          res.message ||
            tr("ui_portrait_match_assets_not_ready_characters_scenes_prompts", {
              0: q.character?.ready ?? 0,
              1: q.character?.total ?? 0,
              2: q.scene?.ready ?? 0,
              3: q.scene?.total ?? 0,
              4: q.prompts?.ok ? tr("ui_portrait_match_prompts_pass") : tr("ui_portrait_match_prompts_fail")
            }),
        );
        return;
      }
      const n = (res.started || []).filter((x) => !x.error && !x.skipped).length;
      toast.success(n ? tr("ui_portrait_match_submitted_shots_to_zhichuan_cloud_h3", {
        n: n
      }) : tr("ui_portrait_match_no_shots_need_generating"));
    } catch (err) {
      toastMaybeKeys(err, onNeedKeys);
    } finally {
      setGenerating(false);
    }
  };

  const onAssemble = async () => {
    if (!projectId) return;
    setAssembling(true);
    try {
      const res = await api(`/api/projects/${projectId}/portrait-match/assemble`, { method: "POST" });
      setBundle(res.bundle);
      toast.success(tr("ui_portrait_match_merge_done"));
    } catch (err) {
      toast.error(err.message || tr("ui_portrait_match_merge_failed"));
    } finally {
      setAssembling(false);
    }
  };

  const preferred = preferredTemplate || "ref1";

  return (
    <PageShell
      title={tr("ui_portrait_match_portrait_benchmark_two_paths")}
      description={tr("ui_portrait_match_pick_a_path_first_look_alike")}
      actions={
        <button type="button" className="btn-ghost inline-flex items-center gap-1.5" onClick={onBack}>
          <ArrowLeft className="h-4 w-4" />{tr("ui_portrait_match_back_to_project_library")}</button>
      }
    >
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SkillExpertBadge skillId="portrait-idlock" accent="#f472b6" />
        {matchMode === "gen-likeness" ? (
          <span
            className={`rounded-full px-2.5 py-1 text-[11px] ${
              comfyStatus.probing
                ? "bg-white/10 text-white/50"
                : comfyStatus.reachable
                  ? "bg-emerald-500/15 text-emerald-200"
                  : "bg-rose-500/15 text-rose-200"
            }`}
          >
            {comfyStatus.probing
              ? tr("ui_portrait_match_probing_comfyui")
              : comfyStatus.reachable
                ? tr("ui_portrait_match_comfyui_connected")
                : tr("ui_portrait_match_comfyui_not_connected", {
              0: comfyStatus.error ? ` · ${String(comfyStatus.error).slice(0, 80)}` : ""
            })}
          </span>
        ) : (
          <span className="rounded-full bg-sky-500/15 px-2.5 py-1 text-[11px] text-sky-100">{tr("ui_portrait_match_reshoot_plan_no_generation")}</span>
        )}
      </div>
      {!projectId ? (
        <section className="space-y-4">
          {hasSeed ? (
            <div className="flex flex-col gap-3 rounded-xl border border-[#7c6cff]/35 bg-[#7c6cff]/10 p-3 sm:flex-row sm:items-start">
              {seedRef.refImageUrl ? (
                <img
                  src={seedRef.refImageUrl}
                  alt={seedRef.title || ""}
                  className="h-28 w-20 shrink-0 rounded-lg object-cover"
                  referrerPolicy="no-referrer"
                />
              ) : null}
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium uppercase tracking-wide text-[#c4b5fd]">
                  {tr("ui_portrait_match_ref_seed_badge")}
                </p>
                <p className="mt-1 text-sm font-semibold text-white">{seedRef.title || seedRef.refId}</p>
                <p className="mt-1 line-clamp-4 text-[11px] leading-relaxed text-white/65">
                  {seedRef.promptZh || seedRef.prompt}
                </p>
              </div>
            </div>
          ) : null}
          <div className="grid gap-2 sm:grid-cols-2">
            {Object.entries(matchModes).map(([id, meta]) => (
              <button
                key={id}
                type="button"
                onClick={() => setMatchMode(id)}
                className={`rounded-xl border px-3 py-3 text-left transition ${
                  matchMode === id
                    ? "border-[#7c6cff]/70 bg-[#7c6cff]/15"
                    : "border-white/10 bg-white/[.03] hover:bg-white/[.06]"
                }`}
              >
                <p className="text-sm font-semibold text-white">{meta.label || id}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-white/55">{meta.summary}</p>
              </button>
            ))}
          </div>
          {qualityDiagnosis ? (
            <p className="rounded-lg border border-amber-400/20 bg-amber-400/5 px-3 py-2 text-[11px] leading-relaxed text-amber-100/85">
              {qualityDiagnosis}
            </p>
          ) : null}
          <p className="text-sm text-white/60">
            {matchMode === "reshoot"
              ? tr("ui_portrait_match_after_picking_a_template_open_the")
              : tr("ui_portrait_match_after_picking_a_template_open_the_2")}
          </p>
          {loadingTemplates ? (
            <div className="flex items-center gap-2 text-sm text-white/50">
              <Loader2 className="h-4 w-4 animate-spin" />{" "}{tr("ui_portrait_match_loading_templates")}</div>
          ) : (
            <div className="grid gap-4 md:grid-cols-3">
              {templates.map((t) => (
                <article
                  key={t.id}
                  className={`panel flex flex-col gap-3 border p-4 ${
                    t.id === preferred ? "border-[#7c6cff]/60" : "border-[var(--line)]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-base font-semibold text-white">{t.title}</h3>
                      <p className="mt-1 text-xs text-white/50">{t.desc}</p>
                    </div>
                    <span className="rounded-full bg-white/[.06] px-2 py-0.5 text-[10px] text-white/50">{tr("ui_portrait_match_shots", {
                        shotCount: t.shotCount
                      })}</span>
                  </div>
                  {t.sampleUrl ? (
                    <video src={t.sampleUrl} className="aspect-[9/16] w-full rounded-xl object-cover" muted playsInline controls />
                  ) : (
                    <div className="flex aspect-[9/16] items-center justify-center rounded-xl bg-white/[.04] text-white/30">
                      <Film className="h-8 w-8" />
                    </div>
                  )}
                  <button
                    type="button"
                    className="btn-primary inline-flex items-center justify-center gap-2"
                    disabled={creating || !t.ready}
                    onClick={() => void onCreate(t.id)}
                  >
                    {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                    {matchMode === "reshoot" ? tr("ui_portrait_match_open_reshoot_plan_in_workshop") : tr("ui_portrait_match_open_look_alike_project_to_render")}
                  </button>
                </article>
              ))}
            </div>
          )}
        </section>
      ) : (
        <section className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-white">{project?.title || tr("ui_portrait_match_portrait_benchmark")}</h2>
              <p className="text-xs text-white/45">{tr("ui_portrait_match_shots_done", {
                  doneCount: doneCount,
                  length: shots.length
                })}{genCount ? ` ${tr("ui_portrait_match_generating_2", {
  genCount: genCount
})}` : ""}{tr("ui_portrait_match_make_sure_the_video_backend_at", {
                  0: " · "
                })}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-ghost inline-flex items-center gap-1.5" onClick={() => void refresh()}>
                <RefreshCw className="h-4 w-4" />{tr("ui_portrait_match_refresh")}</button>
              <button
                type="button"
                className="btn-primary inline-flex items-center gap-1.5"
                disabled={generating || genCount > 0}
                onClick={() => void onGenerateAll()}
              >
                {generating || genCount > 0 ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}{tr("ui_portrait_match_generate_all_shots")}</button>
              <button
                type="button"
                className="btn-secondary inline-flex items-center gap-1.5"
                disabled={assembling || doneCount < 2}
                onClick={() => void onAssemble()}
              >
                {assembling ? <Loader2 className="h-4 w-4 animate-spin" /> : <Clapperboard className="h-4 w-4" />}{tr("ui_portrait_match_merge")}</button>
              {onOpenDrama ? (
                <button type="button" className="btn-ghost" onClick={() => onOpenDrama(projectId)}>{tr("ui_portrait_match_open_director_desk")}</button>
              ) : null}
            </div>
          </div>

          {(sampleEdit?.outputUrl || assembled?.outputUrl) && (
            <div className="grid gap-4 md:grid-cols-2">
              {sampleEdit?.outputUrl ? (
                <div className="panel border border-[var(--line)] p-3">
                  <p className="mb-2 text-xs text-white/50">{tr("ui_portrait_match_template_sample_reference_already_generated")}</p>
                  <video src={sampleEdit.outputUrl} className="max-h-80 w-full rounded-xl object-contain" controls playsInline />
                </div>
              ) : null}
              {assembled?.outputUrl ? (
                <div className="panel border border-[#7c6cff]/40 p-3">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <p className="text-xs text-[#a5b4fc]">{tr("ui_portrait_match_this_merged_cut")}</p>
                    <button
                      type="button"
                      className="btn-secondary !min-h-7 text-[11px]"
                      title={tr("ui_portrait_match_open_x_with_promo_copy_and")}
                      onClick={() => {
                        const ok = openShareToX({
                          project,
                          projectId,
                          outputUrl: assembled.outputUrl,
                          outputPath: assembled.outputPath,
                          durationSec: assembled.visualDur || assembled.targetDur || null,
                        });
                        if (ok) toast.success(tr("ui_portrait_match_x_opened_confirm_there_to_publish"));
                        else toast.error(tr("ui_portrait_match_couldn_t_open_x_sharing"));
                      }}
                    >
                      <Share2 className="h-3 w-3" />{" "}{tr("ui_portrait_match_share_to_x")}</button>
                  </div>
                  <video src={assembled.outputUrl} className="max-h-80 w-full rounded-xl object-contain" controls playsInline />
                </div>
              ) : null}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {shots.map((s) => (
              <ShotCard key={s.id} projectId={projectId} shot={s} />
            ))}
          </div>
        </section>
      )}
    </PageShell>
  );
}
