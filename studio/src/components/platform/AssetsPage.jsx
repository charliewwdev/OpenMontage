import { useEffect, useRef, useState } from "react";
import {
  CheckSquare,
  Copy,
  FileText,
  Filter,
  FolderOpen,
  Image as ImageIcon,
  Lightbulb,
  Loader2,
  Plus,
  Search,
  Trash2,
  Upload,
  Video,
  X,
} from "lucide-react";
import { api } from "../../api";
import { getToken } from "../../lib/auth";
import { ConfirmDialog } from "../ConfirmDialog";
import { toast } from "../../lib/toast";
import { PageShell } from "./PageShell";
import { Lightbox } from "../Lightbox";
import { ModalOverlay } from "../ModalPortal";
import { PromptLibraryTab } from "./PromptLibraryTab";

import { tr, localized, useLocale } from "../../lib/i18n";

const PAGE_SIZE = 60;
const PROMPT_PAGE_SIZE = 60;

const KIND_FILTERS = localized(() => [
  ["all", tr("ui_assets_all")],
  ["image", tr("ui_assets_images")],
  ["video", tr("ui_assets_videos")],
  ["audio", tr("ui_assets_audio")],
  ["doc", tr("ui_assets_docs")],
]);

const SOURCE_FILTERS = localized(() => [
  ["all", tr("ui_assets_all_sources")],
  ["upload", tr("ui_assets_uploaded")],
  ["ai", tr("ui_assets_ai_generated")],
]);

const SORT_FILTERS = localized(() => [
  ["latest", tr("ui_assets_newest")],
  ["oldest", tr("ui_assets_oldest")],
  ["hot", tr("ui_assets_popular")],
]);

const PROMPT_SORTS = localized(() => [
  ["default", tr("ui_assets_default")],
  ["latest", tr("ui_assets_newest")],
  ["oldest", tr("ui_assets_oldest")],
  ["name", tr("ui_assets_name")],
]);

const ASSET_CATS = [
  {
    id: "all",

    get label() {
      return tr("ui_assets_all_categories");
    }
  },
  {
    id: "character",

    get label() {
      return tr("ui_assets_character");
    }
  },
  {
    id: "scene",

    get label() {
      return tr("ui_assets_scene");
    }
  },
  {
    id: "prop",

    get label() {
      return tr("ui_assets_prop");
    }
  },
  {
    id: "style",

    get label() {
      return tr("ui_assets_style");
    }
  },
  {
    id: "storyboard",

    get label() {
      return tr("ui_assets_storyboard");
    }
  },
  {
    id: "final",

    get label() {
      return tr("ui_assets_final_cut");
    }
  },
  {
    id: "music",

    get label() {
      return tr("ui_assets_music");
    }
  },
  {
    id: "voice",

    get label() {
      return tr("ui_assets_voice");
    }
  },
  {
    id: "audio",

    get label() {
      return tr("ui_assets_audio_2");
    }
  },
  {
    id: "sfx",

    get label() {
      return tr("ui_assets_sound_effect");
    }
  },
  {
    id: "image",

    get label() {
      return tr("ui_assets_image");
    }
  },
  {
    id: "video",

    get label() {
      return tr("ui_assets_video");
    }
  },
  {
    id: "other",

    get label() {
      return tr("ui_assets_other");
    }
  },
];

const PROMPT_CATS = [
  {
    id: "all",

    get label() {
      return tr("ui_assets_all");
    }
  },
  {
    id: "general",

    get label() {
      return tr("ui_assets_general");
    }
  },
  {
    id: "style",

    get label() {
      return tr("ui_assets_style_2");
    }
  },
  {
    id: "composition",

    get label() {
      return tr("ui_assets_composition");
    }
  },
  {
    id: "lighting",

    get label() {
      return tr("ui_assets_lighting");
    }
  },
  {
    id: "character",

    get label() {
      return tr("ui_assets_people");
    }
  },
  {
    id: "scene",

    get label() {
      return tr("ui_assets_scene_2");
    }
  },
  {
    id: "camera",

    get label() {
      return tr("ui_assets_camera_moves");
    }
  },
  {
    id: "quality",

    get label() {
      return tr("ui_assets_image_quality");
    }
  },
  {
    id: "audio",

    get label() {
      return tr("ui_assets_audio");
    }
  },
  {
    id: "text",

    get label() {
      return tr("ui_assets_text");
    }
  },
  {
    id: "template",

    get label() {
      return tr("ui_assets_template");
    }
  },
];

