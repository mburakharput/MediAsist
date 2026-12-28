import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import appInfoFixture from "../contracts/v1/app_info.fixture.json";
import taskProgressFixture from "../contracts/v1/task_progress_event.fixture.json";
import App from "./App";
import { parseAppEvent, parseAppInfo } from "./types/contracts";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn().mockResolvedValue(() => undefined) }));

afterEach(() => {
  cleanup();
  localStorage.removeItem("mediasist.archive.profile.v2");
  vi.unstubAllEnvs();
  vi.clearAllMocks();
});

it("uses native file selection and separate approval in the release workspace", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info": return appInfoFixture;
      case "prepare_selected_batch":
        return { schemaVersion: 1, id: "test-plan", moves: [{ source: "Eski.mkv", target: "Yeni.mkv" }] };
      case "apply_development_rename":
        return { schemaVersion: 1, id: "test-plan", target: "Yeni.mkv" };
      case "undo_development_rename": return "Eski.mkv";
      case "list_development_rename_history": return [];
      default: throw new Error(String(command));
    }
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  expect(await screen.findByRole("cell", { name: "Yeni.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_selected_batch", { profile: expect.objectContaining({ kind: "Dizi" }), automaticKind: true });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
  const draftApproval = screen.queryByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
  if (draftApproval) fireEvent.click(draftApproval);
  fireEvent.click(screen.getByRole("button", { name: "Onayla ve uygula" }));
  fireEvent.click(await screen.findByRole("button", { name: "Son taşımayı geri al" }));
  expect(invoke).toHaveBeenCalledWith("undo_development_rename", { id: "test-plan" });
  await screen.findByText("Dosya geri taşındı · Eski.mkv");
  fireEvent.click(screen.getByRole("button", { name: "Taşıma geçmişini göster" }));
  expect(await screen.findByText("Kayıtlı taşıma yok.")).toBeTruthy();
  expect(invoke).not.toHaveBeenCalledWith("list_development_transfer_history");
  expect(screen.getByRole("button", { name: "MKV Merkezi" })).toBeTruthy();
});

it("writes subtitle copies using the native selection rather than a frontend path", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [{ start: 1000, end: 2000, text: "Merhaba" }];
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") {
      return { selectionId: 7, document: { relative: "Bölüm.srt", format: "SRT",
        encoding: "UTF-8", sha256: "source-hash", cues, issues: {} } };
    }
    if (command === "write_selected_subtitle") {
      return args && "format" in args && args.format ? "Bölüm.vtt" : "Bölüm.MediAsist.v1.srt";
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "Farklı Kaydet" }));
  expect(await screen.findByText("Sürümlü SRT kaydedildi: Bölüm.MediAsist.v1.srt")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "WebVTT dışa aktar" }));
  expect(await screen.findByText("Dışa aktarıldı: Bölüm.vtt")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("write_selected_subtitle", {
    selectionId: 7, expectedSha256: "source-hash", cues, format: "vtt",
  });
});

it("chooses a reference subtitle and audits a season folder from the release studio", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [{ start: 1000, end: 2000, text: "Merhaba" }];
  const referenceCues = [{ ...cues[0], text: "Hello" }];
  const doc = { relative: "Bölüm.srt", format: "SRT",
    encoding: "UTF-8", sha256: "source-hash", cues, issues: {} };
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info": return appInfoFixture;
      case "open_selected_subtitle": return { selectionId: 7, document: doc };
      case "open_subtitle_reference": return { ...doc, relative: "Bölüm.en.srt", cues: referenceCues };
      case "compare_development_subtitles":
        return { matches: [], missingCandidates: [], mergedReview: [], timebaseWarnings: [] };
      case "audit_selected_subtitle_season":
        return { summary: { episodes: 2, trSubtitles: 1, qualityIssues: 3 } };
      default: throw new Error(String(command));
    }
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Eşleştirme" }));
  fireEvent.click(await screen.findByRole("button", { name: "Sezon altyazılarını denetle" }));
  expect(await screen.findByText("Sezon denetimi: 2 bölüm · 1 Türkçe · 3 kalite bulgusu")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Düzenleme" }));
  fireEvent.click(screen.getByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "Referans altyazıyla karşılaştır" }));
  expect(await screen.findByText(/Bölüm.en.srt ile karşılaştırma/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("compare_development_subtitles",
    expect.objectContaining({ sourceCues: referenceCues, targetCues: cues }));
});

it("uses distinct native selections and source hashes when saving two editor columns", async () => {
  vi.stubEnv("MODE", "production");
  const primary = [{ start: 1000, end: 2000, text: "Merhaba" }];
  const secondary = [{ start: 1000, end: 2000, text: "Hello" }];
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") {
      const second = args && "secondary" in args && args.secondary;
      return { selectionId: second ? 8 : 7, document: {
        relative: second ? "Bölüm.en.srt" : "Bölüm.tr.srt", format: "SRT", encoding: "UTF-8",
        sha256: second ? "second-hash" : "first-hash", cues: second ? secondary : primary, issues: {},
      } };
    }
    if (command === "save_selected_subtitle_pair") return ["new-first", "new-second"];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "İkinci altyazıyı düzenle" }));
  expect(await screen.findByRole("heading", { name: "Bölüm.en.srt" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "İki SRT dosyasını kaydet" }));
  expect(await screen.findByText("İki SRT dosyası kaydedildi.")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("save_selected_subtitle_pair", { columns: [
    { selectionId: 7, expectedSha256: "first-hash", cues: primary },
    { selectionId: 8, expectedSha256: "second-hash", cues: secondary },
  ] });
});

it("reveals a distant quality finding and discards the report after replacing text", async () => {
  vi.stubEnv("MODE", "production");
  const cues = Array.from({ length: 100 }, (_, index) => ({
    start: index * 1000, end: index * 1000 + 500, text: `Satır ${index + 1}`,
  }));
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info": return appInfoFixture;
      case "open_selected_subtitle": return { selectionId: 7, document: {
        relative: "Bölüm.srt", format: "SRT", encoding: "UTF-8",
        sha256: "source-hash", cues, issues: {},
      } };
      case "inspect_subtitle_quality": return [{
        tur: "Sıra dışı zaman", onem: "Orta", baslangicMs: 99000, bitisMs: 99500,
        aciklama: "Zaman sırasını kontrol edin.", hedefSatirlari: [99],
      }];
      case "transform_development_cues": return cues.map((cue) => ({ ...cue, text: cue.text.replace("Satır", "Replik") }));
      default: throw new Error(String(command));
    }
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "Denetim ve hatalar" }));
  fireEvent.click(await screen.findByRole("button", { name: "100. satıra git" }));
  expect(screen.getByTestId("virtual-subtitle-viewport").scrollTop).toBeGreaterThan(0);
  expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır 100");
  fireEvent.click(screen.getByRole("button", { name: "Bul ve değiştir" }));
  fireEvent.change(screen.getByLabelText("Aranan metin"), { target: { value: "Satır" } });
  fireEvent.change(screen.getByLabelText("Yeni metin"), { target: { value: "Replik" } });
  fireEvent.click(screen.getByRole("button", { name: "Tümünü değiştir" }));
  expect(await screen.findByText("100 satır değiştirildi.")).toBeTruthy();
  expect(screen.queryByText("1 kalite bulgusu")).toBeNull();
  expect(invoke).toHaveBeenCalledWith("transform_development_cues", {
    cues, transform: { kind: "replace", search: "Satır", replacement: "Replik", caseSensitive: false, wholeWord: false },
  });
});

it("shifts cue times and undoes the timing edit in the release studio", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [{ start: 1000, end: 2000, text: "Merhaba" }];
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 1, document: {
      relative: "Bölüm.srt", format: "SRT", encoding: "UTF-8",
      sha256: "source-hash", cues, issues: {},
    } };
    if (command === "transform_development_cues") return [{ ...cues[0], start: 1500, end: 2500 }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  await screen.findByTestId("subtitle-doc-summary");
  fireEvent.click(screen.getByRole("button", { name: "Senkron" }));
  fireEvent.change(screen.getByLabelText("Kaydırma (ms)"), { target: { value: "500" } });
  fireEvent.click(screen.getByRole("button", { name: "1 satırı +500 ms kaydır" }));
  await screen.findByText(/Zamanlama güncellendi/i);
  fireEvent.click(screen.getByRole("button", { name: "Düzenleme" }));
  expect((await screen.findAllByText("00:00:01,500"))[0]).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("transform_development_cues", {
    cues, transform: { kind: "shift", offsetMs: 500 },
  });
  fireEvent.click(screen.getByRole("button", { name: "Geri al (1)" }));
  expect((await screen.findAllByText("00:00:01,000"))[0]).toBeTruthy();
});

it("loads a native waveform and applies a selected time to a cue boundary", async () => {
  vi.stubEnv("MODE", "production");
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const cue = { start: 1000, end: 2000, text: "Merhaba" };
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info": return appInfoFixture;
      case "open_selected_subtitle": return { selectionId: 1, document: {
        relative: "Bölüm.srt", format: "SRT", encoding: "UTF-8",
        sha256: "source-hash", cues: [cue], issues: {},
      } };
      case "select_waveform_tools": return undefined;
      case "extract_selected_waveform": return { durationMs: 3000, peaks: [0.1, 0.3], rms: [0.05, 0.1] };
      case "place_waveform_boundary": return { ...cue, start: 1500 };
      default: throw new Error(String(command));
    }
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  await screen.findByTestId("subtitle-doc-summary");
  fireEvent.click(screen.getByRole("button", { name: "Senkron" }));
  fireEvent.click(screen.getByRole("button", { name: "Gelişmiş senkron" }));
  fireEvent.click(screen.getByText("Dalga formu", { selector: "summary" }));
  fireEvent.click(screen.getByText("Dalga formu ayarları", { selector: "summary" }));
  fireEvent.click(screen.getByRole("button", { name: "FFmpeg klasörünü seç" }));
  await screen.findByText("FFmpeg ve FFprobe doğrulandı.");
  fireEvent.click(screen.getByRole("button", { name: "Ses veya video seç" }));
  const position = await screen.findByRole("slider", { name: "Dalga formu konumu" });
  fireEvent.change(position, { target: { value: "1500" } });
  fireEvent.click(screen.getByRole("button", { name: "Satır başlangıcını işaretle" }));
  expect(await screen.findByText("1. satırın zamanlaması güncellendi.")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("place_waveform_boundary", {
    cue, boundary: "start", timeMs: 1500, durationMs: 3000,
  });
});

it("applies release settings and restores them on a fresh launch", async () => {
  vi.stubEnv("MODE", "production");
  let preferences = { theme: "Açık", fontSize: "Normal", startPage: "İsimlendirme" };
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "load_release_preferences") return preferences;
    if (command === "save_release_preferences") {
      preferences = (args as { preferences: typeof preferences }).preferences;
      return preferences;
    }
    throw new Error(String(command));
  });
  const first = render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Ayarlar" }));
  fireEvent.change(await screen.findByLabelText("Tema"), { target: { value: "Koyu" } });
  fireEvent.change(screen.getByLabelText("Yazı boyutu"), { target: { value: "Büyük" } });
  fireEvent.change(screen.getByLabelText("Açılış sayfası"), { target: { value: "MKV Merkezi" } });
  fireEvent.click(screen.getByRole("button", { name: "Ayarları kaydet" }));
  expect(await screen.findByText("Ayarlar kaydedildi.")).toBeTruthy();
  expect(first.container.querySelector("[data-theme]")?.getAttribute("data-theme")).toBe("Koyu");
  first.unmount();
  const reopened = render(<App />);
  expect(await screen.findByRole("heading", { name: "MKV Merkezi" })).toBeTruthy();
  expect(reopened.container.querySelector("[data-font-scale]")?.getAttribute("data-font-scale")).toBe("Büyük");
});

