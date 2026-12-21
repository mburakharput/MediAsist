import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { invoke } from "@tauri-apps/api/core";
import appInfoFixture from "../contracts/v1/app_info.fixture.json";
import App from "./App";
import VirtualizedSubtitleTable from "./VirtualizedSubtitleTable";
import { smartSubtitleLines, suggestedDurations, syncWithPoints } from "./SubtitleStudioTools";
import { DEFAULT_AUDIT_THRESHOLDS, runUnifiedSubtitleAudit } from "./subtitleAudit";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn().mockResolvedValue(() => undefined) }));

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.clearAllMocks();
});

it("virtualizes 10,000 subtitle rows and supports keyboard navigation, inline edit, and Ctrl+Z/Y", async () => {
  vi.stubEnv("MODE", "production");
  const cues10k = Array.from({ length: 10_000 }, (_, i) => ({
    start: i * 2000 + 200,
    end: i * 2000 + 1800,
    text: `{\\an8}<i>Satır ${i + 1}</i> <font color="#ffff00">Örnek</font>`,
  }));
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") {
      return {
        selectionId: 11,
        document: {
          relative: "Buyuk.10k.srt",
          format: "SRT",
          encoding: "UTF-8",
          sha256: "hash-10k",
          cues: cues10k,
          issues: {},
        },
      };
    }
    throw new Error(String(command));
  });

  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  const viewport = await screen.findByTestId("virtual-subtitle-viewport");

  // Only virtualized window rows are mounted in DOM (< 35 rows out of 10,000)
  const mountedRows = viewport.querySelectorAll("tbody tr.subtitle-row");
  expect(mountedRows.length).toBeGreaterThan(5);
  expect(mountedRows.length).toBeLessThan(35);

  // Rich standalone preview strips {\an8} and formats <i> & <font color>
  const preview = screen.getByTestId("subtitle-live-preview");
  expect(preview.getAttribute("data-align")).toBe("8");
  expect(preview.textContent).toContain("Satır 1 Örnek");

  // Keyboard navigation: PageDown (+10), End (9999), Home (0), ArrowDown (1)
  fireEvent.keyDown(viewport, { key: "PageDown" });
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır 11");
  fireEvent.keyDown(viewport, { key: "End" });
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır 10000");
  fireEvent.keyDown(viewport, { key: "Home" });
  fireEvent.keyDown(viewport, { key: "ArrowDown" });
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır 2");

  // Press Enter to inline-edit row 2, commit with Enter, then Ctrl+Z and Ctrl+Y
  fireEvent.keyDown(viewport, { key: "Enter" });
  const input = await screen.findByLabelText("Satır 2 metni");
  fireEvent.change(input, { target: { value: "Düzenlenmiş Satır 2" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(await screen.findByText("Satır 2 güncellendi.")).toBeTruthy();
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Düzenlenmiş Satır 2");

  const studioSection = screen.getByLabelText("Altyazı düzenleme");
  fireEvent.keyDown(studioSection, { key: "z", ctrlKey: true });
  expect(await screen.findByText("Son düzenleme geri alındı.")).toBeTruthy();
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır 2 Örnek");

  fireEvent.keyDown(studioSection, { key: "y", ctrlKey: true });
  expect(await screen.findByText("Düzenleme yeniden uygulandı.")).toBeTruthy();
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Düzenlenmiş Satır 2");
});

it("manages session-only translation keys, Turkish dictionary proposals, pairing, auto-sync, and guarded in-place save", async () => {
  vi.stubEnv("MODE", "production");
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);

  const initialCues = [{ start: 1000, end: 3000, text: "pekala hala buradayız." }];
  let sessionState = { active: false, provider: null as "gemini" | "microsoft_translator" | null, hasRegion: false };

  vi.mocked(invoke).mockImplementation(async (command, args) => {
    switch (command) {
      case "get_app_info":
        return appInfoFixture;
      case "open_selected_subtitle":
        return {
          selectionId: 3,
          document: {
            relative: "Dizi.S01E01.tr.srt",
            format: "SRT",
            encoding: "UTF-8",
            sha256: "sha-initial",
            cues: initialCues,
            issues: {},
          },
        };
      case "select_studio_preview_video":
        return {
          url: "http://mediapreview.localhost/v1",
          fileName: "Dizi.S01E01.mkv",
          durationMs: 60000,
          transcoded: true,
        };
      case "inspect_native_turkish_subtitle":
        return {
          rulesetId: "native-tdk-v1",
          proposals: [
            {
              index: 0,
              cue: 0,
              category: "Otomatik şapkalı harf düzeltmesi",
              phrase: "pekala",
              choices: ["Pekâlâ"],
              start: 0,
              end: 6,
              decision: "Otomatik",
              replacement: "Pekâlâ",
              note: "TDK",
            },
          ],
          reviewFindings: [],
        };
      case "apply_native_turkish_proposals":
        return [{ start: 1000, end: 3000, text: "Pekâlâ hala buradayız." }];
      case "get_translation_session_status":
        return sessionState;
      case "set_translation_session_key": {
        const p = (args as { provider: "gemini" | "microsoft_translator" }).provider;
        sessionState = { active: true, provider: p, hasRegion: false };
        return sessionState;
      }
      case "clear_translation_session_key":
        sessionState = { active: false, provider: null, hasRegion: false };
        return sessionState;
      case "translate_subtitle_cues_session":
        return [{ start: 1000, end: 3000, text: "Pekâlâ hâlâ buradayız." }];
      case "add_subtitle_pairing_sources":
        return undefined;
      case "preview_selected_subtitle_pairing":
        return {
          folder: "Sezon1",
          videos: ["Dizi.S01E01.mkv"],
          rows: [
            {
              sourceName: "S01E01.tr.srt",
              videoName: "Dizi.S01E01.mkv",
              targetName: "Dizi.S01E01.tr.srt",
              state: "Bölüm eşleşti",
              blocked: false,
            },
          ],
          readyMoves: 1,
        };
      case "apply_selected_subtitle_pairing":
        return { moved: 1, journalsLeft: 0, extractsLeft: 0 };
      case "analyze_batch_auto_sync":
        return {
          folder: "Sezon1",
          readyCount: 1,
          items: [
            {
              subtitleName: "Dizi.S01E01.tr.srt",
              videoName: "Dizi.S01E01.mkv",
              state: "Kayda uygun",
              offsetMs: -1200,
              scale: 1,
              detail: "Kayma: -1200 ms",
              stagedName: "Dizi.S01E01.tr.MediAsist.oneri.srt",
            },
          ],
        };
      case "publish_batch_auto_sync":
        return ["Dizi.S01E01.tr.MediAsist.senkron.v1.srt"];
      case "save_selected_subtitle_in_place":
        return { fileName: "Dizi.S01E01.tr.srt", sha256: "sha-updated" };
      default:
        throw new Error(String(command));
    }
  });

  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));

  // Video preview + overlay
  fireEvent.click(await screen.findByRole("button", { name: "Önizleme videosu seç" }));
  expect(invoke).toHaveBeenCalledWith("select_studio_preview_video", { selectionId: 3 });
  expect(await screen.findByText("Önizleme videosu hazır: Dizi.S01E01.mkv")).toBeTruthy();

  // Unified audit (Turkish dictionary + quality) review & apply
  fireEvent.click(screen.getByRole("button", { name: "Denetim ve hatalar" }));
  const autoFilter = await screen.findByRole("tab", { name: /Otomatik Düzeltme/ });
  fireEvent.click(autoFilter);
  expect(autoFilter.getAttribute("aria-selected")).toBe("true");
  const previewButton = screen.getByRole("button", { name: "Toplu Düzeltme Önizlemesi" });
  fireEvent.click(previewButton);
  expect(await screen.findByRole("dialog", { name: "Toplu Düzeltme Önizlemesi" })).toBeTruthy();
  expect(screen.getByRole("columnheader", { name: "Özgün" })).toBeTruthy();
  expect(screen.getByRole("columnheader", { name: "Düzeltilmiş" })).toBeTruthy();
  const suggestions = screen.getByRole("dialog").querySelectorAll<HTMLInputElement>(".audit-batch-suggestion input");
  expect(suggestions.length).toBeGreaterThan(0);
  suggestions.forEach((suggestion) => fireEvent.click(suggestion));
  expect((screen.getByRole("button", { name: "Tek Tek İncele" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Vazgeç" }));
  expect(screen.queryByText(/düzeltme uygulandı/)).toBeNull();
  fireEvent.click(previewButton);
  fireEvent.click(screen.getByRole("button", { name: "Tek Tek İncele" }));
  expect(screen.getByRole("columnheader", { name: "Bu öneriden sonra" })).toBeTruthy();
  expect(screen.queryByText(/düzeltme uygulandı/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Atla" }));
  fireEvent.click(screen.getByRole("button", { name: "Geri" }));
  expect(screen.getByText(/Önceki karar: Atlandı/)).toBeTruthy();
  for (let step = 0; step < suggestions.length; step += 1) {
    fireEvent.click(screen.getByRole("button", { name: "Onayla" }));
  }
  fireEvent.click(screen.getByRole("button", { name: "Geri" }));
  expect(screen.getByText(/Önceki karar: Onaylandı/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Onayla" }));
  expect(screen.queryByText(/düzeltme uygulandı/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Onaylananları Uygula" }));
  expect(await screen.findByText(/düzeltme uygulandı/)).toBeTruthy();

  // Session-only translation modal (separate drafts per provider)
  fireEvent.click(screen.getByRole("button", { name: /Çeviri/ }));
  const keyInput = await screen.findByLabelText("API Anahtarı");
  fireEvent.change(keyInput, { target: { value: "gemini-session-key-12345" } });
  fireEvent.click(screen.getByLabelText("Microsoft Translator"));
  expect((screen.getByLabelText("API Anahtarı") as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getByLabelText("Gemini"));
  expect((screen.getByLabelText("API Anahtarı") as HTMLInputElement).value).toBe("gemini-session-key-12345");
  fireEvent.click(screen.getByRole("button", { name: "Oturumda tut" }));
  fireEvent.click(await screen.findByRole("button", { name: "Seçili satırı çevir" }));
  expect(await screen.findByText("1. satır oturum çeviri sağlayıcısıyla çevrildi.")).toBeTruthy();

  // Pairing preview & apply
  fireEvent.click(screen.getByRole("button", { name: "Eşleştirme" }));
  const dropHint = /Bölüm numarasına göre eşleştirmek için/;
  expect(screen.getByText(dropHint)).toBeTruthy();
  const addPairing = screen.getByRole("button", { name: "Kaynak ekle" });
  expect(addPairing.closest(".studio-header-actions")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Altyazı dosyası seç" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Dosya / arşiv seç" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Klasör seç" })).toBeNull();
  const directionGroup = screen.getByRole("group", { name: "Eşleştirme yönü" });
  expect(directionGroup.classList.contains("studio-choice-tabs")).toBe(true);
  expect(directionGroup.classList.contains("workspace-header-tabs")).toBe(false);
  expect(directionGroup.closest(".studio-header-tabs")?.closest(".studio-tab-row")).toBe(screen.getByRole("navigation", { name: "Altyazı çalışma alanı" }).closest(".studio-tab-row"));
  expect(screen.getByRole("button", { name: "Altyazı → Video adı" }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(addPairing);
  expect(invoke).toHaveBeenCalledWith("add_subtitle_pairing_sources", expect.anything());
  const applyPairing = await screen.findByRole("button", { name: "Eşleştirmeyi uygula (1)" });
  expect(screen.queryByText(dropHint)).toBeNull();
  fireEvent.click(applyPairing);
  expect(invoke).toHaveBeenCalledWith("apply_selected_subtitle_pairing", expect.anything());
  expect(await screen.findByText("Eşleştirme tamamlandı. 1 dosyaya değişiklik uygulandı.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Listeyi temizle" }));
  expect(await screen.findByText(dropHint)).toBeTruthy();
  // Cancellation does not reopen another picker or change the plan.
  vi.mocked(invoke).mockRejectedValueOnce({ message: "Seçim iptal edildi." });
  const previewsBeforeCancel = vi.mocked(invoke).mock.calls.filter(([command]) => command === "preview_selected_subtitle_pairing").length;
  fireEvent.click(addPairing);
  await waitFor(() => expect((addPairing as HTMLButtonElement).disabled).toBe(false));
  expect(vi.mocked(invoke).mock.calls.filter(([command]) => command === "preview_selected_subtitle_pairing")).toHaveLength(previewsBeforeCancel);
  expect(screen.getByText(dropHint)).toBeTruthy();
  expect(screen.queryByText(/Hata: Seçim iptal edildi/)).toBeNull();
  // Both a file selection and a folder selection return through the same native command.
  fireEvent.click(addPairing);
  await screen.findByRole("button", { name: "Eşleştirmeyi uygula (1)" });
  expect(invoke).toHaveBeenCalledWith("preview_selected_subtitle_pairing", expect.objectContaining({ pickNewFolder: false }));
  await waitFor(() => expect((addPairing as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Video → Altyazı adı" }));
  expect(screen.getByRole("button", { name: "Video → Altyazı adı" }).getAttribute("aria-pressed")).toBe("true");
  expect(invoke).toHaveBeenCalledWith("preview_selected_subtitle_pairing", expect.objectContaining({ renameVideo: true }));

  // Batch auto-sync & publish
  await waitFor(() => expect((screen.getByRole("button", { name: "Senkron" }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Senkron" }));
  fireEvent.click(screen.getByRole("button", { name: "Toplu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Klasörde toplu otomatik senkron" }));
  fireEvent.click(await screen.findByRole("button", { name: "Seçili önerileri kaydet (1)" }));
  expect(await screen.findByText(/Dizi.S01E01.tr.MediAsist.senkron.v1.srt/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("publish_batch_auto_sync", { subtitleNames: ["Dizi.S01E01.tr.srt"] });

  // Guarded in-place SRT save requires explicit second confirmation
  fireEvent.click(screen.getByRole("button", { name: "Düzenleme" }));
  fireEvent.click(await screen.findByRole("button", { name: "Kaydet" }));
  fireEvent.click(await screen.findByRole("button", { name: "Onayla ve üzerine yaz" }));
  expect(await screen.findByText("Kaynak SRT yerinde güncellendi: Dizi.S01E01.tr.srt")).toBeTruthy();
  const saveArgs = () => vi.mocked(invoke).mock.calls.filter(([command]) => command === "save_selected_subtitle_in_place").slice(-1)[0]?.[1];
  expect(saveArgs()).not.toHaveProperty("encoding");
  const tools = screen.queryByRole("combobox", { name: "Altyazı araçları" });
  if (tools) fireEvent.change(tools, { target: { value: "kodlama" } });
  else fireEvent.click(screen.getByRole("button", { name: "Kodlama" }));
  const encoding = await screen.findByLabelText("Hedef kodlama") as HTMLSelectElement;
  expect(encoding.value).toBe("");
  fireEvent.change(encoding, { target: { value: "utf-8-sig" } });
  fireEvent.click(screen.getByRole("button", { name: "Kaydet" }));
  fireEvent.click(await screen.findByRole("button", { name: "Onayla ve üzerine yaz" }));
  await waitFor(() => expect(saveArgs()).toHaveProperty("encoding", "utf-8-sig"));
  await screen.findByText("Kaynak kodlama · utf-8-sig");
});

it("scrolls an offscreen playback selection into the virtual subtitle viewport", () => {
  const cues = Array.from({ length: 120 }, (_, index) => ({
    start: index * 1000, end: index * 1000 + 900, text: `Takip satırı ${index + 1}`,
  }));
  const props = { cues, followSelection: true, onSelectIndex: vi.fn() };
  const view = render(<VirtualizedSubtitleTable {...props} selectedIndex={0} />);
  const viewport = screen.getByTestId("virtual-subtitle-viewport");
  expect(screen.queryByText("Takip satırı 80")).toBeNull();
  view.rerender(<VirtualizedSubtitleTable {...props} selectedIndex={79} />);
  expect(viewport.scrollTop).toBeGreaterThan(0);
  expect(screen.getByText("Takip satırı 80").closest("tr")?.getAttribute("aria-selected")).toBe("true");
  expect(props.onSelectIndex).not.toHaveBeenCalled();
});

it("keeps the same live workspace in all tabs and scopes synchronization edits with undo", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [{ start: 1000, end: 2000, text: "Birinci replik" }, { start: 3000, end: 4000, text: "İkinci replik" }, { start: 5000, end: 6000, text: "Üçüncü replik" }];
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 17, document: { relative: "Bölüm.srt", format: "SRT", encoding: "UTF-8", sha256: "sync-workspace", cues, issues: {} } };
    if (command === "transform_development_cues") {
      const { cues: input, transform } = args as { cues: typeof cues; transform: { kind: string; offsetMs: number } };
      return input.map((cue) => ({ ...cue, start: cue.start + transform.offsetMs, end: cue.end + transform.offsetMs }));
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  const viewport = await screen.findByTestId("virtual-subtitle-viewport");
  const preview = screen.getByTestId("subtitle-live-preview");
  fireEvent.click(screen.getByRole("button", { name: "Eşleştirme" }));
  expect(screen.getByTestId("virtual-subtitle-viewport")).toBe(viewport);
  expect(screen.getByTestId("subtitle-live-preview")).toBe(preview);
  fireEvent.click(screen.getByRole("button", { name: "Senkron" }));
  expect(screen.getByTestId("virtual-subtitle-viewport")).toBe(viewport);
  expect(screen.getByTestId("subtitle-live-preview")).toBe(preview);
  fireEvent.click(screen.getByRole("button", { name: "Sonraki →" }));
  expect(preview.textContent).toContain("İkinci replik");
  expect((screen.getByLabelText("Kaydırma kapsamı") as HTMLSelectElement).value).toBe("all");
  fireEvent.change(screen.getByLabelText("Kaydırma kapsamı"), { target: { value: "following" } });
  fireEvent.click(screen.getByRole("button", { name: "Kaydırma değerini 500 ms artır" }));
  fireEvent.click(screen.getByRole("button", { name: "2 satırı +500 ms kaydır" }));
  expect((await screen.findByText(/Zamanlama güncellendi: 2 satır/)).closest(".topbar .feedback-viewport")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("transform_development_cues", { cues: cues.slice(1), transform: { kind: "shift", offsetMs: 500 } });
  await waitFor(() => expect((screen.getByLabelText("Senkron başlangıç zamanı") as HTMLInputElement).value).toBe("00:00:03,500"));
  fireEvent.click(screen.getByRole("button", { name: "Geri al (1)" }));
  await waitFor(() => expect((screen.getByLabelText("Senkron başlangıç zamanı") as HTMLInputElement).value).toBe("00:00:03,000"));
  fireEvent.change(screen.getByLabelText("Kaydırma adımı"), { target: { value: "5000" } });
  fireEvent.change(screen.getByLabelText("Kaydırma (ms)"), { target: { value: "0" } });
  fireEvent.click(screen.getByRole("button", { name: "Kaydırma değerini 5000 ms azalt" }));
  fireEvent.click(screen.getByRole("button", { name: "2 satırı -5000 ms kaydır" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Kaydırma uygulanmadı/);
  fireEvent.change(screen.getByLabelText("Senkron başlangıç zamanı"), { target: { value: "00:00:04,500" } });
  fireEvent.click(screen.getByRole("button", { name: "Bu satırı güncelle" }));
  expect(await screen.findByText(/Geçersiz zamanlama/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Senkron başlangıç zamanı"), { target: { value: "00:00:03,100" } });
  fireEvent.click(screen.getByRole("button", { name: "Bu satırı güncelle" }));
  expect(await screen.findByText("2. satırın zamanlaması güncellendi.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Düzenleme" }));
  expect(screen.getByTestId("virtual-subtitle-viewport")).toBe(viewport);
  expect(viewport.textContent).toContain("00:00:03,100");
});

it("retains the loaded video element and current time while switching between studio tabs", async () => {
  vi.stubEnv("MODE", "production");
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
  const cue = { start: 1000, end: 4000, text: "Canlı replik" };
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 18, document: { relative: "Bölüm.srt", format: "SRT", encoding: "UTF-8", sha256: "video-workspace", cues: [cue], issues: {} }, previewVideo: { url: "http://mediapreview.localhost/v2", fileName: "Bölüm.mp4", durationMs: 20000, transcoded: false, token: "test-lease" } };
    if (command === "analyze_selected_auto_sync") return { videoName: "Bölüm.mp4", state: "Kayda uygun", offsetMs: 500, scale: 1, reasons: [], proposedCues: [{ ...cue, start: 1500, end: 4500 }] };
    throw new Error(String(command));
  });
  const { container } = render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  await screen.findByText(/Video yüklendi: Bölüm.mp4/);
  const video = container.querySelector("video")!;
  expect(video).toBeTruthy();
  const volumeControl = screen.getByRole("slider", { name: "Video ses seviyesi" });
  expect(volumeControl.style.getPropertyValue("--studio-volume-position")).toBe("100%");
  fireEvent.change(volumeControl, { target: { value: "0" } });
  expect(video.volume).toBe(0);
  expect(volumeControl.style.getPropertyValue("--studio-volume-position")).toBe("0%");
  fireEvent.change(volumeControl, { target: { value: "35" } });
  expect(video.volume).toBe(.35);
  fireEvent.click(screen.getByRole("button", { name: "Sesi kapat" }));
  expect(video.volume).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Sesi aç" }));
  expect(video.volume).toBe(.35);
  expect(screen.queryByLabelText("Tabloyu videoyla izle")).toBeNull();
  const seekForward = screen.getByRole("button", { name: "3 saniye ileri sar" });
  fireEvent.mouseOver(seekForward);
  expect(screen.getByRole("tooltip").textContent).toContain("3 saniye ileri sar");
  fireEvent.mouseOut(seekForward);
  expect(screen.queryByRole("tooltip")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "3 saniye ileri sar" }));
  expect(video.currentTime).toBe(3);
  fireEvent.click(screen.getByRole("button", { name: "3 saniye geri sar" }));
  expect(video.currentTime).toBe(0);
  fireEvent.click(video);
  expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();
  Object.defineProperty(video, "paused", { configurable: true, value: false });
  fireEvent.click(video);
  expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();
  Reflect.deleteProperty(video, "paused");
  const cueRow = container.querySelector("tr.subtitle-row")!;
  const play = vi.mocked(HTMLMediaElement.prototype.play);
  const pause = vi.mocked(HTMLMediaElement.prototype.pause);
  play.mockClear();
  pause.mockClear();
  fireEvent.click(cueRow, { detail: 1 });
  expect(play).toHaveBeenCalledTimes(1);
  fireEvent.click(cueRow, { detail: 2 });
  fireEvent.doubleClick(cueRow);
  const editor = screen.getByRole("textbox", { name: "Satır 1 metni" });
  expect(pause).toHaveBeenCalledTimes(1);
  fireEvent.click(editor);
  expect(play).toHaveBeenCalledTimes(1);
  fireEvent.keyDown(editor, { key: "Escape" });
  video.currentTime = 2;
  fireEvent.timeUpdate(video);
  const resizeLabel = "Video önizleme yüksekliğini ayarla";
  const splitter = screen.getByRole("separator", { name: resizeLabel });
  const stage = video.closest<HTMLElement>(".studio-video-stage")!;
  vi.spyOn(stage, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 500, 300));
  Object.assign(splitter, {
    setPointerCapture: vi.fn(),
    hasPointerCapture: () => true,
  });
  fireEvent(splitter, Object.assign(new MouseEvent("pointerdown", { bubbles: true, clientY: 400 }), { pointerId: 1, isPrimary: true }));
  fireEvent(splitter, Object.assign(new MouseEvent("pointermove", { bubbles: true, clientY: 440 }), { pointerId: 1 }));
  expect(splitter.parentElement?.style.getPropertyValue("--studio-resized-preview-height")).toBe("340px");
  fireEvent.click(screen.getByRole("button", { name: "Senkron" }));
  const syncSplitter = screen.getByRole("separator", { name: resizeLabel });
  expect(syncSplitter.parentElement?.style.getPropertyValue("--studio-resized-preview-height")).toBe("340px");
  fireEvent.doubleClick(syncSplitter);
  expect(syncSplitter.parentElement?.style.getPropertyValue("--studio-resized-preview-height")).toBe("");
  expect(container.querySelector("video")).toBe(video);
  expect((await screen.findByTestId("video-subtitle-overlay")).textContent).toContain("Canlı replik");
  fireEvent.click(screen.getByRole("button", { name: "Videodan başlangıç al" }));
  expect((screen.getByLabelText("Senkron başlangıç zamanı") as HTMLInputElement).value).toBe("00:00:02,000");
  vi.mocked(HTMLMediaElement.prototype.play).mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Seçili satıra git" }));
  expect(video.currentTime).toBe(1);
  expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();
  video.currentTime = 2;
  fireEvent.timeUpdate(video);
  fireEvent.click(screen.getByRole("button", { name: "Otomatik" }));
  fireEvent.click(screen.getByRole("button", { name: "Videoyla otomatik senkron analiz et" }));
  await screen.findByRole("button", { name: "Öneriyi tabloya uygula" });
  expect(invoke).toHaveBeenCalledWith("analyze_selected_auto_sync", { cues: [cue], previewToken: "test-lease" });
  fireEvent.click(screen.getByRole("button", { name: "Elle" }));
  fireEvent.change(screen.getByLabelText("Senkron başlangıç zamanı"), { target: { value: "00:00:02,100" } });
  fireEvent.click(screen.getByRole("button", { name: "Bu satırı güncelle" }));
  fireEvent.click(screen.getByRole("button", { name: "Otomatik" }));
  expect(screen.queryByRole("button", { name: "Öneriyi tabloya uygula" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Eşleştirme" }));
  expect(container.querySelector("video")).toBe(video);
  expect(video.currentTime).toBe(2);
});

it("marks individual and dragged subtitle rows and shifts only the marked indices", async () => {
  vi.stubEnv("MODE", "production");
  const cues = Array.from({ length: 5 }, (_, index) => ({
    start: (index + 1) * 1000, end: (index + 1) * 1000 + 500, text: `Seçim satırı ${index + 1}`,
  }));
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return {
      selectionId: 20, document: { relative: "Seçim.srt", format: "SRT", encoding: "UTF-8", sha256: "selection", cues, issues: {} },
    };
    if (command === "transform_development_cues") {
      const { cues: selected } = args as { cues: typeof cues };
      return selected.map((cue) => ({ ...cue, start: cue.start + 100, end: cue.end + 100 }));
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  await screen.findByTestId("subtitle-doc-summary");
  fireEvent.click(screen.getByRole("button", { name: "Senkron" }));
  const row = (index: number) => screen.getByText(`Seçim satırı ${index}`, { selector: "td span" }).closest("tr")!;
  fireEvent.click(row(1));
  fireEvent.click(row(3), { ctrlKey: true });
  expect(row(2).getAttribute("aria-selected")).toBe("false");
  expect(screen.getByRole("button", { name: "Seçimi temizle (2)" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Kaydırma kapsamı"), { target: { value: "marked" } });
  fireEvent.change(screen.getByLabelText("Kaydırma adımı"), { target: { value: "100" } });
  fireEvent.click(screen.getByRole("button", { name: "Kaydırma değerini 100 ms artır" }));
  fireEvent.click(screen.getByRole("button", { name: "2 satırı +100 ms kaydır" }));
  await screen.findByText(/2 satır \+100 ms/);
  expect(invoke).toHaveBeenCalledWith("transform_development_cues", {
    cues: [cues[0], cues[2]], transform: { kind: "shift", offsetMs: 100 },
  });
  expect(row(1).textContent).toContain("00:00:01,100");
  expect(row(2).textContent).toContain("00:00:02,000");
  expect(row(3).textContent).toContain("00:00:03,100");
  await waitFor(() => expect(screen.getByTestId("virtual-subtitle-viewport").getAttribute("data-multi-select")).toBe("true"));
  fireEvent.mouseDown(row(5), { button: 0 });
  fireEvent.mouseOut(row(5), { relatedTarget: row(2) });
  fireEvent.mouseOver(row(2), { relatedTarget: row(5) });
  fireEvent.mouseUp(window);
  expect(row(1).getAttribute("aria-selected")).toBe("false");
  expect(row(2).getAttribute("aria-selected")).toBe("true");
  expect(row(5).getAttribute("aria-selected")).toBe("true");
  expect(row(5).classList.contains("subtitle-row-selected")).toBe(true);
  expect(screen.getByRole("button", { name: "Seçimi temizle (4)" })).toBeTruthy();
});

it("preselects fixable overlaps, leaves short gaps optional, and recognizes standalone release credits", () => {
  const cues = [
    { start: 100, end: 1000, text: "İlk satır." },
    { start: 1042, end: 2100, text: "İkinci satır." },
    { start: 2000, end: 3200, text: '<font color="red  blue">Bekle...</font>' },
    { start: 3500, end: 5500, text: "-5 derece." },
    { start: 5800, end: 7800, text: "TV-Rip ve Düzen: guilty57" },
    { start: 8100, end: 10100, text: "<i>Rip & Sync by Team.Sub</i>" },
    { start: 10400, end: 12400, text: "Çeviri / Senkron — Mavi Balina" },
    { start: 12700, end: 14700, text: "Bu düzen: kurallara uygun." },
  ];
  const items = runUnifiedSubtitleAudit(cues, DEFAULT_AUDIT_THRESHOLDS, [
    { tur: "Yetersiz boşluk", baslangicMs: 1042, bitisMs: 2100, aciklama: "", hedefSatirlari: [1], onem: "Düşük" },
    { tur: "Zaman çakışması", baslangicMs: 2000, bitisMs: 3200, aciklama: "", hedefSatirlari: [2], onem: "Yüksek" },
  ], []);
  expect(items.filter((item) => item.cat === "timing")).toMatchObject([
    { cueIndex: 0, auto: false, fix: { newEnd: 962 } },
    { cueIndex: 1, auto: true, fix: { newEnd: 1990 } },
  ]);
  expect(items.filter((item) => item.cat === "format")).toEqual([]);
  expect(items.filter((item) => item.cat === "hi" && item.fix?.kind === "deleteCue").map((item) => item.cueIndex)).toEqual([4, 5, 6]);
});

it("describes the actual spacing changes and keeps spacing-only findings out of HI", () => {
  const items = runUnifiedSubtitleAudit([
    { start: 0, end: 1800, text: "-Selam." },
    { start: 2000, end: 3800, text: "Dur  lütfen !" },
  ], DEFAULT_AUDIT_THRESHOLDS, [], []);
  expect(items.filter((item) => item.cat === "format")).toMatchObject([
    { desc: "Diyalog tiresinden sonra boşluk ekle", nextPreview: "- Selam." },
    { desc: "Noktalama işaretinden önceki boşluğu kaldır · Fazla boşluğu teke indir", nextPreview: "Dur lütfen!" },
  ]);
  expect(items.some((item) => item.cat === "hi")).toBe(false);
});

it("fixes visible spacing around subtitle codes without modifying the codes", () => {
  const items = runUnifiedSubtitleAudit([
    { start: 0, end: 1800, text: "-Beni duyabiliyor musun?\n<i>-Merhaba?</i>" },
    { start: 2000, end: 3800, text: '{\\an8}<font color="red  blue"><i> -<b>Selam</b></i> !</font>' },
    { start: 4000, end: 5800, text: "<i>Dur </i> <b>lütfen</b> !" },
    { start: 6000, end: 7800, text: "<i>-5 derece.</i> https://site.test/a--b" },
  ], DEFAULT_AUDIT_THRESHOLDS, [], []);
  expect(items.filter((item) => item.cat === "format").map((item) => item.fix?.newText)).toEqual([
    "- Beni duyabiliyor musun?\n<i>- Merhaba?</i>",
    '{\\an8}<font color="red  blue"><i>- <b>Selam</b></i>!</font>',
    "<i>Dur </i><b>lütfen</b>!",
  ]);
  expect(items.some((item) => item.id.startsWith("r-brk-0-"))).toBe(false);
});

it("reviews line breaks and overlap fixes before applying just the approved changes", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [
    { start: 100, end: 2100, text: "Uzun bir altyazı satırı. Bu cümle ikinci satıra sığar." },
    { start: 2000, end: 4000, text: "İkinci satır." },
  ];
  const wrapped = [{ ...cues[0], text: "Uzun bir altyazı satırı.\nBu cümle ikinci satıra sığar." }, cues[1]];
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 33, document: {
      relative: "Bölüm.srt", format: "SRT", encoding: "UTF-8", sha256: "tool-review", cues, issues: {},
    } };
    if (command === "transform_development_cues") return wrapped;
    if (command === "suggest_development_overlaps") return {
      proposed: [{ ...wrapped[0], end: 1990 }, { ...wrapped[1], start: 2110 }],
      remaining: [],
    };
    throw new Error(String(command));
  });
  const { container } = render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  const row = () => container.querySelector("tr.subtitle-row")!;
  await waitFor(() => expect(row().textContent).toContain(cues[0].text));
  fireEvent.click(screen.getByLabelText("Düzelt"));
  fireEvent.click(screen.getByRole("button", { name: "Uzun satırları böl (42 karakter)" }));
  await screen.findByRole("dialog", { name: "Satır Bölme Önizlemesi" });
  expect(row().textContent).toContain(cues[0].text);
  fireEvent.click(screen.getByRole("button", { name: "Onayla" }));
  expect(row().textContent).toContain(cues[0].text);
  fireEvent.click(screen.getByRole("button", { name: "Onaylananları Uygula" }));
  expect(row().querySelector(".col-text")?.getAttribute("title")).toBe(wrapped[0].text);

  fireEvent.click(screen.getByLabelText("Düzelt"));
  fireEvent.click(screen.getByRole("button", { name: "Çakışma önerisi" }));
  await screen.findByRole("dialog", { name: "Çakışma Önerisi Önizlemesi" });
  expect(row().textContent).toContain("00:00:02,100");
  fireEvent.click(screen.getByRole("button", { name: "Onayla" }));
  fireEvent.click(screen.getByRole("button", { name: "Atla" }));
  fireEvent.click(screen.getByRole("button", { name: "Onaylananları Uygula" }));
  expect(row().textContent).toContain("00:00:01,990");
  expect(container.querySelectorAll("tr.subtitle-row")[1].textContent).toContain("00:00:02,000");
});

it("uses extra synchronization points, respects gaps when extending, and preserves formatting while wrapping", () => {
  const cue = { start: 1500, end: 1700, text: "İlk altyazı okunacak kadar uzun." };
  const points = [{ source: 1000, target: 1100 }, { source: 2000, target: 2300 }, { source: 3000, target: 3100 }];
  expect(syncWithPoints([cue, { ...cue, start: 2500, end: 2600 }], points).map(({ start, end }) => [start, end]))
    .toEqual([[1700, 1940], [2700, 2780]]);
  expect(() => syncWithPoints([cue], [points[0], { ...points[1], target: 300 }])).toThrow();
  expect(suggestedDurations([cue, { ...cue, start: 2000, end: 4000 }], DEFAULT_AUDIT_THRESHOLDS)[0].end).toBe(1920);
  const styled = '<font color="red  blue">İlk cümle burada biter. İkinci cümle burada başlar.</font>';
  expect(smartSubtitleLines(styled)).toContain('color="red  blue"');
  expect(smartSubtitleLines(styled)).toContain('biter.\nİkinci');
  const dialogue = "- Bunu ben söyledim.\n<i>- Ben de duydum.</i>";
  expect(smartSubtitleLines(dialogue, 10)).toBe(dialogue);
});
