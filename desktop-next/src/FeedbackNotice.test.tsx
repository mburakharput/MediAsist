import type { ReactNode } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FeedbackArea, FeedbackNotice, inferFeedbackTone } from "./FeedbackNotice";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it.each([
  ["Dosyalar hedef klasörlere taşınıyor…", "progress"],
  ["4 dosya taşındı.", "success"],
  ["Dosya indirildi", "success"],
  ["Hedef adı güncellendi. Plan onay bekliyor.", "success"],
  ["Taşıma tamamlanamadı.", "error"],
  ["Hata: Erişim reddedildi.", "error"],
  ["Uyarı: Eksik bileşen var.", "warning"],
  ["Tarama durduruldu.", "warning"],
  ["Kalite sorunu bulunamadı.", "success"],
  ["Plan hazırlandığında hedef klasörler burada görünür.", "info"],
])("classifies %s as %s", (message, expected) => {
  expect(inferFeedbackTone(message)).toBe(expected);
});

it("uses explicit operation state instead of file names or native error text", () => {
  const { rerender } = render(<FeedbackNotice tone="progress">Dosyalar taşınıyor…</FeedbackNotice>);
  expect(screen.getByRole("status").getAttribute("data-feedback-tone")).toBe("progress");
  rerender(<FeedbackNotice tone="success">Dosya taşındı · Hata.mkv</FeedbackNotice>);
  expect(screen.getByRole("status").getAttribute("data-feedback-tone")).toBe("success");
  rerender(<FeedbackNotice tone="error">Erişim reddedildi.</FeedbackNotice>);
  expect(screen.getByRole("alert").getAttribute("data-feedback-tone")).toBe("error");
  rerender(<FeedbackNotice tone="warning">İşlem tamamlandı; bir ek dosya atlandı.</FeedbackNotice>);
  expect(screen.getByRole("status").getAttribute("data-feedback-tone")).toBe("warning");
});

it("reopens a dismissed progress notice when the same operation finishes", () => {
  const { rerender } = render(<FeedbackNotice tone="progress">Dosya işlemi</FeedbackNotice>);
  fireEvent.click(screen.getByRole("button", { name: "Bildirimi kapat" }));
  expect(screen.queryByRole("status")).toBeNull();
  rerender(<FeedbackNotice tone="success">Dosya işlemi</FeedbackNotice>);
  expect(screen.getByRole("status").getAttribute("data-feedback-tone")).toBe("success");
});

it("dismisses success after five visible seconds and pauses on hover", () => {
  vi.useFakeTimers();
  render(<FeedbackNotice tone="success">İşlem tamamlandı.</FeedbackNotice>);
  const notice = screen.getByRole("status");
  act(() => vi.advanceTimersByTime(2000));
  fireEvent.mouseEnter(notice);
  act(() => vi.advanceTimersByTime(10000));
  expect(screen.getByRole("status")).toBe(notice);
  fireEvent.mouseLeave(notice);
  act(() => vi.advanceTimersByTime(2999));
  expect(screen.getByRole("status")).toBe(notice);
  act(() => vi.advanceTimersByTime(1));
  expect(screen.queryByRole("status")).toBeNull();
});