it("stores and removes service keys without rendering stored secret values", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info": return appInfoFixture;
      case "load_release_preferences": return { theme: "Açık", fontSize: "Normal", startPage: "İsimlendirme" };
      case "load_release_service_keys": return { tmdb: "stored", omdb: "missing" };
      case "save_release_service_key": return "stored";
      case "remove_release_service_key": return "missing";
      default: throw new Error(String(command));
    }
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Ayarlar" }));
  await screen.findByRole("button", { name: "TMDB anahtarını düzenle" });
  fireEvent.click(screen.getByRole("button", { name: "OMDb anahtarı ekle" }));
  const key = screen.getByLabelText("Yeni OMDb anahtarı") as HTMLInputElement;
  expect(key.type).toBe("password");
  fireEvent.change(key, { target: { value: "test-only-key" } });
  fireEvent.click(screen.getByRole("button", { name: "Anahtarı kaydet" }));
  await screen.findByText("OMDb anahtarı şifrelenerek kaydedildi.");
  expect(invoke).toHaveBeenCalledWith("save_release_service_key", { service: "omdb", token: "test-only-key" });
  fireEvent.click(screen.getByRole("button", { name: "OMDb anahtarını sil" }));
  expect(invoke).not.toHaveBeenCalledWith("remove_release_service_key", { service: "omdb" });
  fireEvent.click(screen.getByRole("button", { name: "Evet, sil" }));
  expect(await screen.findByText("OMDb anahtarı silindi.")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("remove_release_service_key", { service: "omdb" });
});

it("shows cached missing episodes in the release archive without sending filesystem paths", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "scan_release_archive") return {
      schemaVersion: 1, files: 1, bytes: "5", issues: 0,
      videoFiles: 1, mediaGroupCount: 1, sample: [],
      mediaGroups: [{ key: "Dizi|dizi|", title: "Dizi", year: "", series: true,
        files: 1, episodes: 1, cachedCoverage: { expected: 2, missingCount: 1, missing: ["S01E02"] } }],
    };
    if (command === "lookup_release_archive") return {
      tvmazeStatus: "Eşleşti", matchedTitle: "Dizi", imdbStatus: "", imdbRating: "",
      episodes: 2, candidates: [], missingCount: 1, missing: ["S01E02"],
      missingLinks: [{ code: "S01E02", title: "İkinci bölüm", url: "https://www.tvmaze.com/episodes/123/dizi-1x02" }],
    };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Arşiv Envanteri (ZIP / RAR / TVmaze)" }));
  fireEvent.click(await screen.findByRole("button", { name: "Arşivi tara" }));
  fireEvent.click(await screen.findByText("TVmaze önbelleği · 1 eksik bölüm"));
  expect(await screen.findByText("S01E02")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("scan_release_archive");
  fireEvent.click(screen.getByRole("button", { name: "TVmaze / IMDb sorgula" }));
  fireEvent.click(await screen.findByText("Eksik bölümlerin TVmaze bağlantıları"));
  expect((screen.getByLabelText("S01E02 · İkinci bölüm") as HTMLInputElement).value)
    .toBe("https://www.tvmaze.com/episodes/123/dizi-1x02");
});

it("creates a native archive manifest and shows changed files after comparison", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "create_archive_integrity") return { name: "kontrol.json", files: 4 };
    if (command === "compare_archive_integrity") return {
      counts: { "Değişmiş": 1 }, total: 1, issues: 0,
      rows: [{ path: "Bölüm.mkv", status: "Değişmiş", bytes: "5", sha256: "hash" }],
    };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Bütünlüğü & Kopyalar" }));
  fireEvent.click(await screen.findByRole("button", { name: "Bütünlük kaydı oluştur" }));
  expect(await screen.findByText("kontrol.json kaydedildi · 4 dosya")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Eski kayıtla karşılaştır" }));
  expect(await screen.findByText("Bölüm.mkv")).toBeTruthy();
  expect(screen.getByText("Değişmiş: 1")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("compare_archive_integrity");
});

it("shows duplicate groups and lets the user stop a scan", async () => {
  vi.stubEnv("MODE", "production");
  let rejectScan: ((cause: unknown) => void) | undefined;
  let attempts = 0;
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "find_archive_duplicates") {
      attempts += 1;
      if (attempts === 1) return {
        counts: { "Aynı içerik grubu": 1 }, total: 2, issues: 0,
        rows: ["a.mkv", "b.mkv"].map((path) => ({ path, status: "Aynı içerik", group: 1, bytes: "3", sha256: "hash" })),
      };
      return new Promise((_, reject) => { rejectScan = reject; });
    }
    if (command === "cancel_archive_integrity") {
      rejectScan?.({ code: "cancelled" });
      return true;
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Bütünlüğü & Kopyalar" }));
  const find = await screen.findByRole("button", { name: "Aynı içerikli kopyaları bul" });
  fireEvent.click(find);
  expect(await screen.findByText("Aynı içerik grubu: 1")).toBeTruthy();
  expect(screen.getAllByText("Aynı içerik · Grup 1")).toHaveLength(2);
  fireEvent.click(find);
  fireEvent.click(screen.getByRole("button", { name: "Taramayı durdur" }));
  expect(await screen.findByText("Tarama durduruldu.")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("cancel_archive_integrity");
});

it("previews selected files before applying the batch", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  let finishApply: ((value: unknown) => void) | undefined;
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "test-batch", moves: [
        { source: "a.mkv", target: "A/1.mkv" },
        { source: "b.mkv", target: "B/2.mkv" },
      ],
    };
    if (command === "apply_development_batch") return new Promise((resolve) => { finishApply = resolve; });
    if (command === "list_development_rename_history") return [];
    if (command === "open_naming_result_folder") return undefined;
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  expect(await screen.findByRole("cell", { name: "A/1.mkv" })).toBeTruthy();
  expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
  expect(screen.queryByRole("button", { name: "Klasörü aç" })).toBeNull();
  const draftApproval = screen.queryByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
  if (draftApproval) fireEvent.click(draftApproval);
  fireEvent.click(screen.getByRole("button", { name: "Onayla ve uygula" }));
  expect(invoke).toHaveBeenCalledWith("apply_development_batch", { id: "test-batch" });
  const progress = await screen.findByText("Dosyalar hedef klasörlere taşınıyor…");
  expect(progress.closest(".feedback-notice")?.getAttribute("data-feedback-tone")).toBe("progress");
  await act(async () => { finishApply?.(2); });
  const status = await screen.findByText("2 dosya işlendi.");
  const folder = screen.getByRole("button", { name: "Klasörü aç" });
  const notice = status.closest(".feedback-notice");
  expect(notice?.parentElement?.classList.contains("feedback-viewport")).toBe(true);
  expect(folder.closest(".archive-top-left")).toBeTruthy();
  expect(folder.closest(".feedback-notice")).toBeNull();
  expect(notice?.getAttribute("data-feedback-tone")).toBe("success");
  expect(folder.closest(".rename-plan")).toBeNull();
  expect(invoke).not.toHaveBeenCalledWith("open_naming_result_folder");
  fireEvent.click(folder);
  expect(invoke).toHaveBeenCalledWith("open_naming_result_folder");
});

it("uses the same archive toolbar alignment in all four tabs", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "suggest_last_poster_folder") return null;
    throw new Error(String(command));
  });
  render(<App />);
  await screen.findByRole("button", { name: "Dosya Seç" });
  const tabs = [
    ["Adlandırma & Klasörleme", "Dosya Seç"],
    ["Arşiv Envanteri (ZIP / RAR / TVmaze)", "Dosya seç"],
    ["Dosya Bütünlüğü & Kopyalar", "Bütünlük kaydı oluştur"],
    ["Poster / Klasör Simgesi", "Klasör seç"],
  ];
  for (const [tab, action] of tabs) {
    fireEvent.click(screen.getByRole("button", { name: tab }));
    const button = await screen.findByRole("button", { name: action });
    expect(button.closest(".archive-action-group")).toBeTruthy();
    expect(button.closest(".archive-action-bar")).toBeTruthy();
  }
});

it("lists the extracted ZIP contents in the release archive", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "import_release_media_archive") return {
      folder: "ZIP-1", files: 1, summary: {
        schemaVersion: 1, files: 1, bytes: "5", issues: 0,
        videoFiles: 1, mediaGroupCount: 0, mediaGroups: [],
        sample: [{ path: "Season/episode.mkv", bytes: "5" }],
      },
    };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Arşiv Envanteri (ZIP / RAR / TVmaze)" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya seç" }));
  expect(await screen.findByText("Season/episode.mkv")).toBeTruthy();
  expect(screen.getByText("1 dosya çıkarıldı. Çalışma klasörü: ZIP-1")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("import_release_media_archive");
});

it("opens a native drop only after confirmation and sends only the drop ID", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(listen).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_dropped_archive") return { kind: "folder", summary: {
      schemaVersion: 1, files: 1, bytes: "5", issues: 0, videoFiles: 1, mediaGroupCount: 0,
      mediaGroups: [], sample: [{ path: "episode.mkv", bytes: "5" }],
    } };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Arşiv Envanteri (ZIP / RAR / TVmaze)" }));
  await screen.findByRole("button", { name: "Arşivi tara" });
  const calls = vi.mocked(listen).mock.calls;
  const listener = calls[calls.length - 1][1];
  act(() => listener({ event: "mediasist-archive-drop", id: 1, payload: { id: 42, name: "Sezon", count: 1 } }));
  expect(await screen.findByText("episode.mkv")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("open_dropped_archive", { id: 42 });
});

it("routes Windows drops to naming or subtitle editing according to the active page", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(listen).mockClear();
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_dropped_rename" && args && "appendTo" in args) return { kind: "batch", plan: {
      schemaVersion: 1, id: "extended", moves: [
        { source: "a.mkv", target: "A/a.mkv" }, { source: "b.mkv", target: "B/b.mkv" },
        { source: "c.mkv", target: "C/c.mkv" },
      ],
    } };
    if (command === "prepare_dropped_rename") return { kind: "batch", plan: {
      schemaVersion: 1, id: "drop-batch", moves: [
        { source: "a.mkv", target: "A/a.mkv" }, { source: "b.mkv", target: "B/b.mkv" },
      ],
    } };
    if (command === "open_dropped_subtitle") return { selectionId: 9, document: {
      relative: "a.srt", format: "SRT", encoding: "UTF-8", sha256: "hash", cues: [
        { start: 100, end: 1400, text: "Örnek altyazı" },
      ], issues: {},
    } };
    throw new Error(String(command));
  });
  function drop(id: number, name: string, count: number) {
    const calls = vi.mocked(listen).mock.calls.filter(([event]) => event === "mediasist-archive-drop");
    const listener = calls[calls.length - 1][1];
    act(() => listener({ event: "mediasist-archive-drop", id, payload: { id, name, count } }));
  }
  render(<App />);
  await screen.findByRole("button", { name: "Dosya Seç" });
  drop(81, "a.mkv", 2);
  expect(await screen.findByRole("cell", { name: "A/a.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_dropped_rename", { id: 81, profile: expect.objectContaining({ kind: "Dizi" }), automaticKind: true });
  drop(83, "c.mkv", 1);
  expect(await screen.findByRole("cell", { name: "C/c.mkv" })).toBeTruthy();
  expect(screen.getByRole("cell", { name: "A/a.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_dropped_rename", expect.objectContaining({ id: 83, appendTo: "drop-batch" }));
  expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  await screen.findByRole("button", { name: "Altyazı dosyası seç" });
  drop(82, "a.srt", 1);
  expect(await screen.findByTestId("subtitle-doc-summary")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("open_dropped_subtitle", { id: 82, fps: undefined });
});

it("uses the same file picker for RAR and lists the extracted media", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "import_release_media_archive") return {
      folder: "RAR-1", files: 1, summary: {
        schemaVersion: 1, files: 1, bytes: "5", issues: 0,
        videoFiles: 1, mediaGroupCount: 0, mediaGroups: [],
        sample: [{ path: "episode.mkv", bytes: "5" }],
      },
    };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Arşiv Envanteri (ZIP / RAR / TVmaze)" }));
  expect(screen.queryByRole("button", { name: "7-Zip klasörü seç" })).toBeNull();
  expect(screen.queryByRole("button", { name: "ZIP içe aktar" })).toBeNull();
  expect(screen.queryByRole("button", { name: "RAR içe aktar" })).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: "Dosya seç" }));
  expect(await screen.findByText("episode.mkv")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("import_release_media_archive");
});

