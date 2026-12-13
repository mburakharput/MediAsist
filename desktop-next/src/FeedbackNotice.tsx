import { Children, isValidElement, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CircleAlert, CircleCheck, Info, LoaderCircle, X } from "lucide-react";

export type FeedbackTone = "info" | "progress" | "success" | "warning" | "error";

interface FeedbackNoticeProps {
  as?: "p" | "span" | "small" | "div";
  role?: "status" | "alert";
  className?: string;
  tone?: FeedbackTone;
  children: ReactNode;
  onDismiss?: () => void;
  dismissLabel?: string;
  persistent?: boolean;
}

function messageText(node: ReactNode): string {
  return Children.toArray(node).map((child) => {
    if (typeof child === "string" || typeof child === "number") return String(child);
    if (isValidElement<{ children?: ReactNode }>(child)) return messageText(child.props.children);
    return "";
  }).join(" ").trim();
}

function hasNoticeAction(node: ReactNode): boolean {
  return Children.toArray(node).some((child) =>
    isValidElement<{ children?: ReactNode }>(child) &&
    (child.type === "button" || child.type === "a" || hasNoticeAction(child.props.children)),
  );
}

// Explicit operation outcomes take precedence over wording (including file names).
export function inferFeedbackTone(text: string, role: "status" | "alert" = "status", className?: string): FeedbackTone {
  const message = text.toLocaleLowerCase("tr-TR");
  if (role === "alert" || className?.includes("error") || /^(hata|başarısız)\b/.test(message) ||
      /kaydedilemedi|tamamlanamadı|açılamadı|okunamadı|başarısız|yüklenemedi|kurulamadı|uygulanamadı|hazırlanamadı|taşınamadı|indirilemedi|doğrulanamadı|alınamadı|güncellenemedi|işlenemedi|oluşturulamadı|seçilemedi|uygulanmadı|geçersiz/.test(message)) return "error";
  if (/iptal edildi|durduruldu|uyarı|eksik|uyumsuz|çakış/.test(message)) return "warning";
  if (/(?:…|\.\.\.)$/.test(message)) return "progress";
  if (/sorunu bulunamadı|aynı içerikli kopya bulunamadı/.test(message)) return "success";
  if (/bulunamadı|kontrol edin/.test(message)) return "warning";
  if (/(?:başarılı|başarıyla|tamamlandı|kaydedildi|oluşturuldu|indirildi|uygulandı|eklendi|kopyalandı|yüklendi|taşındı|aktarıldı|doğrulandı|güncellendi|hazırlandı|analiz edildi|eşleştirildi|birleştirildi|paketlendi|eşitlendi|kuruldu|silindi|temizlendi|denetlendi|tarandı|listelendi|alındı|değiştirildi|kaydırıldı|korundu|incelendi|çevrildi|yayınlandı|hazır)(?![a-zçğıöşü])/.test(message)) return "success";
  if (!/bekliyor|gösteriliyor/.test(message) && /(?:ıyor|iyor|uyor|üyor|makta|mekte)(?:[. ]|$)/.test(message)) return "progress";
  return "info";
}

// The production header owns the shared destination. Standalone/development
// screens retain a normal-flow fallback; dialogs keep their notices locally.
function getFeedbackViewport(owner: HTMLElement): HTMLElement {
  const header = owner.querySelector<HTMLElement>(":scope > .workspace > .topbar .feedback-viewport[data-feedback-host='page']");
  if (header) return header;
  const existing = owner.querySelector<HTMLElement>(":scope > .feedback-viewport");
  if (existing) return existing;
  const viewport = owner.ownerDocument.createElement("div");
  viewport.className = "feedback-viewport";
  owner.append(viewport);
  return viewport;
}

const tonePriority: Record<FeedbackTone, number> = {
  error: 100, warning: 30, progress: 20, success: 10, info: 0,
};

function priority(notice: HTMLElement): number {
  const tone = notice.dataset.feedbackTone as FeedbackTone;
  return (tonePriority[tone] ?? 0) + (notice.dataset.feedbackAction === "true" ? 35 : 0);
}