it("keeps warnings and errors until explicitly dismissed", () => {
  vi.useFakeTimers();
  render(<>
    <FeedbackNotice tone="warning" dismissLabel="Uyarıyı kapat">Arşiv eksik.</FeedbackNotice>
    <FeedbackNotice tone="error" dismissLabel="Hatayı kapat">Taşıma başarısız.</FeedbackNotice>
  </>);
  act(() => vi.advanceTimersByTime(20000));
  expect(screen.getByRole("status")).toBeTruthy();
  expect(screen.getByRole("alert")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Uyarıyı kapat" }));
  fireEvent.click(screen.getByRole("button", { name: "Hatayı kapat" }));
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("keeps progress and action notices visible beyond the expiry time", () => {
  vi.useFakeTimers();
  render(<>
    <FeedbackNotice tone="progress">Arşiv taranıyor…</FeedbackNotice>
    <FeedbackNotice as="div" tone="info"><button>Sonucu aç</button></FeedbackNotice>
  </>);
  act(() => vi.advanceTimersByTime(15000));
  expect(screen.getByText("Arşiv taranıyor…")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Sonucu aç" })).toBeTruthy();
});

it("stacks visible notices outside the page and hides notices from inactive tabs", async () => {
  const renderPage = (hidden: boolean) => (
    <main className="release-workspace">
      <section aria-label="İşlem alanı" hidden={hidden}>
        <FeedbackNotice>İşlem bilgisi</FeedbackNotice>
        <FeedbackNotice tone="error">İşlem hatası</FeedbackNotice>
      </section>
    </main>
  );
  const { rerender } = render(renderPage(false));
  const page = screen.getByRole("region", { name: "İşlem alanı" });
  const info = screen.getByRole("status");
  expect(page.contains(info)).toBe(false);
  expect(info.parentElement?.classList.contains("feedback-viewport")).toBe(true);
  expect(screen.getByRole("alert").parentElement).toBe(info.parentElement);

  rerender(renderPage(true));
  await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  expect(screen.queryByRole("alert")).toBeNull();
});

function TestHeader({ children, scope = "archive" }: { children: ReactNode; scope?: string }) {
  return <main className="release-workspace desktop-shell">
    <section className="workspace">
      <header className="topbar"><h1>Sayfa</h1><FeedbackArea scope={scope} /></header>
      <div className="page-content">{children}</div>
    </section>
  </main>;
}

it("uses a single header slot, prioritizes errors and exposes other notices with a counter", async () => {
  const apply = vi.fn();
  render(<TestHeader>
    <FeedbackNotice tone="success" as="div"><button onClick={apply}>Sonucu uygula</button></FeedbackNotice>
    <FeedbackNotice tone="error" dismissLabel="Hatayı kapat">İşlem hatası</FeedbackNotice>
    <FeedbackNotice tone="progress">Arşiv taranıyor…</FeedbackNotice>
  </TestHeader>);
  const error = await screen.findByRole("alert");
  expect(error.closest(".topbar .feedback-viewport")).toBeTruthy();
  const expand = await screen.findByRole("button", { name: "Diğer bildirimleri göster (2)" });
  expect(screen.queryByRole("button", { name: "Sonucu uygula" })).toBeNull();
  fireEvent.click(expand);
  fireEvent.click(await screen.findByRole("button", { name: "Sonucu uygula" }));
  expect(apply).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole("button", { name: "Diğer bildirimleri daralt" }));
  fireEvent.click(screen.getByRole("button", { name: "Hatayı kapat" }));
  expect(await screen.findByRole("button", { name: "Sonucu uygula" })).toBeTruthy();
});

it("removes inactive page and tab messages without losing the active page's notices", async () => {
  const page = (active: boolean) => <TestHeader scope={active ? "archive" : "studio"}>
    <section hidden={!active}><FeedbackNotice tone="error">Arşiv hatası</FeedbackNotice></section>
    <section hidden={active}><FeedbackNotice tone="success">Altyazı kaydedildi.</FeedbackNotice></section>
  </TestHeader>;
  const { rerender } = render(page(true));
  expect(await screen.findByRole("alert")).toBeTruthy();
  rerender(page(false));
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  expect((await screen.findByRole("status")).closest(".topbar")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Diğer bildirimleri/ })).toBeNull();
});

it("keeps modal notices inside the dialog rather than in the background page header", async () => {
  render(<TestHeader><div role="dialog" aria-label="Güncelleme kontrolü">
    <FeedbackNotice tone="progress">Güncelleme denetleniyor…</FeedbackNotice>
  </div></TestHeader>);
  const notice = await screen.findByRole("status");
  expect(screen.getByRole("dialog").contains(notice)).toBe(true);
  expect(document.querySelector(".topbar .feedback-viewport")?.childElementCount).toBe(0);
});
