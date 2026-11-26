import { useEffect, useRef, useState } from "react";
import {
  Copy,
  Download,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  UserRound,
  Wand2,
  X,
} from "lucide-react";
import { api } from "../../api";
import { toast } from "../../lib/toast";
import { PageShell } from "./PageShell";
import { Lightbox } from "../Lightbox";
import { ModalOverlay } from "../ModalPortal";
import { tr, useLocale } from "../../lib/i18n";

const PAGE_SIZE = 60;

const KIND_TABS = [
  { id: "all", labelKey: "ui_refs_all" },
  { id: "pose", labelKey: "ui_refs_poses" },
  { id: "costume", labelKey: "ui_refs_costumes" },
  { id: "portrait", labelKey: "ui_refs_portraits" },
];

function promptText(item, locale, angle = null) {
  let base;
  if ((locale || "").startsWith("zh")) {
    base = item?.promptZh || item?.prompt || item?.title || "";
  } else {
    base = item?.prompt || item?.promptZh || item?.titleEn || item?.title || "";
  }
  if (!angle) return base;
  const anglePart = (locale || "").startsWith("zh")
    ? angle.zh || angle.en || ""
    : angle.en || angle.zh || "";
  if (!anglePart) return base;
  return base ? `${base}, ${anglePart}` : anglePart;
}

function previewImage(item, angle) {
  if (angle) return angle.imageUrl || angle.thumbUrl || item?.imageUrl || item?.thumbUrl || "";
  return item?.imageUrl || item?.thumbUrl || "";
}

function imageCandidates(item, angle = null) {
  const list = [];
  const push = (u) => {
    if (u && !list.includes(u)) list.push(u);
  };
  if (angle) {
    push(angle.imageUrl);
    push(angle.thumbUrl);
    for (const u of angle.thumbFallbacks || []) push(u);
  }
  push(item?.thumbUrl);
  push(item?.imageUrl);
  push(item?.remoteImage);
  push(item?.remoteThumb);
  for (const u of item?.thumbFallbacks || []) push(u);
  return list;
}

function RefImg({ candidates, alt, className }) {
  const [idx, setIdx] = useState(0);
  const src = candidates[idx] || "";
  if (!src) {
    return (
      <div className={`flex items-center justify-center bg-black/40 text-white/25 ${className || ""}`}>
        <ImageIcon className="h-8 w-8" />
      </div>
    );
  }
  return (
    <img
      src={src}
      alt={alt || ""}
      className={className}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => {
        if (idx + 1 < candidates.length) setIdx((v) => v + 1);
      }}
    />
  );
}