describe("native app-info contract", () => {
  it("renders metadata returned by the Rust command", async () => {
    vi.mocked(invoke).mockResolvedValue(appInfoFixture);

    render(<App />);

    expect(await screen.findByText("MediAsist 0.1.0 · shell")).toBeTruthy();
    expect(screen.getByText("BAĞLI")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("get_app_info");
  });

  it("accepts the shared AppInfo and task-event fixtures", () => {
    expect(parseAppInfo(appInfoFixture)).toEqual(appInfoFixture);
    expect(parseAppEvent(taskProgressFixture)).toEqual(taskProgressFixture);
  });

  it("rejects unsupported contract versions", () => {
    expect(() => parseAppInfo({ ...appInfoFixture, schemaVersion: 2 })).toThrow(
      "Unsupported app-info contract.",
    );
    expect(() => parseAppEvent({ ...taskProgressFixture, event: "unknown" })).toThrow(
      "Unsupported application event.",
    );
  });

  it("shows a truthful error state when native IPC rejects", async () => {
    vi.mocked(invoke).mockRejectedValue(new Error("IPC unavailable"));

    render(<App />);

    expect(await screen.findByText("Rust bağlantısı kurulamadı.")).toBeTruthy();
    expect(screen.getByText("HATA")).toBeTruthy();
  });

  it("submits only title text to the development command", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => {
      return command === "get_app_info" ? appInfoFixture : "Bir.Film.Adı";
    });

    render(<App />);
    fireEvent.change(await screen.findByLabelText("Başlık"), {
      target: { value: "Bir Film Adı" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Başlığı normalleştir" }));

    expect(await screen.findByText("Bir.Film.Adı")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("normalize_title", { title: "Bir Film Adı" });
  });

  it("shows a development archive summary without passing a path to Rust", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => command === "get_app_info"
      ? appInfoFixture
      : {
          schemaVersion: 1,
          files: 1,
          bytes: "5",
          issues: 0,
          sample: [{ path: "Sezon 1/Bölüm.mkv", bytes: "5" }],
          videoFiles: 1,
          mediaGroupCount: 1,
          mediaGroups: [{ key: "Film|bölüm|2024", title: "Bölüm", year: "2024", series: false, files: 1, episodes: 0 }],
        });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Arşivi tara" }));
    expect(await screen.findByText("1 dosya · 5 bayt")).toBeTruthy();
    expect(screen.getByText("Sezon 1/Bölüm.mkv")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("scan_development_archive");
    fireEvent.click(screen.getByRole("button", { name: "Bölüm · 2024" }));
    expect((screen.getByLabelText("Dizi veya film adı") as HTMLInputElement).value).toBe("Bölüm");
    expect((screen.getByLabelText("Yayın yılı (isteğe bağlı)") as HTMLInputElement).value).toBe("2024");
    expect((screen.getByLabelText("Yapım türü") as HTMLSelectElement).value).toBe("movie");
  });

  it("shows a naming preview for the selected profile", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => command === "get_app_info"
      ? appInfoFixture
      : { schemaVersion: 1, target: "Film.(2024).mkv" });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Dosya adı"), {
      target: { value: "Film.2024.mkv" },
    });
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "movie" } });
    fireEvent.click(screen.getByRole("button", { name: "Hedef adı göster" }));
    expect(await screen.findByText("Film.(2024).mkv")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("preview_development_name", {
      filename: "Film.2024.mkv", profile: "movie",
    });
  });

  it("looks up archive metadata and submits an explicit TVmaze choice", async () => {
    let selected = false;
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "select_development_show") {
        selected = true;
        return undefined;
      }
      return {
        schemaVersion: 1, tvmazeStatus: selected ? "Eşleşti" : "Eşleşme gerekli",
        matchedTitle: selected ? "Bir Dizi" : "", imdbStatus: "Hazır", imdbRating: "7.2",
        episodes: selected ? 12 : 0, warnings: 0,
        coverage: selected ? { expected: 12, missingCount: 1, missing: ["S01E02"] } : null,
        candidates: selected ? [] : [{ id: 9, name: "Bir Dizi", premiered: "2024-01-01" }],
      };
    });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Dizi veya film adı"), {
      target: { value: "Bir Dizi" },
    });
    fireEvent.change(screen.getByLabelText("Yayın yılı (isteğe bağlı)"), {
      target: { value: "2024" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Arşiv bilgilerini ara" }));
    const candidate = await screen.findByRole("button", { name: "Bir Dizi · 2024-01-01" });
    fireEvent.click(candidate);
    expect(await screen.findByText("Bir Dizi · 12 kayıtlı bölüm")).toBeTruthy();
    expect(screen.getByText("1 eksik bölüm · S01E02")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("lookup_development_archive", {
      title: "Bir Dizi", year: "2024", series: true,
    });
    expect(invoke).toHaveBeenCalledWith("select_development_show", {
      title: "Bir Dizi", year: "2024", showId: 9,
    });
  });

  it("applies a prepared move only after the user chooses to apply", async () => {
    vi.mocked(invoke).mockClear();
    let undoAttempts = 0;
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "prepare_development_rename") {
        return { schemaVersion: 1, id: "plan-1", source: "Film.2024.mkv", target: "Film.(2024).mkv" };
      }
      if (command === "apply_development_rename") {
        return { schemaVersion: 1, id: "plan-1", target: "Film.(2024).mkv" };
      }
      if (undoAttempts++ === 0) {
        throw { message: "Eski ad dolu veya taşınan dosya değişti.", retryable: true };
      }
      return "Film.2024.mkv";
    });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Dosya adı"), {
      target: { value: "Film.2024.mkv" },
    });
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "movie" } });
    fireEvent.click(screen.getByRole("button", { name: "Taşıma planını hazırla" }));
    const apply = await screen.findByRole("button", { name: "Taşımayı uygula" });
    expect(invoke).toHaveBeenCalledWith("prepare_development_rename", {
      filename: "Film.2024.mkv", profile: "movie",
    });
    expect(vi.mocked(invoke).mock.calls.some(([command]) => command === "apply_development_rename"))
      .toBe(false);
    fireEvent.click(apply);
    expect(await screen.findByText("Dosya taşındı · Film.(2024).mkv")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("apply_development_rename", { id: "plan-1" });
    fireEvent.click(screen.getByRole("button", { name: "Son taşımayı geri al" }));
    expect(await screen.findByText("Eski ad dolu veya taşınan dosya değişti.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Son taşımayı geri al" }));
    expect(await screen.findByText("Dosya geri taşındı · Film.2024.mkv")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("undo_development_rename", { id: "plan-1" });
    expect(screen.queryByRole("button", { name: "Son taşımayı geri al" })).toBeNull();
  });

  it("shows durable move history and refreshes it after undo", async () => {
    let undone = false;
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "list_development_transfer_history") return [];
      if (command === "undo_development_rename") {
        undone = true;
        return "Film.2024.mkv";
      }
      return [
        {
          id: "1-2-3", source: "Film.2024.mkv", target: "Film.(2024).mkv",
          status: undone ? "undone" : "committed", canUndo: !undone,
        },
        { id: "1-1-1", source: "", target: "", status: "review", canUndo: false },
      ];
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Taşıma geçmişini göster" }));
    const undo = await screen.findByRole("button", { name: "Bu taşımayı geri al" });
    expect(screen.getByText("İnceleme gerekli")).toBeTruthy();
    fireEvent.click(undo);
    expect(await screen.findByText("Geri alındı")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("undo_development_rename", { id: "1-2-3" });
    expect(screen.queryByRole("button", { name: "Bu taşımayı geri al" })).toBeNull();
  });

  it("undoes a two-root transfer directly from persistent history", async () => {
    let undone = false;
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "list_development_rename_history") return [];
      if (command === "undo_development_transfer") {
        undone = true;
        return "Film.2024.mkv";
      }
      return [{
        id: "1-2-3", source: "Film.2024.mkv", target: "Film.(2024).mkv",
        status: undone ? "undone" : "committed", canUndo: !undone,
      }];
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Taşıma geçmişini göster" }));
    const undo = await screen.findByRole("button", { name: "Bu taşımayı geri al" });
    expect(screen.getByText("İkinci klasöre taşıma")).toBeTruthy();
    fireEvent.click(undo);
    expect(await screen.findByText("Geri alındı")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("undo_development_transfer", { id: "1-2-3" });
  });

  it("explicitly completes a verified interrupted transfer from history", async () => {
    let completed = false;
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "list_development_rename_history") return [];
      if (command === "resume_development_transfer") {
        completed = true;
        return "Film.(2024).mkv";
      }
      return [{
        id: "1-2-3", source: "Film.2024.mkv", target: "Film.(2024).mkv",
        status: completed ? "committed" : "review", canUndo: completed, canResume: !completed,
      }];
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Taşıma geçmişini göster" }));
    expect(await screen.findByText("İnceleme gerekli")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Yarım kalan taşımayı tamamla" }));
    expect(await screen.findByText("Taşıma tamamlandı · Film.(2024).mkv")).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Bu taşımayı geri al" })).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("resume_development_transfer", { id: "1-2-3" });
  });

  it("shows all batch destinations before the user applies them", async () => {
    vi.mocked(invoke).mockClear();
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "prepare_development_batch") {
        return { schemaVersion: 1, id: "batch", moves: [
          { source: "Film.2024.mkv", target: "Film.(2024).mkv" },
          { source: "İkinci.2023.mkv", target: "İkinci.(2023).mkv" },
        ] };
      }
      return 2;
    });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Dosya adları (her satıra bir ad)"), {
      target: { value: "Film.2024.mkv\nİkinci.2023.mkv" },
    });
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "movie" } });
    fireEvent.click(screen.getByRole("button", { name: "Toplu taşıma planını hazırla" }));
    const apply = await screen.findByRole("button", { name: "Toplu taşımayı uygula" });
    expect(screen.getByText("İkinci.2023.mkv → İkinci.(2023).mkv")).toBeTruthy();
    expect(vi.mocked(invoke).mock.calls.some(([command]) => command === "apply_development_batch"))
      .toBe(false);
    fireEvent.click(apply);
    expect(await screen.findByText("2 dosya işlendi.")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("apply_development_batch", { id: "batch" });
  });

  it("uses the dedicated two-root commands for a planned transfer and undo", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "prepare_development_transfer") {
        return { schemaVersion: 1, id: "transfer", source: "Film.2024.mkv", target: "Film.(2024).mkv" };
      }
      return command === "undo_development_transfer" ? "Film.2024.mkv" : "Film.(2024).mkv";
    });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Dosya adı"), { target: { value: "Film.2024.mkv" } });
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "movie" } });
    fireEvent.click(screen.getByRole("button", { name: "İkinci klasöre taşıma planı" }));
    const apply = await screen.findByRole("button", { name: "Taşımayı uygula" });
    expect(screen.getByText("Hedef: yapılandırılmış ikinci klasör")).toBeTruthy();
    fireEvent.click(apply);
    const undo = await screen.findByRole("button", { name: "Son taşımayı geri al" });
    fireEvent.click(undo);
    expect(await screen.findByText("Dosya geri taşındı · Film.2024.mkv")).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("apply_development_transfer", { id: "transfer" });
    expect(invoke).toHaveBeenCalledWith("undo_development_transfer", { id: "transfer" });
  });

  it("inspects media file and plans tracks in development panel", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "inspect_development_media") {
        return {
          tracks: [
            { id: 0, kind: "video", codec: "AVC", isDefault: true },
            { id: 1, kind: "subtitles", codec: "SubRip/SRT", language: "tur", name: "Türkçe", isDefault: false },
          ],
          raw: {},
        };
      }
      if (command === "plan_development_tracks") {
        return {
          kept: [{ id: 1, kind: "subtitles", codec: "SubRip/SRT", language: "tur", isDefault: true }],
          removed: [],
          unclear: [],
          defaultId: 1,
        };
      }
      return undefined;
    });

    render(<App />);
    const inspectBtn = await screen.findByRole("button", { name: /İncele/ });
    fireEvent.click(inspectBtn);

    expect(await screen.findByText(/İncelendi: 2 parça bulundu/)).toBeTruthy();
    expect(await screen.findByTestId("tracks-summary")).toBeTruthy();
    expect(await screen.findByTestId("subtitles-plan")).toBeTruthy();
    expect(screen.getByText(/1 tutulacak/)).toBeTruthy();
  });

  it("opens subtitle document and exports WebVTT copy in development panel", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "open_development_subtitle") {
        return {
          relative: "ornek.srt",
          format: "SRT",
          encoding: "cp1254",
          sha256: "abc123",
          cues: [{ start: 1000, end: 2500, text: "Merhaba İstanbul" }],
          issues: {},
        };
      }
      if (command === "export_development_subtitle") {
        return "ornek.disaktarilmis.vtt";
      }
      return undefined;
    });

    render(<App />);
    const openBtn = await screen.findByRole("button", { name: "Altyazıyı aç" });
    fireEvent.click(openBtn);

    expect(await screen.findByText(/Altyazı yüklendi · 1 satır \(CP1254\)/)).toBeTruthy();
    expect(await screen.findByTestId("subtitle-doc-summary")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "WebVTT dışa aktar" }));
    expect(await screen.findByText(/Dışa aktarıldı: ornek\.disaktarilmis\.vtt/)).toBeTruthy();
  });

  it("compares source and target subtitles and displays merged review summary", async () => {
    vi.mocked(invoke).mockImplementation(async (command, args) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "open_development_subtitle") {
        const rel = (args as { relative?: string })?.relative ?? "ornek.srt";
        return {
          relative: rel,
          format: "SRT",
          encoding: "utf-8",
          sha256: "def456",
          cues: [{ start: 1000, end: 2500, text: rel === "ornek.srt" ? "Merhaba" : "Hello" }],
          issues: {},
        };
      }
      if (command === "compare_development_subtitles") {
        return {
          matches: [{ kaynak: [0], hedef: [0], durum: "eslesti", guven: "yuksek", baslangicMs: 1000, bitisMs: 2500 }],
          missingCandidates: [],
          offsetSuggestion: { kaymaMs: -1500, baslangictaEslesen: 0, onerilenEslesen: 4, aciklama: "Kayma" },
          timebaseWarnings: [],
          targetQuality: [],
          mergedReview: [{ tur: "kalite_uyarisi", kaynak: "Mevcut kalite denetimi", baslangicMs: 1000, bitisMs: 2500, aciklama: "Test", baglantili: false }],
        };
      }
      return undefined;
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Altyazıyı aç" }));
    const compareBtn = await screen.findByRole("button", { name: "Altyazıları karşılaştır" });
    fireEvent.click(compareBtn);

    expect(await screen.findByTestId("subtitle-compare-summary")).toBeTruthy();
    expect(screen.getByText(/Kayma önerisi: -1500 ms/)).toBeTruthy();
  });

  it("scans recovery candidates and shows operation center log", async () => {
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "scan_development_recovery") {
        return [
          {
            file: "C:/media/.Film.mkv.abcdef012345.backup",
            kind: "backup",
            token: "abcdef012345",
            original: "C:/media/Film.mkv",
            size: 4096,
            status: "ORIJINAL EKSIK - KURTARMA ADAYI (ONAY GEREKLI)",
            mkv_durumu: "YAPI_OKUNDU",
            video_izi: 1,
            ses_izi: 1,
            altyazi_izi: 1,
            aciklama: "mkvmerge izleri okudu",
          },
        ];
      }
      if (command === "get_development_operations") {
        return {
          activeStatus: "Devam eden işlem yok.",
          activeTaskIds: [],
          entries: [
            {
              taskId: "job-1",
              state: "succeeded",
              stateLabel: "Tamamlandı",
              message: "Kurtarma taraması tamamlandı: 1 kalıntı.",
            },
          ],
        };
      }
      return undefined;
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Kurtarma adaylarını tara" }));

    expect(await screen.findByTestId("recovery-findings-list")).toBeTruthy();
    expect(await screen.findByTestId("operation-center-summary")).toBeTruthy();
    expect(screen.getByText(/ORIJINAL EKSIK - KURTARMA ADAYI/)).toBeTruthy();
  });

  it("loads and saves preferences while displaying the pinned Ed25519 trust key", async () => {
    vi.mocked(invoke).mockImplementation(async (command, args) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "load_development_preferences") {
        return {
          preferences: {
            theme: "Koyu",
            window: "Geniş",
            start_page: "Altyazı Stüdyosu",
            recursive: true,
            poster_auto: false,
            subtitle_tags: true,
            mkv_log: false,
            mkv_backup: true,
            ui_font_size: "Büyük",
            subtitle_preview_size: "Normal",
            subtitle_preview_contrast: true,
            archive_root: "",
            last_width: 1360,
            last_height: 860,
            last_maximized: false,
          },
          trustedSigningPublicKey: "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304",
          repository: "mburakharput/uygulama-guncellemeleri",
          baseVersion: "2026.10.28.1",
          hasTmdbToken: true,
          hasOmdbToken: false,
        };
      }
      if (command === "save_development_preferences") {
        const pref = (args as { preferences: Record<string, unknown> }).preferences;
        return {
          theme: pref.theme,
          window: pref.window,
          start_page: pref.start_page,
          recursive: pref.recursive,
          poster_auto: false,
          subtitle_tags: true,
          mkv_log: false,
          mkv_backup: pref.mkv_backup,
          ui_font_size: pref.ui_font_size,
          subtitle_preview_size: "Normal",
          subtitle_preview_contrast: true,
          archive_root: "",
          last_width: 1360,
          last_height: 860,
          last_maximized: false,
        };
      }
      return undefined;
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Ayarları yükle" }));
    expect(await screen.findByText(/89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Ayarları kaydet" }));
    expect(await screen.findByText(/Ayarlar kaydedildi · Tema: Koyu · Yazı boyutu: Büyük/)).toBeTruthy();
  });

  it("navigates all MediAsist pages, switches themes/font scales, and guards MKV remux confirmation", async () => {
    let remuxApplied = false;
    vi.mocked(invoke).mockImplementation(async (command) => {
      if (command === "get_app_info") return appInfoFixture;
      if (command === "inspect_development_media") {
        return {
          tracks: [{ id: 0, kind: "video", codec: "HEVC", isDefault: true }],
          raw: {},
        };
      }
      if (command === "plan_development_tracks") {
        return { kept: [], removed: [], unclear: [], defaultId: null };
      }
      if (command === "apply_development_remux") {
        remuxApplied = true;
        return { target: "Bölüm.mkv", backup: null };
      }
      return undefined;
    });

    render(<App />);
    await screen.findByText("BAĞLI");

    const shell = screen.getByTestId("desktop-shell");
    expect(shell.getAttribute("data-theme")).toBe("Koyu");
    fireEvent.click(screen.getByRole("button", { name: "Temayı değiştir" }));
    expect(shell.getAttribute("data-theme")).toBe("Açık");

    fireEvent.change(screen.getByLabelText("Hızlı yazı boyutu"), {
      target: { value: "Büyük" },
    });
    expect(shell.getAttribute("data-font-scale")).toBe("Büyük");

    // Navigate to MKV Merkezi via sidebar
    fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
    expect(screen.getByTestId("active-page-breadcrumb").textContent).toBe("MKV Merkezi");
    expect(screen.queryByRole("button", { name: "Arşivi tara" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /İncele/ }));
    const remuxBtn = await screen.findByRole("button", { name: /Remux Uygula/ });
    fireEvent.click(remuxBtn);
    // Confirmation panel appears BEFORE mutating IPC is called!
    expect(remuxApplied).toBe(false);
    expect(screen.getByRole("region", { name: "Remux onay paneli" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Onayla ve Remux Başlat" }));
    expect(await screen.findByText(/Remux tamamlandı: Bölüm\.mkv/)).toBeTruthy();
    expect(remuxApplied).toBe(true);
  });

  it("virtualizes 10,000 subtitle rows with bounded DOM nodes and supports keyboard edit + undo/redo", async () => {
    vi.mocked(invoke).mockResolvedValue(appInfoFixture);

    render(<App />);
    await screen.findByText("BAĞLI");

    fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
    fireEvent.click(screen.getByRole("button", { name: "10.000 satır yükle (sanal tablo)" }));

    const viewport = await screen.findByTestId("virtual-subtitle-viewport");
    const grid = viewport.querySelector("table");
    expect(grid?.getAttribute("aria-rowcount")).toBe("10000");

    // Only visible + overscan rows should be rendered in DOM (< 40 rows out of 10,000!)
    const renderedRows = viewport.querySelectorAll("tbody tr.subtitle-row");
    expect(renderedRows.length).toBeGreaterThan(5);
    expect(renderedRows.length).toBeLessThan(40);

    // Keyboard End jumps to row 10,000; Enter opens inline editor; Ctrl+Z undoes edit
    fireEvent.keyDown(viewport, { key: "End" });
    expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır #10000");

    fireEvent.keyDown(viewport, { key: "Enter" });
    const inlineInput = screen.getByLabelText("Satır 10000 metni");
    fireEvent.change(inlineInput, { target: { value: "Düzenlenmiş 10000. satır" } });
    fireEvent.click(screen.getByRole("button", { name: "Uygula" }));
    expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Düzenlenmiş 10000. satır");

    fireEvent.keyDown(viewport, { key: "z", ctrlKey: true });
    expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Satır 10000 · İstanbul");

    fireEvent.keyDown(viewport, { key: "y", ctrlKey: true });
    expect(screen.getByTestId("subtitle-live-preview").textContent).toContain("Düzenlenmiş 10000. satır");
  });
});

it("shows native MKV analysis in the release file and track tables", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "select_release_mkv_tools") return undefined;
    if (command === "analyze_release_mkv") return [{
      name: "Film.mkv", durationSeconds: 62, tracks: [
        { id: 0, kind: "video", codec: "AVC", isDefault: true },
        { id: 1, kind: "audio", codec: "AAC", isDefault: false, channels: 2 },
      ],
    }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
  fireEvent.click(await screen.findByRole("button", { name: "MKVToolNix klasörünü seç" }));
  await act(async () => {});
  fireEvent.click(screen.getByRole("button", { name: "Dosya seç ve analiz et" }));
  expect(await screen.findByText("00:01:02")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Ses" }));
  expect(screen.getByText("AAC")).toBeTruthy();
});

it("keeps a running archive integrity job visible when switching to the operation center", async () => {
  vi.stubEnv("MODE", "production");
  let finish!: (result: { name: string; files: number }) => void;
  const running = new Promise<{ name: string; files: number }>((resolve) => { finish = resolve; });
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "create_archive_integrity") return running;
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Bütünlüğü & Kopyalar" }));
  fireEvent.click(await screen.findByRole("button", { name: "Bütünlük kaydı oluştur" }));
  fireEvent.click(screen.getByRole("button", { name: "İşlem Merkezi" }));
  expect(screen.getByRole("button", { name: "Durdur" })).toBeTruthy();
  await act(async () => { finish({ name: "kontrol.json", files: 3 }); });
  fireEvent.click(screen.getByRole("button", { name: /Tamamlananlar/ }));
  expect(screen.getByText("Tamamlandı.")).toBeTruthy();
});

it("shows an archive move table and target folders before applying a native plan", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "archive-plan", moves: [
        { source: "Sezon.01.WEBRip/Dizi.S01E01.mkv", target: "Dizi/Sezon 01/E01.mkv" },
        { source: "Dizi.S01E02.mkv", target: "Dizi/Sezon 01/E02.mkv" },
      ],
    };
    if (command === "apply_development_batch") return 2;
    throw new Error(String(command));
  });
  // This scenario exercises file operations, not missing technical naming fields.
  // Use a profile that matches the deliberately minimal mock filenames.
  const profileKey = "mediasist.archive.profile.v2";
  localStorage.setItem(profileKey, JSON.stringify({
    kind: "Dizi", separator: ".", folder: "Kompakt Düzen", yearParentheses: false,
    fields: ["title", "episode"],
  }));
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  // DevelopmentNaming mounts only after get_app_info resolves. Keep the
  // stored profile until that mount (afterEach also cleans it on failure).
  const apply = await screen.findByRole("button", { name: "Onayla ve uygula" });
  localStorage.removeItem(profileKey);
  expect((apply as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Dosya Seç" }));
  expect(await screen.findByText("Dizi/Sezon 01/E01.mkv")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_selected_batch", {
    automaticKind: true,
    profile: expect.objectContaining({ fields: ["title", "episode"] }),
  });
  const seasonStyle = screen.getByRole("combobox", { name: "Sezon klasörü stili" });
  expect(within(seasonStyle).getByRole("option", { name: /^Dizi S01(?:$| )/ })).toBeTruthy();
  expect(within(seasonStyle).getByRole("option", { name: /^S01 - Dizi(?:$| )/ })).toBeTruthy();
  expect(within(seasonStyle).getByRole("option", { name: /^Dizi - 1\. Sezon(?:$| )/ })).toBeTruthy();
  const season = screen.getByRole("button", { name: /Sezon 01/ });
  expect(season.getAttribute("aria-expanded")).toBe("true");
  fireEvent.click(season);
  expect(screen.queryByText("Dizi/Sezon 01/E01.mkv")).toBeNull();
  fireEvent.click(season);
  expect(screen.getByText("Dizi/Sezon 01/E01.mkv")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Klasör Ağacı/ }));
  const tree = screen.getByRole("region", { name: "Canlı klasör ağacı" });
  const summary = within(tree).getByText("Sezon 01");
  expect(summary.closest("details")?.open).toBe(false);
  fireEvent.click(summary);
  expect(summary.closest("details")?.open).toBe(true);
  fireEvent.click(within(tree).getByRole("button", { name: "Liste" }));
  expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
  const draftApproval = await screen.findByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
  const confirm = screen.getByRole("button", { name: "Onayla ve uygula" }) as HTMLButtonElement;
  expect(confirm.disabled).toBe(true);
  fireEvent.click(draftApproval);
  expect(confirm.disabled).toBe(false);
  fireEvent.click(confirm);
  expect(invoke).toHaveBeenCalledWith("apply_development_batch", { id: "archive-plan" });
});