function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("read failed"));
    reader.readAsDataURL(file);
  });
}

function Chip({ active, children, onClick, className = "" }) {
  useLocale();
  return (
    <button
      type="button"
      className={`${active ? "chip-active" : "chip"} shrink-0 whitespace-nowrap ${className}`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function FilterRow({ children, scroll = false }) {
  useLocale();
  if (scroll) {
    return (
      <div className="mb-3 overflow-x-auto pb-1 [scrollbar-width:thin] [-ms-overflow-style:auto]">
        <div className="flex w-max items-center gap-2 pr-2">{children}</div>
      </div>
    );
  }
  return <div className="mb-3 flex flex-wrap items-center gap-2">{children}</div>;
}

function SortLink({ active, children, onClick }) {
  useLocale();
  return (
    <button
      type="button"
      className={`shrink-0 text-sm font-medium transition ${
        active ? "text-[#8b7cff]" : "text-white/45 hover:text-white/75"
      }`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

export function AssetsPage({ onUsePrompt, onUseInNewProject, authed = false, onRequireAuth }) {
  useLocale();
  const [tab, setTab] = useState("assets");
  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [source, setSource] = useState("all");
  const [category, setCategory] = useState("all");
  const [health, setHealth] = useState("healthy");
  const [sort, setSort] = useState("latest");
  const [preview, setPreview] = useState(null);
  const [total, setTotal] = useState(0);
  const [brokenCount, setBrokenCount] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [nextOffset, setNextOffset] = useState(null);
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const fileRef = useRef(null);
  const moreSentinelRef = useRef(null);

  const [prompts, setPrompts] = useState([]);
  const [promptCategory, setPromptCategory] = useState("all");
  const [promptQuery, setPromptQuery] = useState("");
  const [promptSort, setPromptSort] = useState("default");
  const [promptLoading, setPromptLoading] = useState(false);
  const [editor, setEditorState] = useState(null);
  // "My prompts" are per account. readOnly: "login" (signed out) | "shared_demo" (shared demo account) | null.
  const [promptsReadOnly, setPromptsReadOnly] = useState(null);
  const [promptError, setPromptError] = useState("");
  const [promptNextOffset, setPromptNextOffset] = useState(null);
  const [promptLoadingMore, setPromptLoadingMore] = useState(false);
  const [promptLimits, setPromptLimits] = useState({ titleMax: 120, textMax: 8000 });
  const [pendingDelete, setPendingDelete] = useState(null);
  const promptReq = useRef(0);
  const promptsNeedLogin = Boolean(promptsReadOnly);
  // Re-fetch (and drop the previous account's list) whenever the session changes.
  const sessionToken = getToken();
  const askLogin = () => window.dispatchEvent(new CustomEvent("om:need-auth", { detail: { path: "/api/platform/prompts" } }));
  const readOnlyMessage = () =>
    promptsReadOnly === "shared_demo" ? tr("ui_assets_prompts_shared_demo") : tr("ui_assets_prompts_sign_in_to_view");
  const setEditor = (next) => {
    if (next && typeof next !== "function" && promptsReadOnly) {
      toast.info(readOnlyMessage());
      askLogin();
      return;
    }
    setEditorState(next);
  };

  const refreshAssets = async ({ append = false, offset = 0 } = {}) => {
    if (append) setLoadingMore(true);
    else setLoading(true);
    try {
      const q = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
        kind,
        source,
        category,
        sort,
        health,
      });
      if (query.trim()) q.set("q", query.trim());
      const data = await api(`/api/platform/assets?${q.toString()}`);
      const batch = data.assets || [];
      setAssets((prev) => (append ? [...prev, ...batch] : batch));
      setTotal(data.total || batch.length);
      setBrokenCount(Number(data.brokenCount) || 0);
      setHasMore(Boolean(data.hasMore));
      setNextOffset(data.nextOffset ?? null);
    } catch (error) {
      toast.error(String(error.message || error));
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  };

  const refreshPrompts = async ({ append = false } = {}) => {
    const reqId = ++promptReq.current;
    if (append) setPromptLoadingMore(true);
    else {
      setPromptLoading(true);
      setPromptError("");
    }
    try {
      const sortKey = promptSort === "default" ? "latest" : promptSort;
      const offset = append ? promptNextOffset ?? prompts.length : 0;
      const q = new URLSearchParams({
        category: promptCategory,
        sort: sortKey,
        limit: String(PROMPT_PAGE_SIZE),
        offset: String(offset),
      });
      if (promptQuery.trim()) q.set("q", promptQuery.trim());
      const data = await api(`/api/platform/prompts?${q.toString()}`);
      if (reqId !== promptReq.current) return;
      const batch = (data.prompts || []).filter((x) => x && x.id);
      setPrompts((prev) => (append ? [...prev, ...batch.filter((b) => !prev.some((p) => p.id === b.id))] : batch));
      setPromptNextOffset(data.nextOffset ?? null);
      setPromptsReadOnly(data.readOnlyReason || (data.requiresLogin ? "login" : null));
      if (data.limits) setPromptLimits((prev) => ({ ...prev, ...data.limits }));
    } catch (error) {
      if (reqId !== promptReq.current) return;
      const msg = String(error.message || error);
      if (append) toast.error(msg);
      else {
        setPromptError(msg);
        setPrompts([]);
      }
    } finally {
      if (reqId === promptReq.current) {
        setPromptLoading(false);
        setPromptLoadingMore(false);
      }
    }
  };

  useEffect(() => {
    // Never show one account's prompts to the next one while the new list loads.
    setPrompts([]);
    setPromptNextOffset(null);
    setEditorState(null);
    setPendingDelete(null);
  }, [sessionToken]);

  useEffect(() => {
    if (tab !== "assets") return;
    const timer = setTimeout(() => void refreshAssets({ offset: 0 }), query ? 280 : 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, kind, source, category, health, sort, query]);

  useEffect(() => {
    if (tab !== "prompts") return;
    const timer = setTimeout(() => void refreshPrompts(), promptQuery ? 280 : 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, promptCategory, promptSort, promptQuery, sessionToken]);

  useEffect(() => {
    if (tab !== "assets" || !hasMore || loadingMore) return;
    const node = moreSentinelRef.current;
    if (!node) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          void refreshAssets({ append: true, offset: nextOffset ?? assets.length });
        }
      },
      { rootMargin: "240px" },
    );
    io.observe(node);
    return () => io.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, hasMore, loadingMore, nextOffset, assets.length]);

  const onUploadFiles = async (fileList) => {
    const files = [...(fileList || [])];
    if (!files.length) return;
    setUploading(true);
    let ok = 0;
    try {
      for (const file of files) {
        const dataUrl = await readAsDataUrl(file);
        await api("/api/platform/assets/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            dataUrl,
            filename: file.name,
            category: category === "all" ? "" : category,
          }),
        });
        ok += 1;
      }
      toast.success(tr("ui_assets_uploaded_assets", {
        ok: ok
      }));
      setSource("upload");
      await refreshAssets({ offset: 0 });
    } catch (error) {
      toast.error(String(error.message || error));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const toggleSelect = (id) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const deleteSelected = async () => {
    const picked = assets.filter((a) => selectedIds.has(a.id || `${a.projectId}-${a.path}`));
    if (!picked.length) return;
    if (!window.confirm(tr("ui_assets_delete_the_selected_assets", {
      length: picked.length
    }))) return;
    try {
      await api("/api/platform/assets", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: picked.map((a) => ({ projectId: a.projectId, path: a.path })),
        }),
      });
      toast.success(tr("ui_assets_deleted"));
      setSelectedIds(new Set());
      setSelectMode(false);
      await refreshAssets({ offset: 0 });
    } catch (error) {
      toast.error(String(error.message || error));
    }
  };

  const savePrompt = async () => {
    const draft = editor;
    if (!draft?.text?.trim()) return toast.error(tr("ui_assets_please_enter_the_prompt_content"));
    if (String(draft.id || "").startsWith("tmp-")) return toast.info(tr("ui_assets_prompts_wait_saving"));
    const isEdit = Boolean(draft.id);
    const previous = isEdit ? prompts.find((p) => p.id === draft.id) : null;
    const tempId = isEdit ? draft.id : `tmp-${Date.now()}`;
    const optimistic = {
      ...(previous || {}),
      id: tempId,
      title: (draft.title || "").trim() || draft.text.trim().slice(0, 40),
      text: draft.text.trim(),
      category: draft.category || "general",
      updatedAt: Date.now() / 1000,
      pending: true,
    };
    // Optimistic update; rolled back below if the server refuses.
    setPrompts((prev) => (isEdit ? prev.map((p) => (p.id === draft.id ? optimistic : p)) : [optimistic, ...prev]));
    setEditorState(null);
    try {
      const data = await api("/api/platform/prompts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: draft.id || undefined,
          title: draft.title || "",
          text: draft.text,
          category: draft.category || "general",
          origin: draft.origin || undefined,
        }),
      });
      const saved = data.prompt;
      setPrompts((prev) => [saved, ...prev.filter((p) => p.id !== tempId && p.id !== saved.id)]);
      toast.success(isEdit ? tr("ui_assets_prompt_updated") : tr("ui_assets_prompt_created"));
    } catch (error) {
      setPrompts((prev) =>
        isEdit && previous ? prev.map((p) => (p.id === draft.id ? previous : p)) : prev.filter((p) => p.id !== tempId),
      );
      setEditorState(draft); // keep what the user typed
      if (error?.status === 401) {
        toast.info(tr("ui_assets_prompts_sign_in_to_view"));
        askLogin();
        return;
      }
      if (error?.status === 404 && isEdit) {
        setEditorState(null);
        setPrompts((prev) => prev.filter((p) => p.id !== draft.id));
      }
      toast.error(String(error.message || error));
    }
  };

  const removePrompt = (id) => {
    if (String(id || "").startsWith("tmp-")) return toast.info(tr("ui_assets_prompts_wait_saving"));
    const item = prompts.find((p) => p.id === id);
    if (item) setPendingDelete(item);
  };

  const confirmRemovePrompt = async () => {
    const item = pendingDelete;
    setPendingDelete(null);
    if (!item) return;
    const index = prompts.findIndex((p) => p.id === item.id);
    setPrompts((prev) => prev.filter((p) => p.id !== item.id));
    try {
      await api(`/api/platform/prompts/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      toast.success(tr("ui_assets_deleted"));
    } catch (error) {
      if (error?.status === 404) {
        toast.info(tr("ui_assets_prompts_already_deleted"));
        return;
      }
      setPrompts((prev) => {
        if (prev.some((p) => p.id === item.id)) return prev;
        const next = [...prev];
        next.splice(Math.max(0, Math.min(index, next.length)), 0, item);
        return next;
      });
      if (error?.status === 401) askLogin();
      toast.error(String(error.message || error));
    }
  };

  return (
    <PageShell
      eyebrow="Library"
      title={tr("ui_assets_my_assets")}
      description={tr("ui_assets_manage_uploads_ai_results_and_your")}
    >
      <input
        ref={fileRef}
        type="file"
        accept="image/*,video/mp4,video/webm,audio/wav,audio/mpeg,.svg,.pdf,.txt,.md,.docx"
        multiple
        className="hidden"
        onChange={(e) => void onUploadFiles(e.target.files)}
      />

      {/* Row 1: 文件夹图标 + 素材/提示词 | 上传·选择 — 对齐有彩 */}
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <FolderOpen className="h-4 w-4 shrink-0 text-white/40" aria-hidden />
          <Chip active={tab === "assets"} onClick={() => setTab("assets")}>{tr("ui_assets_assets")}</Chip>
          <Chip active={tab === "prompts"} onClick={() => setTab("prompts")}>{tr("ui_assets_my_prompts")}</Chip>
          <Chip active={tab === "library"} onClick={() => setTab("library")}>{tr("ui_assets_prompt_library")}</Chip>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {tab === "assets" ? (
            <>
              {selectMode ? (
                <button
                  type="button"
                  className="btn-secondary !min-h-9 !px-3"
                  disabled={!selectedIds.size}
                  onClick={() => void deleteSelected()}
                >
                  <Trash2 className="h-3.5 w-3.5" />{tr("ui_assets_delete", {
                    0: selectedIds.size || ""
                  })}</button>
              ) : (
                <button
                  type="button"
                  className="btn-secondary !min-h-9 !px-3"
                  disabled={uploading}
                  onClick={() => fileRef.current?.click()}
                >
                  {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}{tr("ui_assets_upload")}</button>
              )}
              <button
                type="button"
                className={selectMode ? "btn-primary !min-h-9 !px-3" : "btn-secondary !min-h-9 !px-3"}
                onClick={() => {
                  setSelectMode((v) => !v);
                  setSelectedIds(new Set());
                }}
              >
                <CheckSquare className="h-3.5 w-3.5" />
                {selectMode ? tr("ui_assets_cancel") : tr("ui_assets_select")}
              </button>
            </>
          ) : tab === "prompts" ? (
            <button
              type="button"
              className="btn-primary !min-h-9 !px-3"
              onClick={() =>
                setEditor({
                  title: "",
                  text: "",
                  category: promptCategory === "all" ? "general" : promptCategory,
                })
              }
            >
              <Plus className="h-3.5 w-3.5" />{" "}{tr("ui_assets_new")}</button>
          ) : null}
        </div>
      </div>

      {tab === "assets" ? (
        <>
          {/* Row 2: 类型 */}
          <FilterRow scroll>
            {KIND_FILTERS.map(([value, label]) => (
              <Chip key={value} active={kind === value} onClick={() => setKind(value)}>
                {label}
              </Chip>
            ))}
          </FilterRow>

          {/* Row 3: 来源 */}
          <FilterRow scroll>
            {SOURCE_FILTERS.map(([value, label]) => (
              <Chip key={value} active={source === value} onClick={() => setSource(value)}>
                {label}
              </Chip>
            ))}
          </FilterRow>

          {/* Row 3b: 质量（默认隐藏损坏文件） */}
          <FilterRow scroll>
            {[
              ["healthy", tr("ui_assets_healthy_only")],
              ["broken", tr("ui_assets_broken", {
                0: brokenCount ? ` ${brokenCount}` : ""
              })],
              ["all", tr("ui_assets_all_incl_broken")],
            ].map(([value, label]) => (
              <Chip key={value} active={health === value} onClick={() => setHealth(value)}>
                {label}
              </Chip>
            ))}
          </FilterRow>

          {/* Row 4: 分类横滑 */}
          <FilterRow scroll>
            {ASSET_CATS.map((cat) => (
              <Chip key={cat.id} active={category === cat.id} onClick={() => setCategory(cat.id)}>
                {cat.label}
              </Chip>
            ))}
          </FilterRow>

          {/* Row 5: 排序文字链 + 搜索 */}
          <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="flex shrink-0 items-center gap-3">
              <Filter className="h-3.5 w-3.5 text-white/35" aria-hidden />
              {SORT_FILTERS.map(([value, label]) => (
                <SortLink key={value} active={sort === value} onClick={() => setSort(value)}>
                  {label}
                </SortLink>
              ))}
            </div>
            <label className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]" />
              <input
                className="field !pl-10"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={tr("ui_assets_search_assets")}
              />
            </label>
          </div>

          {loading && !assets.length ? (
            <div className="panel flex items-center justify-center gap-2 py-20 text-sm text-[var(--muted)]">
              <Loader2 className="h-4 w-4 animate-spin" />{" "}{tr("ui_assets_loading_assets")}</div>
          ) : !assets.length ? (
            <div className="panel flex flex-col items-center justify-center gap-4 py-20 text-center">
              <p className="text-sm text-[var(--muted)]">{tr("ui_assets_no_assets_yet_upload_reference_images")}</p>
              <button type="button" className="btn-primary" disabled={uploading} onClick={() => fileRef.current?.click()}>
                <Upload className="h-3.5 w-3.5" />{" "}{tr("ui_assets_upload_assets")}</button>
            </div>
          ) : (
            <>
              <div className="mb-3 text-xs text-white/35">{tr("ui_assets_total", {
                  total: total
                })}</div>
              <div className="columns-2 gap-3 sm:columns-3 lg:columns-4 xl:columns-5 2xl:columns-6">
                {assets.map((item) => {
                  const id = item.id || `${item.projectId}-${item.path}`;
                  const selected = selectedIds.has(id);
                  const catLabel = ASSET_CATS.find((c) => c.id === item.category)?.label || item.category;
                  const isMedia = item.kind === "image" || item.kind === "video";
                  return (
                    <button
                      key={id}
                      type="button"
                      className={`panel relative mb-3 w-full break-inside-avoid overflow-hidden text-left transition hover:-translate-y-0.5 hover:border-white/20 ${
                        selected ? "border-[#7c6cff]/70 ring-1 ring-[#7c6cff]/40" : ""
                      }`}
                      onClick={() => {
                        if (selectMode) toggleSelect(id);
                        else setPreview(item);
                      }}
                    >
                      {selectMode ? (
                        <span
                          className={`absolute left-2 top-2 z-10 flex h-5 w-5 items-center justify-center rounded border text-[10px] ${
                            selected ? "border-[#7c6cff] bg-[#7c6cff] text-white" : "border-white/40 bg-black/50 text-transparent"
                          }`}
                        >
                          ✓
                        </span>
                      ) : null}
                      <div
                        className={`relative bg-[#11131a] ${
                          isMedia && !item.broken
                            ? ""
                            : "flex aspect-[4/3] items-center justify-center"
                        }`}
                      >
                        {item.broken ? (
                          <div className="flex flex-col items-center gap-1 px-3 text-center text-[11px] text-[#f87171]">
                            <ImageIcon className="h-7 w-7 opacity-70" />{tr("ui_assets_broken_empty_file")}</div>
                        ) : item.kind === "video" ? (
                          <video
                            src={item.url}
                            className="block w-full h-auto"
                            muted
                            playsInline
                            preload="metadata"
                          />
                        ) : item.kind === "image" ? (
                          <img
                            src={item.url}
                            alt=""
                            className="block w-full h-auto"
                            loading="lazy"
                          />
                        ) : item.kind === "doc" ? (
                          <FileText className="h-8 w-8 text-white/30" />
                        ) : (
                          <ImageIcon className="h-8 w-8 text-white/30" />
                        )}
                        {item.broken ? (
                          <span className="absolute right-2 top-2 rounded bg-[#7f1d1d]/90 px-1.5 py-0.5 text-[10px] text-[#fecaca]">{tr("ui_assets_qa_failed")}</span>
                        ) : null}
                      </div>
                      <div className="p-3">
                        <div className="truncate text-sm font-semibold">{item.name || item.projectTitle}</div>
                        <div className="mt-1 truncate text-[11px] text-[var(--muted)]">
                          {catLabel} · {item.source === "upload" ? tr("ui_assets_upload") : tr("ui_assets_ai_generated_2")}
                          {item.broken && item.qaReason ? ` · ${item.qaReason}` : ""}
                        </div>
                        <div className="mt-2 flex items-center gap-2 text-[10px] text-white/40">
                          {item.kind === "video" ? <Video className="h-3 w-3" /> : <ImageIcon className="h-3 w-3" />}
                          {(item.size / 1024).toFixed(0)} KB
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </>
          )}

          {hasMore ? (
            <div ref={moreSentinelRef} className="mt-6 flex h-8 items-center justify-center" aria-hidden>
              {loadingMore ? <Loader2 className="h-4 w-4 animate-spin text-white/35" /> : null}
            </div>
          ) : null}
        </>
      ) : tab === "library" ? (
        <PromptLibraryTab authed={authed} onRequireAuth={onRequireAuth} onUseInNewProject={onUseInNewProject} />
      ) : (
        <>
          <FilterRow scroll>
            {PROMPT_CATS.map((cat) => (
              <Chip key={cat.id} active={promptCategory === cat.id} onClick={() => setPromptCategory(cat.id)}>
                {cat.label}
              </Chip>
            ))}
          </FilterRow>

          <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="flex shrink-0 items-center gap-3">
              <Filter className="h-3.5 w-3.5 text-white/35" aria-hidden />
              {PROMPT_SORTS.map(([value, label]) => (
                <SortLink key={value} active={promptSort === value} onClick={() => setPromptSort(value)}>
                  {label}
                </SortLink>
              ))}
            </div>
            <label className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]" />
              <input
                className="field !pl-10"
                value={promptQuery}
                onChange={(e) => setPromptQuery(e.target.value)}
                placeholder={tr("ui_assets_search_prompts")}
              />
            </label>
          </div>

          {promptLoading && !prompts.length ? (
            <div className="panel flex items-center justify-center gap-2 py-20 text-sm text-[var(--muted)]">
              <Loader2 className="h-4 w-4 animate-spin" />{" "}{tr("ui_assets_loading_prompts")}</div>
          ) : promptError && !prompts.length ? (
            <div className="panel flex flex-col items-center gap-3 py-20 text-center text-sm text-[var(--muted)]" role="alert">
              <span className="text-white/80">{tr("ui_assets_prompts_load_failed")}</span>
              <span className="text-xs">{promptError}</span>
              <button type="button" className="btn-secondary !min-h-9 !px-4" onClick={() => void refreshPrompts()}>
                {tr("ui_assets_prompts_retry")}
              </button>
            </div>
          ) : !prompts.length ? (
            promptsNeedLogin ? (
              <div className="panel flex flex-col items-center gap-3 py-20 text-center text-sm text-[var(--muted)]">
                <span className="max-w-md">{readOnlyMessage()}</span>
                <button type="button" className="btn-primary !min-h-9 !px-4" onClick={askLogin}>
                  {promptsReadOnly === "shared_demo" ? tr("ui_assets_prompts_switch_account") : tr("ui_assets_prompts_sign_in")}
                </button>
              </div>
            ) : (
              <div className="panel py-20 text-center text-sm text-[var(--muted)]">{tr("ui_assets_no_prompts_yet_click_new_to")}</div>
            )
          ) : (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {prompts.map((item) => (
                <article key={item.id} className="panel flex flex-col p-5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="label">
                        {PROMPT_CATS.find((c) => c.id === item.category)?.label || item.category || tr("ui_assets_general")}
                      </span>
                      <h3 className="mt-2 text-sm font-semibold text-white">{item.title || tr("ui_assets_untitled")}</h3>
                    </div>
                    <button type="button" className="btn-secondary !min-h-8 !px-2" onClick={() => void removePrompt(item.id)}>
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                  <p className="mt-2 line-clamp-6 flex-1 text-sm leading-7 text-white/80">{item.text}</p>
                  {item.origin?.attribution ? (
                    <p className="mt-2 text-[10px] leading-5 text-white/40">
                      {item.origin.license ? `${item.origin.license} · ` : ""}
                      {item.origin.attribution}
                    </p>
                  ) : null}
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn-secondary flex-1"
                      onClick={async () => {
                        await navigator.clipboard.writeText(item.text);
                        toast.success(tr("ui_assets_copied"));
                      }}
                    >
                      <Copy className="h-3.5 w-3.5" />{" "}{tr("ui_assets_copy")}</button>
                    <button type="button" className="btn-secondary flex-1" onClick={() => setEditor({ ...item })}>{tr("ui_assets_edit")}</button>
                    <button type="button" className="btn-primary flex-1" onClick={() => onUsePrompt?.(item.text)}>
                      <Lightbulb className="h-3.5 w-3.5" />{" "}{tr("ui_assets_use_it")}</button>
                  </div>
                </article>
              ))}
            </div>
          )}
          {prompts.length && promptNextOffset != null ? (
            <div className="mt-6 flex justify-center">
              <button
                type="button"
                className="btn-secondary !min-h-9 !px-4"
                disabled={promptLoadingMore}
                onClick={() => void refreshPrompts({ append: true })}
              >
                {promptLoadingMore ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                {tr("ui_assets_prompts_load_more")}
              </button>
            </div>
          ) : null}
        </>
      )}

      <Lightbox src={preview?.kind === "image" ? preview.url : null} alt={preview?.path} onClose={() => setPreview(null)} />
      {preview?.kind === "video" ? (
        <ModalOverlay onClose={() => setPreview(null)} className="bg-black/80" zClass="z-[200]" role="dialog">
          <div
            className="relative my-auto w-fit max-w-[min(92vw,720px)]"
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              className="absolute right-2 top-2 z-10 rounded-full bg-black/65 px-3 py-1 text-sm text-white hover:bg-black/80"
              onClick={() => setPreview(null)}
            >{tr("ui_assets_close")}</button>
            <video
              src={preview.url}
              controls
              autoPlay
              playsInline
              className="block max-h-[min(78dvh,78vh)] w-auto max-w-full rounded-xl bg-black shadow-2xl"
            />
          </div>
        </ModalOverlay>
      ) : null}

      {editor ? (
        <ModalOverlay onClose={() => setEditor(null)} className="bg-[#09101d]/80 backdrop-blur-sm">
          <div className="panel my-auto w-full max-w-lg p-5" onMouseDown={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-base font-semibold">{editor.id ? tr("ui_assets_edit_prompt") : tr("ui_assets_new_prompt")}</h3>
              <button type="button" className="rounded-full bg-white/10 p-1.5" onClick={() => setEditor(null)}>
                <X className="h-4 w-4" />
              </button>
            </div>
            <label className="block">
              <span className="label">{tr("ui_assets_title")}</span>
              <input
                className="field mt-1"
                value={editor.title || ""}
                maxLength={promptLimits.titleMax}
                onChange={(e) => setEditor((prev) => ({ ...prev, title: e.target.value }))}
                placeholder={tr("ui_assets_optional")}
              />
            </label>
            <label className="mt-3 block">
              <span className="label">{tr("ui_assets_category")}</span>
              <select
                className="field mt-1"
                value={editor.category || "general"}
                onChange={(e) => setEditor((prev) => ({ ...prev, category: e.target.value }))}
              >
                {PROMPT_CATS.filter((c) => c.id !== "all").map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="mt-3 block">
              <span className="label">{tr("ui_assets_content")}</span>
              <textarea
                className="field mt-1 min-h-40 resize-y leading-7"
                value={editor.text || ""}
                maxLength={promptLimits.textMax}
                onChange={(e) => setEditor((prev) => ({ ...prev, text: e.target.value }))}
                placeholder={tr("ui_assets_write_a_reusable_creative_prompt")}
              />
            </label>
            <div className="mt-4 flex gap-2">
              <button type="button" className="btn-secondary flex-1" onClick={() => setEditor(null)}>{tr("ui_assets_cancel")}</button>
              <button type="button" className="btn-primary flex-1" onClick={() => void savePrompt()}>{tr("ui_assets_save")}</button>
            </div>
          </div>
        </ModalOverlay>
      ) : null}
      <ConfirmDialog
        open={Boolean(pendingDelete)}
        danger
        title={tr("ui_assets_prompts_delete_title")}
        message={tr("ui_assets_prompts_delete_message", { title: pendingDelete?.title || tr("ui_assets_untitled") })}
        confirmLabel={tr("ui_assets_prompts_delete_confirm")}
        onConfirm={() => void confirmRemovePrompt()}
        onCancel={() => setPendingDelete(null)}
      />
    </PageShell>
  );
}