/** One non-overlapping notification slot, shared by the active page and its tabs. */
export function FeedbackArea({ scope }: { scope: string }) {
  const viewportRef = useRef<HTMLDivElement>(null);
  const [count, setCount] = useState(0);
  const [expanded, setExpanded] = useState(false);
  useLayoutEffect(() => { setExpanded(false); }, [scope]);
  useLayoutEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const refresh = () => {
      const notices = Array.from(viewport.children).filter((child): child is HTMLElement =>
        child instanceof HTMLElement && child.classList.contains("feedback-notice"));
      setCount(notices.length);
      if (notices.length <= 1) setExpanded(false);
      // Highest priority first; latest mounted wins ties. Keep a focused action
      // visible so incoming results do not interrupt keyboard interaction.
      const focused = notices.find((notice) => notice.contains(document.activeElement));
      const primary = focused ?? notices.reduce<HTMLElement | undefined>((best, notice) =>
        !best || priority(notice) >= priority(best) ? notice : best, undefined);
      for (const notice of notices) {
        const hidden = !expanded && notice !== primary;
        if (notice.hidden !== hidden) notice.hidden = hidden;
      }
    };
    refresh();
    const observer = new MutationObserver(refresh);
    observer.observe(viewport, { childList: true, subtree: true, attributes: true,
      attributeFilter: ["data-feedback-tone", "data-feedback-action"] });
    // Once an action loses focus, allow the most important notice to take over.
    viewport.addEventListener("focusout", refresh);
    return () => { observer.disconnect(); viewport.removeEventListener("focusout", refresh); };
  }, [expanded, scope]);
  return <div className="feedback-area" aria-label="Sayfa bildirimleri">
    <div ref={viewportRef} className="feedback-viewport" data-feedback-host="page" />
    {count > 1 && <button type="button" className="feedback-count" aria-expanded={expanded}
      aria-label={expanded ? "Diğer bildirimleri daralt" : `Diğer bildirimleri göster (${count - 1})`}
      title={expanded ? "Bildirimleri daralt" : "Diğer bildirimleri göster"}
      onClick={() => setExpanded((value) => !value)}>{expanded ? "Daralt" : `+${count - 1}`}</button>}
  </div>;
}

export function FeedbackNotice({ as: Tag = "p", role: originalRole = "status", className, tone, children, onDismiss, dismissLabel = "Bildirimi kapat", persistent = false }: FeedbackNoticeProps) {
  const anchorRef = useRef<HTMLSpanElement>(null);
  const [viewport, setViewport] = useState<HTMLElement | "inline" | null>(null);
  const noticeRef = useRef<HTMLElement | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  useLayoutEffect(() => {
    const source = anchorRef.current;
    if (!source) return;

    const updateViewport = () => {
      if (source.parentElement?.closest("[hidden], dialog:not([open])")) {
        setViewport(null);
        return;
      }
      if (source.closest('dialog[open], [role="dialog"]')) {
        setViewport("inline");
        return;
      }
      const owner = source.closest<HTMLElement>(".desktop-shell, .release-workspace") ?? source.ownerDocument.body;
      setViewport(getFeedbackViewport(owner));
    };

    updateViewport();
    const observer = new MutationObserver(updateViewport);
    for (let ancestor = source.parentElement; ancestor; ancestor = ancestor.parentElement) {
      observer.observe(ancestor, { attributes: true, attributeFilter: ["hidden", "open"] });
    }
    return () => observer.disconnect();
  }, []);

  const [dismissed, setDismissed] = useState<string>();
  const text = messageText(children);
  const intent = tone ?? inferFeedbackTone(text, originalRole, className);
  const id = `${intent}:${text}`;
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const delay = 5000;
  const remaining = useRef(delay);
  const action = hasNoticeAction(children);
  const autoDismiss = Boolean(text) && (intent === "success" || intent === "info") && !persistent && !action;
  const visible = Boolean(viewport && text && dismissed !== id);

  // Notices waiting behind the counter must not expire before they are seen.
  useLayoutEffect(() => {
    const element = noticeRef.current;
    if (!visible || !element) { setCollapsed(false); return; }
    const refresh = () => setCollapsed(Boolean(element.hidden));
    refresh();
    const observer = new MutationObserver(refresh);
    observer.observe(element, { attributes: true, attributeFilter: ["hidden"] });
    return () => observer.disconnect();
  }, [visible, viewport]);

  useEffect(() => {
    remaining.current = delay;
    setDismissed(undefined);
    setHovered(false);
    setFocused(false);
  }, [id, delay]);

  useEffect(() => {
    if (!viewport || !autoDismiss || hovered || focused || collapsed || dismissed === id) return;
    const startedAt = Date.now();
    const timer = window.setTimeout(() => setDismissed(id), remaining.current);
    return () => {
      window.clearTimeout(timer);
      remaining.current = Math.max(0, remaining.current - (Date.now() - startedAt));
    };
  }, [viewport, autoDismiss, hovered, focused, collapsed, id, dismissed]);
  const Icon = intent === "success" ? CircleCheck : intent === "progress" ? LoaderCircle : intent === "info" ? Info : CircleAlert;

  const notice = <Tag ref={(element: HTMLElement | null) => { noticeRef.current = element; }} role={intent === "error" ? "alert" : "status"}
      onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)} onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
      }}
      className={["feedback-notice", className].filter(Boolean).join(" ")} data-feedback-tone={intent} data-feedback-action={action}>
      <Icon className="feedback-notice-icon" size={15} aria-hidden="true" />
      <span className="feedback-notice-content">{children}</span>
      <button type="button" className="feedback-notice-close" aria-label={dismissLabel} onClick={onDismiss ?? (() => setDismissed(id))}>
        <X size={14} aria-hidden="true" />
      </button>
    </Tag>;
  return <>
    <span ref={anchorRef} hidden />
    {visible && (viewport === "inline" ? notice : viewport && createPortal(notice, viewport))}
  </>;
}