it("loads technical information for the prepared naming plan without moving files", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "name-plan", moves: [{ source: "Dizi.S01E02.mkv", target: "Dizi/S01E02.mkv" }],
    };
    if (command === "inspect_naming_plan") return [{
      source: "Dizi.S01E02.mkv",
      filename: { title: "Dizi", season: "01", number: "02", resolution: "1080p", bit: "10bit" },
      video: "h264 · 10bit", dimensions: "1920 × 1080", audio: "aac", probeStatus: "Dosyadan okundu",
    }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: "Dizi/S01E02.mkv" });
  fireEvent.click(screen.getByRole("button", { name: "Bölüm ve teknik bilgileri bul" }));
  expect(await screen.findByText("1920 × 1080 · h264 · 10bit · aac")).toBeTruthy();
  expect(screen.getByText("Dizi · S01E02")).toBeTruthy();
  expect(screen.getAllByText(/10bit/)).toHaveLength(1);
  expect(invoke).toHaveBeenCalledWith("inspect_naming_plan", { id: "name-plan", series: true });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
});

it("requires a validated revised target before applying the renamed file", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "old-plan", moves: [{ source: "Eski.mkv", target: "Dizi/Yeni.mkv" }],
    };
    if (command === "revise_naming_target") return {
      schemaVersion: 1, id: "edited-plan", moves: [{ source: "Eski.mkv", target: "Dizi/Elle.mkv" }],
    };
    if (command === "apply_development_rename") return { schemaVersion: 1, id: "edited-plan", target: "Dizi/Elle.mkv" };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "Hedef adını düzenle: Eski.mkv" }));
  fireEvent.change(screen.getByLabelText("Yeni dosya adı"), { target: { value: "Elle.mkv" } });
  expect((screen.getByRole("button", { name: "Onayla ve uygula" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Hedefi doğrula" }));
  await screen.findByText("Hedef adı güncellendi.");
  expect(invoke).toHaveBeenCalledWith("revise_naming_target", { id: "old-plan", source: "Eski.mkv", target: "Elle.mkv" });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
  const draftApproval = screen.queryByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
  if (draftApproval) fireEvent.click(draftApproval);
  fireEvent.click(screen.getByRole("button", { name: "Onayla ve uygula" }));
  expect(invoke).toHaveBeenCalledWith("apply_development_rename", { id: "edited-plan" });
});

it("shows a TVmaze episode beside the OMDb result without applying a move", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "online-plan", moves: [{ source: "Dizi.S01E02.mkv", target: "Dizi/S01E02.mkv" }],
    };
    if (command === "lookup_naming_episode") return args && "showId" in args && args.showId === 42 ? {
      matchedTitle: "Dizi", episodeName: "İkinci Bölüm", tvmazeStatus: "Eşleşti",
      imdbStatus: "OMDb anahtarı gerekli", imdbRating: "",
    } : {
      matchedTitle: "", episodeName: null, tvmazeStatus: "Eşleşme gerekli",
      imdbStatus: "OMDb anahtarı gerekli", imdbRating: "",
      candidates: [{ id: 42, name: "Dizi", premiered: "2024-01-02" }],
    };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "Çevrimiçi ara: Dizi.S01E02.mkv" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dizi (2024)" }));
  expect(await screen.findByText("Bölüm adı · İkinci Bölüm")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Bölüm adını hedefe ekle" }));
  expect((screen.getByLabelText("Yeni dosya adı") as HTMLInputElement).value).toBe("S01E02 - İkinci Bölüm.mkv");
  expect(invoke).toHaveBeenCalledWith("lookup_naming_episode", {
    id: "online-plan", source: "Dizi.S01E02.mkv", series: true, showId: 42,
  });
  expect(invoke).not.toHaveBeenCalledWith("revise_naming_target", expect.anything());
  expect(screen.getByText("IMDb (OMDb) · OMDb anahtarı gerekli")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("lookup_naming_episode", {
    id: "online-plan", source: "Dizi.S01E02.mkv", series: true,
  });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
});

it("lists TMDB title matches and transfers a selected candidate to the naming target editor", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "tmdb-plan", moves: [{ source: "Dizi.S01E02.mkv", target: "Dizi/Dizi.S01E02.mkv" }],
    };
    if (command === "search_naming_tmdb") return [
      { id: 12, title: "Yeni Dizi", originalTitle: "Original Show", year: "2024" },
    ];
    if (command === "revise_naming_target") {
      const { target } = args as { target: string };
      return {
        schemaVersion: 1, id: "tmdb-plan-2",
        moves: [{ source: "Dizi.S01E02.mkv", target: `Dizi/${target}` }],
      };
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "TMDB'de ara: Dizi.S01E02.mkv" }));
  expect(await screen.findByText("Yeni Dizi (2024) · Original Show")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("search_naming_tmdb", { id: "tmdb-plan", source: "Dizi.S01E02.mkv", series: true });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "TMDB adayını hedefe aktar: Yeni Dizi" }));
  const input = await screen.findByLabelText("Yeni dosya adı") as HTMLInputElement;
  expect(input.value).toBe("Yeni.Dizi.S01E02.mkv");
  fireEvent.click(screen.getByRole("button", { name: "Hedefi doğrula" }));
  expect(await screen.findByRole("cell", { name: "Dizi/Yeni.Dizi.S01E02.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("revise_naming_target", {
    id: "tmdb-plan", source: "Dizi.S01E02.mkv", target: "Yeni.Dizi.S01E02.mkv",
  });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
});