export function RefsPage({ onUsePrompt, onStartPortrait }) {
  const { locale } = useLocale();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [category, setCategory] = useState("all");
  const [nsfw, setNsfw] = useState("hide");
  const [categories, setCategories] = useState([]);
  const [stats, setStats] = useState({});
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [nextOffset, setNextOffset] = useState(null);
  const [emptyCatalog, setEmptyCatalog] = useState(false);
  const [preview, setPreview] = useState(null);
  const [angleIndex, setAngleIndex] = useState(0);
  const [lightbox, setLightbox] = useState(null);
  const [mirroring, setMirroring] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const moreSentinelRef = useRef(null);

  const openPreview = (item) => {
    setPreview(item);
    setAngleIndex(0);
  };

  const previewAngles = Array.isArray(preview?.angles) ? preview.angles : [];
  const activeAngle = previewAngles[angleIndex] || null;
  const activeImage = preview ? previewImage(preview, activeAngle) : "";

  const refresh = async ({ append = false, offset = 0 } = {}) => {
    if (append) setLoadingMore(true);
    else setLoading(true);
    try {
      const q = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
        kind,
        category,
        nsfw,
        sort: "default",
      });
      if (query.trim()) q.set("q", query.trim());
      const data = await api(`/api/platform/refs?${q.toString()}`);
      const batch = data.items || [];
      setItems((prev) => (append ? [...prev, ...batch] : batch));
      setTotal(data.total || batch.length);
      setHasMore(Boolean(data.hasMore));
      setNextOffset(data.nextOffset ?? null);
      setStats(data.stats || {});
      setCategories(data.categories || []);
      setEmptyCatalog(Boolean(data.empty));
    } catch (error) {
      toast.error(String(error.message || error));
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => void refresh({ offset: 0 }), query ? 280 : 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, category, nsfw, query]);

  useEffect(() => {
    if (!hasMore || nextOffset == null) return;
    const node = moreSentinelRef.current;
    if (!node) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting) && !loadingMore && !loading) {
          void refresh({ append: true, offset: nextOffset });
        }
      },
      { rootMargin: "400px" },
    );
    io.observe(node);
    return () => io.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasMore, nextOffset, loadingMore, loading]);

  const seedCatalog = async () => {
    setSeeding(true);
    try {
      const data = await api("/api/platform/refs/seed", {
        method: "POST",
        body: JSON.stringify({ kinds: "pose,costume,portrait" }),
      });
      toast.success(tr("ui_refs_seeded", { count: data.imported || 0 }));
      void refresh({ offset: 0 });
    } catch (error) {
      toast.error(String(error.message || error));
    } finally {
      setSeeding(false);
    }
  };

  const mirrorThumbs = async () => {
    setMirroring(true);
    try {
      const data = await api("/api/platform/refs/mirror", {
        method: "POST",
        body: JSON.stringify({ limit: 200, kinds: kind === "all" ? "" : kind }),
      });
      toast.success(tr("ui_refs_mirrored", { count: data.downloaded || 0 }));
      void refresh({ offset: 0 });
    } catch (error) {
      toast.error(String(error.message || error));
    } finally {
      setMirroring(false);
    }
  };

  const regenerateItem = async (item) => {
    if (!item?.id) return;
    setRegenerating(true);
    try {
      const data = await api(`/api/platform/refs/${encodeURIComponent(item.id)}/regenerate`, {
        method: "POST",
        body: JSON.stringify({ ratio: "3:4" }),
      });
      const next = data.item || item;
      setPreview(next);
      setAngleIndex(0);
      toast.success(tr("ui_refs_regenerated"));
      void refresh({ offset: 0 });
    } catch (error) {
      toast.error(String(error.message || error));
    } finally {
      setRegenerating(false);
    }
  };

  const copyPrompt = async (item, lang = locale, angle = activeAngle) => {
    const text = promptText(item, lang, angle);
    try {
      await navigator.clipboard.writeText(text);
      toast.success(tr("ui_refs_copied"));
    } catch {
      toast.error(tr("ui_refs_copy_failed"));
    }
  };

  const usePrompt = (item) => {
    const text = promptText(item, locale, activeAngle);
    if (!text) return;
    onUsePrompt?.(text);
    toast.success(tr("ui_refs_sent_to_agent"));
  };

  const useForPortrait = (item) => {
    onStartPortrait?.({
      templateId: "ref1",
      title: item.title,
      prompt: promptText(item, "en", activeAngle),
      promptZh: promptText(item, "zh", activeAngle),
      refImageUrl: previewImage(item, activeAngle) || item.imageUrl || item.thumbUrl,
      refKind: item.kind,
      refId: item.id,
    });
  };

  return (
    <PageShell
      eyebrow={tr("ui_refs_eyebrow")}
      title={tr("ui_refs_title")}
      description={tr("ui_refs_desc")}
      actions={
        <div className="flex flex-wrap gap-2">
          {emptyCatalog ? (
            <button type="button" className="btn-primary" disabled={seeding} onClick={() => void seedCatalog()}>
              {seeding ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              <span className="ml-2">{tr("ui_refs_seed")}</span>
            </button>
          ) : (
            <button type="button" className="btn-ghost" disabled={mirroring} onClick={() => void mirrorThumbs()}>
              {mirroring ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              <span className="ml-2">{tr("ui_refs_mirror")}</span>
            </button>
          )}
        </div>
      }
    >
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-3">
          {KIND_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`shrink-0 text-sm font-medium transition ${
                kind === tab.id ? "text-[#8b7cff]" : "text-white/45 hover:text-white/75"
              }`}
              onClick={() => {
                setKind(tab.id);
                setCategory("all");
              }}
            >
              {tr(tab.labelKey)}
              {tab.id !== "all" && stats[tab.id] != null ? (
                <span className="ml-1 text-white/35">({stats[tab.id]})</span>
              ) : null}
            </button>
          ))}
        </div>
        <div className="relative ml-auto min-w-[12rem] flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-white/35" />
          <input
            className="input w-full pl-9"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={tr("ui_refs_search")}
          />
        </div>
        <select className="input w-auto" value={nsfw} onChange={(e) => setNsfw(e.target.value)}>
          <option value="hide">{tr("ui_refs_sfw")}</option>
          <option value="all">{tr("ui_refs_nsfw_all")}</option>
          <option value="only">{tr("ui_refs_nsfw_only")}</option>
        </select>
      </div>

      {categories.length > 0 ? (
        <div className="mb-4 flex flex-wrap gap-2">
          <button
            type="button"
            className={`rounded-full px-3 py-1 text-xs ${
              category === "all" ? "bg-white/15 text-white" : "bg-white/5 text-white/55 hover:bg-white/10"
            }`}
            onClick={() => setCategory("all")}
          >
            {tr("ui_refs_all_categories")}
          </button>
          {categories.map((c) => (
            <button
              key={c.id}
              type="button"
              className={`rounded-full px-3 py-1 text-xs ${
                category === c.id ? "bg-white/15 text-white" : "bg-white/5 text-white/55 hover:bg-white/10"
              }`}
              onClick={() => setCategory(c.id)}
            >
              {c.label}
              <span className="ml-1 opacity-50">{c.count}</span>
            </button>
          ))}
        </div>
      ) : null}

      <div className="mb-3 text-xs text-white/40">
        {tr("ui_refs_total", { total })}
        {emptyCatalog ? ` · ${tr("ui_refs_empty_hint")}` : null}
      </div>

      {loading ? (
        <div className="flex items-center gap-2 py-16 text-sm text-white/50">
          <Loader2 className="h-4 w-4 animate-spin" />
          {tr("ui_refs_loading")}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-white/10 px-6 py-16 text-center text-sm text-white/45">
          <ImageIcon className="mx-auto mb-3 h-8 w-8 opacity-40" />
          <p>{emptyCatalog ? tr("ui_refs_empty") : tr("ui_refs_no_match")}</p>
          {emptyCatalog ? (
            <button type="button" className="btn-primary mt-4" disabled={seeding} onClick={() => void seedCatalog()}>
              {seeding ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              <span className="ml-2">{tr("ui_refs_seed")}</span>
            </button>
          ) : null}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                className="group overflow-hidden rounded-xl border border-white/8 bg-white/[0.03] text-left transition hover:border-white/20 hover:bg-white/[0.06]"
                onClick={() => openPreview(item)}
              >
                <div className="relative aspect-[3/4] overflow-hidden bg-black/40">
                  <RefImg
                    candidates={imageCandidates(item)}
                    alt={item.title || item.id}
                    className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.03]"
                  />
                  <div className="absolute left-2 top-2 rounded bg-black/55 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-white/80">
                    {tr(`ui_refs_kind_${item.kind}`) || item.kind}
                  </div>
                </div>
                <div className="space-y-1 p-2.5">
                  <div className="line-clamp-2 text-xs font-medium leading-4 text-white/90">
                    {item.title || item.titleEn || item.id}
                  </div>
                  <div className="truncate text-[10px] text-white/40">{item.category || item.line || ""}</div>
                </div>
              </button>
            ))}
          </div>
          <div ref={moreSentinelRef} className="h-8" />
          {loadingMore ? (
            <div className="flex justify-center py-4 text-sm text-white/40">
              <Loader2 className="h-4 w-4 animate-spin" />
            </div>
          ) : null}
        </>
      )}

      {preview ? (
        <ModalOverlay onClose={() => setPreview(null)}>
          <div className="yc-frame relative mx-auto flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden">
            <button
              type="button"
              className="absolute right-3 top-3 z-10 rounded-full bg-black/50 p-2 text-white/70 hover:text-white"
              onClick={() => setPreview(null)}
            >
              <X className="h-4 w-4" />
            </button>
            <div className="grid max-h-[90vh] gap-0 overflow-y-auto md:grid-cols-2">
              <div className="bg-black/50">
                <button
                  type="button"
                  className="relative aspect-[3/4] w-full md:min-h-[420px]"
                  onClick={() => setLightbox(activeImage || imageCandidates(preview, activeAngle)[0] || "")}
                >
                  <RefImg
                    key={`${preview.id}-${angleIndex}`}
                    candidates={imageCandidates(preview, activeAngle)}
                    alt={preview.title}
                    className="h-full w-full object-contain"
                  />
                </button>
                {previewAngles.length > 1 ? (
                  <div className="flex gap-2 overflow-x-auto border-t border-white/10 p-2">
                    {previewAngles.map((angle, idx) => (
                      <button
                        key={`${angle.zh || angle.en || idx}`}
                        type="button"
                        className={`shrink-0 overflow-hidden rounded-lg border ${
                          idx === angleIndex ? "border-[#8b7cff]" : "border-white/10 opacity-70 hover:opacity-100"
                        }`}
                        onClick={() => setAngleIndex(idx)}
                      >
                        <RefImg
                          candidates={imageCandidates(preview, angle)}
                          alt={angle.zh || angle.en || ""}
                          className="h-16 w-12 object-cover"
                        />
                        <div className="bg-black/50 px-1 py-0.5 text-center text-[10px] text-white/70">
                          {locale?.startsWith("zh") ? angle.zh || angle.en : angle.en || angle.zh}
                        </div>
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
              <div className="flex flex-col gap-3 p-4 md:p-5">
                <div>
                  <div className="label !mb-1">
                    {tr(`ui_refs_kind_${preview.kind}`)}
                    {preview.sourceId ? ` · ${preview.sourceId}` : ""}
                    {previewAngles.length > 1
                      ? ` · ${tr("ui_refs_angles_count", { count: previewAngles.length })}`
                      : ""}
                  </div>
                  <h2 className="text-lg font-semibold">{preview.title}</h2>
                  {preview.titleEn && preview.titleEn !== preview.title ? (
                    <p className="mt-1 text-sm text-white/50">{preview.titleEn}</p>
                  ) : null}
                  {preview.titleJa ? <p className="mt-0.5 text-xs text-white/35">{preview.titleJa}</p> : null}
                  <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-white/45">
                    {preview.category ? (
                      <span className="rounded bg-white/8 px-2 py-0.5">{preview.category}</span>
                    ) : null}
                    {preview.line ? (
                      <span className="rounded bg-white/8 px-2 py-0.5">{preview.line}</span>
                    ) : null}
                    {preview.lineEn ? (
                      <span className="rounded bg-white/8 px-2 py-0.5">{preview.lineEn}</span>
                    ) : null}
                    {activeAngle ? (
                      <span className="rounded bg-[#8b7cff]/20 px-2 py-0.5 text-[#c4b5fd]">
                        {locale?.startsWith("zh") ? activeAngle.zh || activeAngle.en : activeAngle.en || activeAngle.zh}
                      </span>
                    ) : null}
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="rounded-lg bg-black/25 p-3">
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <span className="text-[10px] uppercase tracking-wide text-white/40">{tr("ui_refs_prompt_zh")}</span>
                      <button
                        type="button"
                        className="text-[10px] text-white/50 hover:text-white"
                        onClick={() => void copyPrompt(preview, "zh", activeAngle)}
                      >
                        {tr("ui_refs_copy")}
                      </button>
                    </div>
                    <p className="text-xs leading-5 text-white/80">{promptText(preview, "zh", activeAngle)}</p>
                  </div>
                  <div className="rounded-lg bg-black/25 p-3">
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <span className="text-[10px] uppercase tracking-wide text-white/40">{tr("ui_refs_prompt_en")}</span>
                      <button
                        type="button"
                        className="text-[10px] text-white/50 hover:text-white"
                        onClick={() => void copyPrompt(preview, "en", activeAngle)}
                      >
                        {tr("ui_refs_copy")}
                      </button>
                    </div>
                    <p className="text-xs leading-5 text-white/80">{promptText(preview, "en", activeAngle)}</p>
                  </div>
                </div>

                {preview.license ? (
                  <div className="text-[11px] text-white/35">
                    {preview.license}
                    {preview.attribution ? ` · ${preview.attribution}` : ""}
                  </div>
                ) : null}
                <div className="mt-auto flex flex-wrap gap-2 pt-2">
                  <button type="button" className="btn-ghost flex-1" onClick={() => void copyPrompt(preview)}>
                    <Copy className="mr-1.5 h-4 w-4" />
                    {tr("ui_refs_copy")}
                  </button>
                  <button type="button" className="btn-primary flex-1" onClick={() => usePrompt(preview)}>
                    <Wand2 className="mr-1.5 h-4 w-4" />
                    {tr("ui_refs_use_prompt")}
                  </button>
                  {(preview.kind === "portrait" || preview.kind === "pose" || preview.kind === "costume") &&
                  onStartPortrait ? (
                    <button type="button" className="btn-ghost flex-1" onClick={() => useForPortrait(preview)}>
                      <UserRound className="mr-1.5 h-4 w-4" />
                      {tr("ui_refs_use_portrait")}
                    </button>
                  ) : null}
                  {preview.license === "regeneratable" || preview.license === "studio-regenerated" ? (
                    <button
                      type="button"
                      className="btn-ghost flex-1"
                      disabled={regenerating}
                      onClick={() => void regenerateItem(preview)}
                    >
                      {regenerating ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-1.5 h-4 w-4" />}
                      {tr("ui_refs_regenerate")}
                    </button>
                  ) : null}
                </div>
              </div>
            </div>
          </div>
        </ModalOverlay>
      ) : null}

      {lightbox ? <Lightbox src={lightbox} onClose={() => setLightbox(null)} /> : null}
    </PageShell>
  );
}