it("exports an explicitly chosen subtitle encoding as a copy", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [{ start: 1000, end: 2000, text: "Çağrı" }];
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 7, document: {
      relative: "Bölüm.srt", format: "SRT", encoding: "utf-8", sha256: "source-hash", cues, issues: {},
    } };
    if (command === "write_selected_subtitle") return "Bölüm.MediAsist.v1.srt";
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.change(await screen.findByLabelText("Altyazı araçları"), { target: { value: "kodlama" } });
  fireEvent.change(screen.getByLabelText("Hedef kodlama"), { target: { value: "cp1254" } });
  fireEvent.click(screen.getByRole("button", { name: "SRT kopyası kaydet" }));
  expect(await screen.findByText("Kodlanmış SRT kopyası kaydedildi: Bölüm.MediAsist.v1.srt")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("write_selected_subtitle", {
    selectionId: 7, expectedSha256: "source-hash", cues, format: undefined, encoding: "cp1254",
  });
  expect(invoke).not.toHaveBeenCalledWith("save_selected_subtitle_in_place", expect.anything());
});

it("previews and applies a recap phrase in the subtitle editor with undo", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [{ start: 1000, end: 2000, text: "Daha önce..." }];
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 7, document: {
      relative: "Breaking.Bad.S01E02.srt", format: "SRT", encoding: "utf-8", sha256: "source-hash", cues, issues: {},
    } };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.click(await screen.findByText("Önceki bölüm araçları", { selector: "summary" }));
  expect(screen.getByLabelText("Önceki bölüm önizlemesi").textContent).toBe("<i>Breaking Bad'de daha önce...</i>");
  fireEvent.click(screen.getByRole("button", { name: "Açık dosyada eşleşmeleri göster" }));
  fireEvent.click(screen.getByRole("button", { name: "Eşleşen satırları uygula" }));
  expect(screen.getByRole("button", { name: "Geri al (1)" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Geri al (1)" }));
  expect(screen.getByRole("button", { name: "Yinele (1)" })).toBeTruthy();
  expect(invoke).not.toHaveBeenCalledWith("write_selected_subtitle", expect.anything());
});

it("previews multiple recap files and saves only explicitly confirmed copies", async () => {
  vi.stubEnv("MODE", "production");
  const cues = [
    { start: 1000, end: 2000, text: "Daha önce..." },
    { start: 181000, end: 183000, text: "Daha önce..." },
  ];
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_selected_subtitle") return { selectionId: 7, document: {
      relative: "Breaking.Bad.S01E01.srt", format: "SRT", encoding: "utf-8", sha256: "source-hash", cues, issues: {},
    } };
    if (command === "preview_subtitle_recap_batch") return { id: 15, files: [
      { name: "Breaking.Bad.S01E02.srt", cues },
      { name: "Breaking.Bad.S01E03.srt", cues: [{ start: 1000, end: 2000, text: "Merhaba" }] },
    ] };
    if (command === "apply_subtitle_recap_batch") return [{
      source: "Breaking.Bad.S01E02.srt", output: "Breaking.Bad.S01E02.MediAsist.v1.srt", error: null,
    }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Altyazı Stüdyosu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Altyazı dosyası seç" }));
  fireEvent.click(await screen.findByText("Önceki bölüm araçları", { selector: "summary" }));
  fireEvent.click(screen.getByRole("button", { name: "Birden fazla SRT’de eşleştir" }));
  const apply = await screen.findByRole("button", { name: "Onayla ve SRT kopyalarını kaydet" });
  expect(invoke).not.toHaveBeenCalledWith("apply_subtitle_recap_batch", expect.anything());
  fireEvent.click(apply);
  expect(await screen.findByText(/Breaking.Bad.S01E02.MediAsist.v1.srt/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("apply_subtitle_recap_batch", { id: 15, files: [
    { index: 0, changes: [{ index: 0, text: "<i>Breaking Bad'de daha önce...</i>" }] },
  ] });
});

it("routes a chosen RAR input to native MKV analysis", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "analyze_release_mkv") return [{
      fileId: 9, name: "Arsiv.S01E01.mkv", durationSeconds: 120, tracks: [],
      subtitlePlan: { kept: [], removed: [], unclear: [] },
    }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
  const toolsButtons = await screen.findAllByText(/Araçlar/);
  fireEvent.click(toolsButtons[toolsButtons.length - 1]);
  fireEvent.click(screen.getByRole("button", { name: "RAR arşivinden MKV aç" }));
  expect(await screen.findByRole("button", { name: "Arsiv.S01E01.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("analyze_release_mkv", { input: "rar" });
});

it.each(["remove", "single", "all"] as const)("applies the selected archive files (%s)", async (mode) => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "archive-batch", moves: [
        { source: "a.mkv", target: "A/a.mkv" },
        { source: "b.mkv", target: "b.mkv" },
      ],
    };
    if (command === "retain_naming_plan_sources") return {
      schemaVersion: 1, id: "archive-one", moves: [{ source: "b.mkv", target: "B/b.mkv" }],
    };
    if (command === "apply_development_rename") return { schemaVersion: 1, id: "archive-one", target: "b.mkv" };
    if (command === "apply_development_batch") return mode === "single"
      ? { count: 1, warnings: [], remaining: { schemaVersion: 1, id: "rest", moves: [{ source: "a.mkv", target: "A/a.mkv" }] } }
      : { count: 2, warnings: [] };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  const first = await screen.findByRole("checkbox", { name: "Seç: a.mkv" });
  if (mode === "remove") fireEvent.click(first);
  if (mode === "single") fireEvent.click(screen.getByRole("button", { name: "Yalnız bu yapımı seç · b" }));
  if (mode === "remove") {
    fireEvent.click(screen.getByRole("button", { name: "İşaretsizleri listeden çıkar" }));
    await screen.findByText("Plan güncellendi.");
    expect(screen.queryByRole("cell", { name: "a.mkv" })).toBeNull();
    expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
  } else {
    fireEvent.click(screen.getByRole("checkbox", { name: "MKV iç başlığı eşitle" }));
  }
  const draftApproval = screen.queryByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
  if (draftApproval) fireEvent.click(draftApproval);
  fireEvent.click(screen.getByRole("button", { name: "Onayla ve uygula" }));
  if (mode === "all") {
    expect(invoke).not.toHaveBeenCalledWith("retain_naming_plan_sources", expect.anything());
    expect(invoke).toHaveBeenCalledWith("apply_development_batch", { id: "archive-batch", syncInternalTitle: true });
  } else if (mode === "single") {
    expect(invoke).toHaveBeenCalledWith("apply_development_batch", { id: "archive-batch", sources: ["b.mkv"], syncInternalTitle: true });
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: "Seç: b.mkv" })).toBeNull());
    expect(screen.getByRole("cell", { name: "A/a.mkv" })).toBeTruthy();
  } else {
    expect(invoke).toHaveBeenCalledWith("retain_naming_plan_sources", { id: "archive-batch", sources: ["b.mkv"] });
    expect(invoke).toHaveBeenCalledWith("apply_development_rename", { id: "archive-one" });
  }
});

it.each([
  ["Show.S01E01 (1080p BluRay x265) [UTR].mkv", "Show.S01E01.1080p.x265.HEVC-[UTR].mkv", false],
  ["Show.S01E01.1080p.x265.HEVC.mkv", "Show/S01/Show.S01E01.1080p.x265.HEVC.mkv", true],
])("checks the publisher for %s", async (source, target, blocked) => {
  vi.stubEnv("MODE", "production");
  const key = "mediasist.archive.profile.v2";
  localStorage.setItem(key, JSON.stringify({
    kind: "Dizi", separator: ".", folder: "Kompakt D\u00fczen", yearParentheses: false, fields: ["group"],
  }));
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "publisher-plan", moves: [{ source, target }],
    };
    throw new Error(String(command));
  });
  try {
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Dosya Se\u00e7" }));
    await screen.findByRole("cell", { name: target });
    const approval = screen.queryByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
    if (approval) fireEvent.click(approval);
    const apply = screen.getByRole("button", { name: "Onayla ve uygula" }) as HTMLButtonElement;
    expect(apply.disabled).toBe(blocked);
    if (blocked) {
      fireEvent.keyDown(window, { key: "Enter", ctrlKey: true });
      expect(invoke).not.toHaveBeenCalledWith("apply_development_rename", expect.anything());
      expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
    }
  } finally {
    localStorage.removeItem(key);
  }
});

it("sends independent archive folder layers in the approved profile", async () => {
  vi.stubEnv("MODE", "production");
  const key = "mediasist.archive.profile.v2";
  localStorage.setItem(key, JSON.stringify({
    kind: "Dizi", separator: ".", folder: "Kompakt Düzen", yearParentheses: false,
    seriesFirstYear: "2010", seasonFirstYear: "2015", seasonYearMap: { "1": ["2015", "2015"] },
  }));
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "layers", moves: [
        { source: "a.mkv", target: "S01/a.mkv" },
        { source: "b.mkv", target: "S01/b.mkv" },
      ],
    };
    throw new Error(String(command));
  });
  try {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
    expect((await screen.findByLabelText("Başlangıç yılı") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("Sezon başlangıç yılı") as HTMLInputElement).value).toBe("");
    const visibleFolderSelect = (await screen.findAllByLabelText("Sezon klasörü stili")).find((el) => !el.closest("[hidden]"))!;
    fireEvent.change(visibleFolderSelect, { target: { value: "Dizi Adı S01" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Dizi klasörü" }));
    fireEvent.change(screen.getByLabelText("Sezon başlangıç yılı"), { target: { value: "2018" } });
    fireEvent.change(screen.getByLabelText("Sezon bitiş yılı"), { target: { value: "2019" } });
    fireEvent.click(screen.getByRole("button", { name: "Dosya Seç" }));
    expect(await screen.findByRole("cell", { name: "S01/a.mkv" })).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("prepare_selected_batch", {
      automaticKind: true,
      profile: expect.objectContaining({ includeSeriesFolder: false, seasonFirstYear: "", seasonLastYear: "" }),
    });
  } finally {
    localStorage.removeItem(key);
  }
});

it("keeps naming plan across tab switches, replans live on profile change, and batch-applies found episodes", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "folder-plan", moves: [
        { source: "Show.S01E01.720p.WEBRip-GRP.mkv", target: "Show/S01/Show.S01E01.720p-GRP.mkv" },
        { source: "Show.S02E01.720p.WEBRip-GRP.mkv", target: "Show/S02/Show.S02E01.Second.720p-GRP.mkv" },
      ],
    };
    if (command === "inspect_naming_plan") return [
      { source: "Show.S01E01.720p.WEBRip-GRP.mkv", filename: { title: "Show", season: "01", number: "01", episode_title: "Pilot" }, video: "hevc", dimensions: "1280 × 720", audio: "aac", probeStatus: "Dosyadan okundu" },
      { source: "Show.S02E01.720p.WEBRip-GRP.mkv", filename: { title: "Show", season: "02", number: "01", episode_title: "Second" }, video: "hevc", dimensions: "1280 × 720", audio: "aac", probeStatus: "Dosyadan okundu" },
    ];
    if (command === "revise_naming_targets_batch") return {
      schemaVersion: 1, id: "folder-plan-ep", moves: [
        { source: "Show.S01E01.720p.WEBRip-GRP.mkv", target: "Show/S01/Show.S01E01.Pilot.720p-GRP.mkv" },
        { source: "Show.S02E01.720p.WEBRip-GRP.mkv", target: "Show/S02/Show.S02E01.Second.720p-GRP.mkv" },
      ],
    };
    if (command === "replan_naming_profile") return {
      schemaVersion: 1, id: "folder-plan-re", moves: [
        { source: "Show.S01E01.720p.WEBRip-GRP.mkv", target: "Show/S01 - Show/Show.S01E01.Pilot.720p-GRP.mkv" },
        { source: "Show.S02E01.720p.WEBRip-GRP.mkv", target: "Show/S02 - Show/Show.S02E01.Second.720p-GRP.mkv" },
      ],
    };
    if (command === "get_release_operations_snapshot") return { jobs: [], history: [], telemetry: null };
    throw new Error(String(command));
  });
  // Deliberately require missing bit depth to exercise notice prioritization.
  // Episode-name actions must remain accessible before a final move is allowed.
  const profileKey = "mediasist.archive.profile.v2";
  localStorage.setItem(profileKey, JSON.stringify({
    kind: "Dizi", separator: ".", folder: "Kompakt Düzen", yearParentheses: false,
    fields: ["title", "episode", "episode_title", "resolution", "source", "group", "bit"],
  }));
  render(<App />);
  const picker = await screen.findByRole("button", { name: "Dosya Seç" });
  localStorage.removeItem(profileKey);
  fireEvent.click(picker);
  expect(await screen.findByRole("cell", { name: "Show/S01/Show.S01E01.720p-GRP.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_selected_batch", {
    automaticKind: true,
    profile: expect.objectContaining({ fields: ["title", "episode", "episode_title", "resolution", "source", "group", "bit"] }),
  });
  fireEvent.click(screen.getByRole("button", { name: "Bölüm ve teknik bilgileri bul" }));
  const applyEpisodes = await screen.findByRole("button", { name: "Bölüm adlarını uygula (1)" });
  expect((screen.getByRole("button", { name: "Onayla ve uygula" }) as HTMLButtonElement).disabled).toBe(true);
  // The missing-field warning must not hide the non-destructive action.
  fireEvent.click(applyEpisodes);
  expect(await screen.findByRole("cell", { name: "Show/S01/Show.S01E01.Pilot.720p-GRP.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("revise_naming_targets_batch", {
    id: "folder-plan",
    revisions: [{ source: "Show.S01E01.720p.WEBRip-GRP.mkv", target: "Show.S01E01.Pilot.720p-GRP.mkv" }],
  });
  expect(screen.queryByRole("button", { name: /Bölüm adlarını uygula/ })).toBeNull();
  fireEvent.change(screen.getByRole("combobox", { name: "Sezon klasörü stili" }), { target: { value: "S01 - Yapım Adı" } });
  expect(await screen.findByRole("cell", { name: "Show/S02 - Show/Show.S02E01.Second.720p-GRP.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("replan_naming_profile", expect.objectContaining({
    profile: expect.objectContaining({ episodeTitles: {
      "Show.S01E01.720p.WEBRip-GRP.mkv": "Pilot",
    } }),
  }));
  expect(await screen.findByRole("cell", { name: "Show/S01 - Show/Show.S01E01.Pilot.720p-GRP.mkv" })).toBeTruthy();
  // Switch away to İşlem Merkezi and back: loaded list must persist!
  fireEvent.click(screen.getByRole("button", { name: "İşlem Merkezi" }));
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Yöneticisi" }));
  expect(screen.getByRole("cell", { name: "Show/S01 - Show/Show.S01E01.Pilot.720p-GRP.mkv" })).toBeTruthy();
});

it("previews matching subtitles in the same plan and reports partial metadata failures", async () => {
  vi.stubEnv("MODE", "production");
  localStorage.clear();
  vi.mocked(invoke).mockClear();
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "video", moves: [{ source: "Eski.S01E01.720p.x264-GRP.mkv", target: "Yeni.2024.S01E01.720p.WEB-DL.10bit.x264-GRP.mkv" }],
    };
    if (command === "add_naming_sidecars") return { schemaVersion: 1, id: "sidecars", moves: [
      { source: "Eski.S01E01.720p.x264-GRP.mkv", target: "Yeni.2024.S01E01.720p.WEB-DL.10bit.x264-GRP.mkv" },
      { source: "Eski.tr.srt", target: "Yeni.tr.srt" },
    ] };
    if (command === "apply_development_batch") return {
      count: 2, warnings: ["MKV iç başlığı eşitlenemedi: Yeni.2024.S01E01.720p.WEB-DL.10bit.x264-GRP.mkv"],
    };
    throw new Error(String(command));
  });
  // This scenario exercises file operations, not missing technical naming fields.
  // Use a profile that matches the deliberately minimal mock filenames.
  const profileKey = "mediasist.archive.profile.v2";
  localStorage.setItem(profileKey, JSON.stringify({
    kind: "Dizi", separator: ".", folder: "Kompakt Düzen", yearParentheses: false,
    fields: ["title", "episode", "resolution", "codec", "group", "bit", "source"],
  }));
  render(<App />);
  const picker = await screen.findByRole("button", { name: "Dosya Seç" });
  localStorage.removeItem(profileKey);
  fireEvent.click(picker);
  fireEvent.click(await screen.findByRole("button", { name: "Eş altyazıları plana ekle" }));
  expect(await screen.findByRole("cell", { name: "Yeni.tr.srt" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_selected_batch", {
    automaticKind: true,
    profile: expect.objectContaining({ fields: ["title", "episode", "resolution", "codec", "group", "bit", "source"] }),
  });
  expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
  const approval = await screen.findByRole("checkbox", { name: /belirsiz dosyanın taslak hedeflerini kontrol ettim/ });
  const apply = await screen.findByRole("button", { name: "Onayla ve uygula" });
  expect((apply as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(approval);
  expect((apply as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(apply);
  expect(await screen.findByText(/MKV iç başlığı eşitlenemedi/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("apply_development_batch", { id: "sidecars" });
});

it("adds a second archive selection to the active plan and keeps one stable tab strip", async () => {
  vi.stubEnv("MODE", "production");
  const first = { source: "Law.and.Order.SVU.S15E01.mkv", target: "SVU/S15/E01.mkv" };
  const overview = "Uzak bir kasabada geçen uzun bir hikâye. ".repeat(8) + "Açıklamanın son cümlesi.";
  const second = { source: "Law.and.Order.SVU.S15E02.mkv", target: "SVU/S15/E02.mkv" };
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") {
      const append = args && "appendTo" in args;
      return {
        schemaVersion: 1, id: append ? "combined-plan" : "first-plan",
        moves: append ? [first, second] : [first],
      };
    }
    if (command === "lookup_archive_series_years") return {
      matchedTitle: "Law & Order: Special Victims Unit", provider: "tvmaze", providerId: 103,
      imdbId: "tt0203259",
      seriesFirstYear: "1999", seriesLastYear: "–", seasonYears: {}, overview,
      detail: "TV kanalı · Polisiye · Dram",
      posterUrl: "https://static.tvmaze.com/uploads/images/medium_portrait/1/2.jpg",
    };
    if (command === "fetch_candidate_poster_preview") return "data:image/jpeg;base64,AA==";
    if (command === "inspect_naming_plan") return [{ source: first.source, filename: {
      title: "Law and Order SVU", season: "15", number: "01", episode_title: "Surrender Benson",
    }, probeStatus: "Dosyadan okundu" }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  fireEvent.click(await screen.findByRole("button", { name: "Listeye ekle" }));
  await screen.findByRole("cell", { name: second.target });
  expect(screen.getByRole("cell", { name: first.target })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("prepare_selected_batch", expect.objectContaining({ appendTo: "first-plan" }));

  const tabs = screen.getByRole("navigation", { name: "Arşiv bölümleri" });
  fireEvent.click(screen.getByRole("button", { name: "Arşiv Envanteri (ZIP / RAR / TVmaze)" }));
  expect(screen.getByRole("navigation", { name: "Arşiv bölümleri" })).toBe(tabs);
  fireEvent.click(screen.getByRole("button", { name: "Adlandırma & Klasörleme" }));
  expect(screen.getByRole("cell", { name: second.target })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Yapım Bilgisi Bul" }));
  expect((await screen.findAllByText("Law & Order: Special Victims Unit")).length).toBeGreaterThan(0);
  const info = screen.getByText(/Açıklamanın son cümlesi/).closest("[tabindex='0']");
  expect(info).toBeTruthy();
  fireEvent.mouseEnter(info!);
  const tooltip = screen.getByRole("tooltip");
  expect(tooltip.textContent).toContain("Açıklamanın son cümlesi.");
  expect(info?.contains(tooltip)).toBe(false);
  fireEvent.keyDown(info!, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).toBeNull();

  const poster = await screen.findByRole("button", { name: "Posteri büyüt" });
  const dialog = poster.closest("[role='region']")!.querySelector("dialog")!;
  // JSDOM does not implement the native dialog top layer.
  const showModal = vi.fn(() => dialog.setAttribute("open", ""));
  const close = vi.fn(() => dialog.removeAttribute("open"));
  Object.assign(dialog, { showModal, close });
  fireEvent.click(poster);
  expect(showModal).toHaveBeenCalledOnce();
  expect(screen.getByRole("dialog", { name: /büyük poster/ })).toBe(dialog);
  expect(poster.contains(dialog)).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Poster önizlemesini kapat" }));
  expect(close).toHaveBeenCalledOnce();
  expect(dialog.hasAttribute("open")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Bölüm ve teknik bilgileri bul" }));
  await screen.findByText(/Surrender Benson/);
  expect(invoke).toHaveBeenCalledWith("inspect_naming_plan", expect.objectContaining({
    matchedProvider: "tvmaze", matchedId: 103, matchedSource: second.source,
  }));
  const imdb = screen.getByLabelText("IMDb ID (isteğe bağlı)") as HTMLInputElement;
  expect(imdb.value).toBe("tt0203259");
  fireEvent.change(imdb, { target: { value: "tt4406178" } });
  fireEvent.keyDown(imdb, { key: "Enter" });
  expect(invoke).toHaveBeenCalledWith("lookup_archive_series_years", expect.objectContaining({ imdbId: "tt4406178" }));
  await waitFor(() => expect(imdb.disabled).toBe(false));
  fireEvent.change(imdb, { target: { value: "TT1234567" } });
  fireEvent.click(screen.getByRole("button", { name: "IMDb ID ile ara" }));
  expect(invoke).toHaveBeenCalledWith("lookup_archive_series_years", expect.objectContaining({ imdbId: "tt1234567" }));
  await waitFor(() => expect(imdb.value).toBe("tt0203259"));
});

it("replaces the archive plan only after a new file selection succeeds", async () => {
  vi.stubEnv("MODE", "production");
  let picks = 0;
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") {
      picks++;
      if (picks === 2) throw { message: "Seçim iptal edildi." };
      const title = picks === 1 ? "First" : "Second";
      return { schemaVersion: 1, id: title, moves: [{ source: `${title}.mkv`, target: `${title}/S01E01.mkv` }] };
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: "First/S01E01.mkv" });
  fireEvent.click(screen.getByRole("button", { name: "Dosyaları değiştir" }));
  await screen.findByText("Seçim iptal edildi.");
  expect(screen.getByRole("cell", { name: "First/S01E01.mkv" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Dosyaları değiştir" }));
  await screen.findByRole("cell", { name: "Second/S01E01.mkv" });
  expect(screen.queryByRole("cell", { name: "First/S01E01.mkv" })).toBeNull();
});

it("uses shared series lookup for poster search without a naming plan", async () => {
  vi.stubEnv("MODE", "production");
  const posterUrl = "https://static.tvmaze.com/uploads/images/medium_portrait/1/2.jpg";
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "suggest_last_poster_folder") return null;
    if (command === "lookup_archive_series_years") return {
      matchedTitle: "Kuzey", provider: "tvmaze", providerId: 12,
      seriesFirstYear: "2011", seriesLastYear: "2013", seasonYears: {},
      posterUrl, detail: "TV kanalı", overview: "Dizi özeti",
    };
    if (command === "fetch_candidate_poster_preview") return "data:image/jpeg;base64,AA==";
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Poster / Klasör Simgesi" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Dizi veya film adı" }), { target: { value: "Kuzey" } });
  fireEvent.click(screen.getByRole("button", { name: "Posteri bul" }));
  expect(await screen.findByRole("img", { name: "Kuzey" })).toBeTruthy();
  expect(screen.getByText("Dizi özeti").closest("button")?.textContent).toContain("Kuzey");
  expect(invoke).toHaveBeenCalledWith("lookup_archive_series_years", expect.objectContaining({ title: "Kuzey" }));
  expect(invoke).toHaveBeenCalledWith("fetch_candidate_poster_preview", { posterUrl });
  expect(invoke).not.toHaveBeenCalledWith("search_tmdb_posters", expect.anything());
});

it("automatically prepares numbered productions as archive seasons without a form", async () => {
  vi.stubEnv("MODE", "production");
  const first = { source: "Ocean.S01E01.mkv", target: "Ocean/S01/Ocean.S01E01.mkv" };
  const second = { source: "Ocean.II.S01E03.mkv", target: "Ocean II/S01/Ocean.II.S01E03.mkv" };
  const third = { source: "Ocean.III.S01E04.mkv", target: "Ocean III/S01/Ocean.III.S01E04.mkv" };
  const mapped = [
    { ...first, target: "Ocean (2001–2026)/Ocean S01/The Ocean - S01E01 - Coast.mkv" },
    { ...second, target: "Ocean (2001–2026)/Ocean S02/Ocean II - S02E03 - Coral.mkv" },
    { ...third, target: "Ocean (2001–2026)/Ocean S03/Ocean III - S03E04 - Deep.mkv" },
  ];
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return { schemaVersion: 1, id: "collection", moves: [first, second, third] };
    if (command === "inspect_naming_plan") return [
      { source: first.source, episodeFromProvider: true, providerShow: { id: 1, title: "The Ocean", premiered: "2001-03-01" },
        filename: { title: "Ocean", season: "01", number: "01", episode_title: "Coast" } },
      { source: second.source, episodeFromProvider: true, providerShow: { id: 2, title: "Ocean II", premiered: "2017-03-01" },
        filename: { title: "Ocean II", season: "01", number: "03", episode_title: "Coral" } },
      { source: third.source, episodeFromProvider: true, providerShow: { id: 3, title: "Ocean III", premiered: "2026-03-01" },
        filename: { title: "Ocean III", season: "01", number: "04", episode_title: "Deep" } },
    ];
    if (command === "revise_naming_targets_batch") return { schemaVersion: 1, id: "mapped", moves: mapped };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: mapped[2].target });
  expect(screen.getByRole("cell", { name: mapped[1].target })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("inspect_naming_plan", { id: "collection", series: true });
  expect(invoke).toHaveBeenCalledWith("revise_naming_targets_batch", {
    id: "collection", archiveSeason: true, revisions: mapped,
  });
  expect(screen.queryByRole("group", { name: "Arşiv sezonu eşleştirme" })).toBeNull();
  expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
});

it("keeps the ordinary preview when a numbered title resolves to the wrong production", async () => {
  vi.stubEnv("MODE", "production");
  const source = "Ocean.II.S01E03.mkv";
  const target = "Ocean II/S01/Ocean.II.S01E03.mkv";
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return { schemaVersion: 1, id: "ambiguous", moves: [{ source, target }] };
    if (command === "inspect_naming_plan") return [{
      source, episodeFromProvider: true, providerShow: { id: 1, title: "Ocean", premiered: "2001-03-01" },
      filename: { title: "Ocean II", season: "01", number: "03", episode_title: "Wrong title" },
    }];
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: target });
  expect(invoke).not.toHaveBeenCalledWith("revise_naming_targets_batch", expect.anything());
});

it("uses the provider production type to replan a fresh documentary selection", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    const source = "Ocean.S01E01.mkv";
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "detect", moves: [{ source, target: "Ocean/S01/E01.mkv" }],
    };
    if (command === "lookup_archive_series_years" && !(args as { movie?: boolean })?.movie) return {
      matchedTitle: "Ocean", provider: "tvmaze", providerId: 1, classificationEvidence: "TVmaze: Belgesel", productionKind: "Belgesel", seriesFirstYear: "2001",
      seriesLastYear: "2001", seasonYears: { "1": ["2001", "2001"] },
    };
    if (command === "replan_naming_profile") return {
      schemaVersion: 1, id: "documentary", moves: [{ source, target: "Ocean (2001)/E01.mkv" }],
    };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: "Ocean (2001)/E01.mkv" });
  expect(invoke).toHaveBeenCalledWith("replan_naming_profile", {
    id: "detect", profile: expect.anything(), sourceProfiles: { "Ocean.S01E01.mkv": expect.objectContaining({
      kind: "Belgesel", folder: "Mini dizi / tek sezon / belgesel", includeSeasonFolder: false,
    }) },
  });
  const kind = within(screen.getByRole("group", { name: "Yapım türü" }));
  expect(screen.queryByRole("group", { name: "Yapım türü doğrulama" })).toBeNull();
  expect(kind.getByRole("button", { name: "Otomatik" }).getAttribute("aria-pressed")).toBe("true");
  expect(kind.getByRole("button", { name: "Belgesel" }).getAttribute("aria-pressed")).toBe("true");
});

it("restores series analysis after switching to Film and returning", async () => {
  vi.stubEnv("MODE", "production");
  const source = "Dizi.S01E02.mkv";
  let replans = 0;
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "before-switch", moves: [{ source, target: "Dizi/S01/E02.mkv" }],
    };
    if (command === "inspect_naming_plan") return [{
      source, filename: { title: "Dizi", season: "01", number: "02", episode_title: "Kıyı" },
      video: "hevc", dimensions: "1280 × 720", audio: "aac", probeStatus: "Dosyadan okundu",
    }];
    if (command === "replan_naming_profile") return {
      schemaVersion: 1, id: `change-${++replans}`, moves: [{ source, target: `Yeniden/E02-${replans}.mkv` }],
    };
    throw new Error(String(command));
  });
  render(<App />);
  // Explicit manual mode: pending automatic decisions now require their own confirmation.
  fireEvent.click(within(await screen.findByRole("group", { name: "Yapım türü" })).getByRole("button", { name: "Dizi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: "Dizi/S01/E02.mkv" });
  fireEvent.click(screen.getByRole("button", { name: "Bölüm ve teknik bilgileri bul" }));
  await screen.findByText("Dizi · S01E02 · Kıyı");
  const kind = within(screen.getByRole("group", { name: "Yapım türü" }));
  fireEvent.click(kind.getByRole("button", { name: "Film" }));
  await screen.findByRole("cell", { name: "Yeniden/E02-1.mkv" });
  expect(screen.queryByText("Dizi · S01E02 · Kıyı")).toBeNull();
  fireEvent.click(kind.getByRole("button", { name: "Dizi" }));
  await screen.findByRole("cell", { name: "Yeniden/E02-2.mkv" });
  expect(screen.getByText("Dizi · S01E02 · Kıyı")).toBeTruthy();
  expect(screen.getByText("1280 × 720 · hevc · aac")).toBeTruthy();
  expect(vi.mocked(invoke).mock.calls.filter(([command]) => command === "inspect_naming_plan")).toHaveLength(1);
});

it("accepts a film under the series tab and looks up its movie metadata", async () => {
  vi.stubEnv("MODE", "production");
  const source = "The.Family.Plan.2.2025.720p.WEBRip.mkv";
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "open_production_page") return undefined;
    if (command === "prepare_selected_batch") return {
      schemaVersion: 1, id: "film-plan", moves: [{ source, target: "The Family Plan 2/The.Family.Plan.2.mkv" }],
    };
    if (command === "lookup_archive_series_years" && !(args as { automatic?: boolean })?.automatic) return {
      productionKind: "Film", classificationEvidence: "TMDB: Film", provider: "tmdbMovie", providerId: 42, matchedTitle: "The Family Plan 2",
      seriesFirstYear: "2025", seriesLastYear: "2025", seasonYears: {}, detail: "Aksiyon · TMDB",
      overview: "Film açıklaması", productionCountries: ["US", "GB"],
    };
    if (command === "replan_naming_profile") return {
      schemaVersion: 1, id: "film-dated", moves: [{ source, target: "The Family Plan 2 (2025)/The.Family.Plan.2.mkv" }],
    };
    if (command === "revise_naming_targets_batch") return {
      schemaVersion: 1, id: "film-routed", moves: (args as { revisions: { source: string; target: string }[] }).revisions,
    };
    throw new Error(String(command));
  });
  render(<App />);
  expect((await screen.findByRole("button", { name: "Otomatik" })).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: "The Family Plan 2/The.Family.Plan.2.mkv" });
  expect(screen.getByRole("button", { name: /^Otomatik/ }).getAttribute("aria-pressed")).toBe("true");
  const countryToggle = screen.getByRole("checkbox", { name: "Yapım ülkesi" });
  fireEvent.click(countryToggle);
  await screen.findByRole("textbox", { name: "Ülke kodu" });
  expect(invoke).toHaveBeenCalledWith("lookup_archive_series_years", { id: "film-plan", automatic: true, movie: true, sourceFile: source });
  fireEvent.click(countryToggle);
  fireEvent.click(await screen.findByRole("button", { name: "Yapım Bilgisi Bul" }));
  expect(await screen.findByText("Film açıklaması")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "The Family Plan 2 · TMDB sayfasını aç" }));
  expect(invoke).toHaveBeenCalledWith("open_production_page", { site: "tmdbMovie", id: "42" });
  expect(await screen.findByRole("cell", { name: "The Family Plan 2 (2025)/The.Family.Plan.2.mkv" })).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("lookup_archive_series_years", { id: "film-plan", movie: true, sourceFile: source });
  const routing = screen.getByRole("checkbox", { name: "Yapım ülkesi" }) as HTMLInputElement;
  expect(routing.checked).toBe(false);
  fireEvent.click(routing);
  const category = await screen.findByRole("textbox", { name: "Ülke kodu" }) as HTMLInputElement;
  expect(category.value).toBe("US & UK");
  expect(await screen.findByRole("cell", { name: "US & UK/The Family Plan 2 (2025)/The.Family.Plan.2.mkv" })).toBeTruthy();
  fireEvent.change(category, { target: { value: "uk" } });
  fireEvent.blur(category);
  expect(await screen.findByRole("cell", { name: "UK/The Family Plan 2 (2025)/The.Family.Plan.2.mkv" })).toBeTruthy();
  fireEvent.click(routing);
  expect(await screen.findByRole("cell", { name: "The Family Plan 2 (2025)/The.Family.Plan.2.mkv" })).toBeTruthy();
});

it("plans distinct verified productions independently and guards an unresolved source", async () => {
  vi.stubEnv("MODE", "production");
  const a = "Chernobyl.2019.S01E01.mkv";
  const b = "Free.Solo.2018.mkv";
  const c = "Unknown.mkv";
  const sources = [a, b, c];
  const moves = sources.map(source => ({ source, target: `Draft/${source}` }));
  const result = (title: string, year: string, kind: string, movie: boolean) => ({
    matchedTitle: title, seriesFirstYear: year, seriesLastYear: year, productionKind: kind,
    provider: movie ? "tmdbMovie" : "tmdb", providerId: movie ? 2 : 1, classificationEvidence: `TMDB: ${kind}`,
    seasonYears: movie ? {} : { "1": [year, year] },
  });
  vi.mocked(invoke).mockImplementation(async (command, raw) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "prepare_selected_batch") return { schemaVersion: 1, id: "mixed-production", moves };
    if (command === "lookup_archive_series_years") {
      const args = raw as { sourceFile: string; movie?: boolean };
      if (args.sourceFile === a && !args.movie) return result("Chernobyl", "2019", "Mini Dizi", false);
      if (args.sourceFile === b && args.movie) return result("Free Solo", "2018", "Belgesel", true);
      return { matchedTitle: "", seriesFirstYear: "", seriesLastYear: "", seasonYears: {} };
    }
    if (command === "replan_naming_profile") return { schemaVersion: 1, id: "mixed-replanned", moves: [
      { source: a, target: `Mini/${a}` }, { source: b, target: `Documentary/${b}` }, moves[2],
    ] };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Dosya Seç" }));
  await screen.findByRole("cell", { name: `Mini/${a}` });
  const kind = within(screen.getByRole("group", { name: "Yapım türü" }));
  expect(kind.getByRole("button", { name: "Otomatik" }).getAttribute("aria-pressed")).toBe("true");
  expect(kind.getByRole("button", { name: "Mini Dizi" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.queryByText(/Sağlayıcı eşleşmesi/)).toBeNull();
  expect(screen.queryByRole("group", { name: "Yapım türü doğrulama" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: b }));
  expect(kind.getByRole("button", { name: "Belgesel" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("checkbox", { name: "Film klasörü" })).toBeTruthy();
  expect(screen.queryByRole("group", { name: "Yapım türü doğrulama" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: c }));
  expect(screen.queryByRole("group", { name: "Yapım türü doğrulama" })).toBeNull();
  fireEvent.click(kind.getByRole("button", { name: /Otomatik.*Türü doğrula/ }));
  const review = within(screen.getByRole("group", { name: "Yapım türü doğrulama" }));
  expect(review.getByText("Yapım türü belirsiz")).toBeTruthy();
  const choice = review.getByRole("combobox", { name: "Seçili yapımın türü" });
  expect((review.getByRole("button", { name: "Türü onayla" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(choice, { target: { value: "Film" } });
  expect((review.getByRole("button", { name: "Türü onayla" }) as HTMLButtonElement).disabled).toBe(false);
  expect(kind.getByRole("button", { name: "Film" }).getAttribute("aria-pressed")).toBe("false");
  expect(vi.mocked(invoke).mock.calls.filter(([command]) => command === "replan_naming_profile")).toHaveLength(1);
  expect(invoke).toHaveBeenCalledWith("replan_naming_profile", expect.objectContaining({ sourceProfiles: {
    [a]: expect.objectContaining({ kind: "Mini Dizi" }), [b]: expect.objectContaining({ kind: "Film" }),
  } }));
  const apply = screen.getByRole("button", { name: "Onayla ve uygula" }) as HTMLButtonElement;
  expect(apply.disabled).toBe(true);
  expect(invoke).not.toHaveBeenCalledWith("apply_development_batch", expect.anything());
  fireEvent.click(review.getByRole("button", { name: "Vazgeç" }));
  expect(screen.queryByRole("group", { name: "Yapım türü doğrulama" })).toBeNull();
  expect(apply.disabled).toBe(true);
  fireEvent.click(kind.getByRole("button", { name: "Film" }));
  const reopened = within(screen.getByRole("group", { name: "Yapım türü doğrulama" }));
  expect((reopened.getByRole("combobox") as HTMLSelectElement).value).toBe("Film");
  fireEvent.click(reopened.getByRole("button", { name: "Türü onayla" }));
  await screen.findByRole("button", { name: "Otomatik" });
  expect(kind.getByRole("button", { name: "Film" }).getAttribute("aria-pressed")).toBe("true");
  expect(kind.getByRole("button", { name: "Otomatik" }).getAttribute("aria-pressed")).toBe("true");
  expect(invoke).toHaveBeenCalledWith("replan_naming_profile", expect.objectContaining({ sourceProfiles: expect.objectContaining({
    [a]: expect.objectContaining({ kind: "Mini Dizi" }), [b]: expect.objectContaining({ kind: "Film" }), [c]: expect.objectContaining({ kind: "Film" }),
  }) }));
});
