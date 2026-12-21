import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { invoke } from "@tauri-apps/api/core";
import appInfoFixture from "../contracts/v1/app_info.fixture.json";
import App from "./App";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn().mockResolvedValue(() => undefined) }));

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.clearAllMocks();
});

it("edits MKV track selection, language, title, default flag, embeds SRT, extracts track, and guards remux", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info":
        return appInfoFixture;
      case "analyze_release_mkv":
        return [
          {
            fileId: 1,
            name: "Ornek.S01E01.mkv",
            durationSeconds: 185,
            tracks: [
              { id: 0, kind: "video", codec: "HEVC", isDefault: true },
              { id: 1, kind: "audio", codec: "EAC3", language: "eng", name: "Original", isDefault: true, channels: 6 },
              { id: 2, kind: "audio", codec: "AAC", language: "jpn", isDefault: false, channels: 2 },
              { id: 3, kind: "subtitles", codec: "SubRip/SRT", language: "eng", isDefault: true },
            ],
            subtitlePlan: {
              kept: [{ id: 3, kind: "subtitles", codec: "SubRip/SRT", language: "eng", isDefault: true }],
              removed: [],
              unclear: [],
              defaultId: 3,
            },
          },
        ];
      case "select_release_mkv_embed_srt":
        return { fileName: "Ornek.S01E01.tr.srt", sha256: "abc123" };
      case "apply_release_mkv_remux":
        return {
          result: {
            target: "Ornek.S01E01.mkv",
            backup: ".Ornek.S01E01.mkv.aabbccddeeff.backup",
            verifiedSubtitles: 2,
            verifiedAudio: 1,
          },
          updatedTracks: [
            { id: 0, kind: "video", codec: "HEVC", isDefault: true },
            { id: 1, kind: "audio", codec: "EAC3", language: "tur", name: "Türkçe Dublaj", isDefault: true, channels: 6 },
            { id: 2, kind: "subtitles", codec: "SubRip/SRT", language: "eng", isDefault: false },
            { id: 3, kind: "subtitles", codec: "SubRip/SRT", language: "tur", isDefault: true },
          ],
        };
      case "extract_release_mkv_track":
        return { outputPath: "Ornek.S01E01.parca-3.srt", bytes: 420 };
      default:
        throw new Error(String(command));
    }
  });

  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya seç ve analiz et" }));
  expect(await screen.findByText("00:03:05")).toBeTruthy();
  const formats = () => Array.from(
    (screen.getByLabelText("Parça dışa aktarma biçimi") as HTMLSelectElement).options,
    (option) => option.value,
  );
  expect(formats()).toEqual(["MKV", "MP4", "AVI", "MPEG"]);
  fireEvent.click(screen.getByText("jpn"));
  expect(formats()).toContain("Opus");
  expect(screen.getByText(/Parça #2 · Biçim/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Video" }));
  expect(formats()).toContain("AVI");

  // Uncheck audio track #2 (jpn), select audio track #1, edit language & title
  fireEvent.click(screen.getByLabelText("Parça #2 koru"));
  fireEvent.click(screen.getAllByRole("button", { name: "Ses" })[0]);
  fireEvent.change(screen.getByLabelText("Parça dili"), { target: { value: "tur" } });
  fireEvent.change(screen.getByLabelText("Parça başlığı"), { target: { value: "Türkçe Dublaj" } });

  fireEvent.click(screen.getByRole("button", { name: "Aynı adlı SRT’yi ekle" }));
  expect(invoke).toHaveBeenCalledWith("select_release_mkv_embed_srt", { fileId: 1, sameName: true });
  expect(await screen.findByText(/Gömülecek harici SRT hazırlandı: Ornek\.S01E01\.tr\.srt/)).toBeTruthy();

  // Stage external SRT & apply guarded two-step remux
  fireEvent.click(screen.getByRole("button", { name: "Harici SRT göm" }));
  expect(await screen.findByText(/Gömülecek harici SRT hazırlandı: Ornek\.S01E01\.tr\.srt/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Paketle" }));
  expect(invoke).not.toHaveBeenCalledWith("apply_release_mkv_remux", expect.anything());
  fireEvent.click(await screen.findByRole("button", { name: "Onayla ve Remux başlat" }));
  expect(await screen.findByText(/Remux tamamlandı: Ornek\.S01E01\.mkv/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith(
    "apply_release_mkv_remux",
    expect.objectContaining({
      fileId: 1,
      confirmed: true,
      request: expect.objectContaining({
        audioKept: [1],
        embedStagedSrt: true,
        trackLanguages: expect.objectContaining({ 1: "tur" }),
        trackNames: expect.objectContaining({ 1: "Türkçe Dublaj" }),
      }),
    }),
  );

  // Extract subtitle track
  fireEvent.click(screen.getAllByRole("button", { name: "Altyazı" })[1]);
  expect(formats()).toEqual(["SRT", "ASS", "WebVTT", "Özgün altyazı"]);
  fireEvent.click(screen.getByRole("button", { name: "Parçayı dışa aktar" }));
  expect(await screen.findByText(/Parça dışa aktarıldı: Ornek\.S01E01\.parca-3\.srt/)).toBeTruthy();
});

it("keeps the remux actions side by side and exports marked tracks with independent formats and partial results", async () => {
  vi.stubEnv("MODE", "production");
  const tracks = [
    { id: 0, kind: "video", codec: "HEVC", isDefault: true },
    { id: 1, kind: "audio", codec: "AAC", language: "eng", isDefault: true },
    { id: 2, kind: "subtitles", codec: "SubRip/SRT", language: "tur", isDefault: true },
  ];
  let batchResult = {
    folder: "D:\\Ciktilar", completed: [1], errors: ["#2 Hedef dosya zaten mevcut; üzerine yazılmadı."], cancelled: false,
  };
  vi.mocked(invoke).mockImplementation(async command => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "analyze_release_mkv") return [
      { fileId: 1, name: "Bir.mkv", durationSeconds: 30, tracks },
      { fileId: 2, name: "Iki.mkv", durationSeconds: 30, tracks },
    ];
    if (command === "extract_release_mkv_tracks") return batchResult;
    if (command === "extract_release_mkv_track") return { outputPath: "D:\\Yeni\\Bir.parca-2.srt", bytes: 420 };
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya seç ve analiz et" }));
  const singleRemux = await screen.findByRole("button", { name: "Paketle" });
  const batchRemux = screen.getByRole("button", { name: /\(2\) (?:Tümünü|Seçiliyi) paketle/ });
  expect(singleRemux.parentElement).toBe(batchRemux.parentElement);
  expect(singleRemux.parentElement?.classList.contains("mkv-remux-btn-group")).toBe(true);
  fireEvent.click(screen.getByLabelText("Parça #1 dışa aktar"));
  fireEvent.click(screen.getByLabelText("Parça #2 dışa aktar"));
  fireEvent.change(screen.getByLabelText("Ses biçimi"), { target: { value: "FLAC" } });
  fireEvent.change(screen.getByLabelText("Altyazı biçimi"), { target: { value: "SRT" } });
  fireEvent.click(screen.getByRole("button", { name: "2 parçayı dışa aktar" }));
  expect(invoke).toHaveBeenCalledWith("extract_release_mkv_tracks", {
    fileId: 1, tracks: [{ trackId: 1, formatName: "FLAC" }, { trackId: 2, formatName: "SRT" }],
  });
  expect(await screen.findByText(/1\/2 parça kaydedildi.*Hedef dosya zaten mevcut/)).toBeTruthy();
  expect((screen.getByLabelText("Parça #1 dışa aktar") as HTMLInputElement).checked).toBe(false);
  expect((screen.getByLabelText("Parça #2 dışa aktar") as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Parçayı dışa aktar" }));
  expect(invoke).toHaveBeenCalledWith("extract_release_mkv_track", { fileId: 1, trackId: 2, formatName: "SRT" });
  expect(await screen.findByText(/Parça dışa aktarıldı:.*Yeni/)).toBeTruthy();
  expect((screen.getByLabelText("Parça #2 dışa aktar") as HTMLInputElement).checked).toBe(false);

  batchResult = { ...batchResult, errors: [], cancelled: true };
  fireEvent.click(screen.getByLabelText("Parça #1 dışa aktar"));
  fireEvent.click(screen.getByLabelText("Parça #2 dışa aktar"));
  fireEvent.click(screen.getByRole("button", { name: "2 parçayı dışa aktar" }));
  expect(await screen.findByText(/1\/2 parça kaydedildi.*İşlem iptal edildi/)).toBeTruthy();
  expect((screen.getByLabelText("Parça #1 dışa aktar") as HTMLInputElement).checked).toBe(false);
  expect((screen.getByLabelText("Parça #2 dışa aktar") as HTMLInputElement).checked).toBe(true);
});

it("displays live CPU/RAM metrics, cancels backend jobs, and handles recovery restore and post-move conflicts", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info":
        return appInfoFixture;
      case "get_release_operations_snapshot":
        return {
          entries: [
            {
              id: "op-1001",
              title: "MKV Remux · Bolum.mkv",
              state: "active",
              detail: "Parça düzenleme yürütülüyor…",
              updatedAt: "21:15:00",
            },
          ],
          activeCount: 1,
          doneCount: 0,
          failedCount: 0,
          cancelledCount: 0,
          metrics: {
            systemCpuPercent: 18.4,
            processCpuPercent: 2.1,
            processRamMb: 44.6,
            systemUsedRamMb: 8192,
            systemTotalRamMb: 16384,
            systemMemoryLoadPercent: 50,
          },
        };
      case "cancel_release_operation":
        return true;
      case "scan_release_recovery_folder":
        return {
          folder: "C:\\Arsiv",
          remnants: [
            {
              file: "C:\\Arsiv\\.Bolum.mkv.aabbccddeeff.backup",
              kind: "backup",
              token: "aabbccddeeff",
              original: "C:\\Arsiv\\Bolum.mkv",
              size: 1048576,
              status: "ORIJINAL EKSIK - KURTARMA ADAYI (ONAY GEREKLI)",
              mkv_durumu: "YAPI_OKUNDU",
              video_izi: 1,
              ses_izi: 1,
              altyazi_izi: 2,
              aciklama: "mkvmerge izleri okudu",
            },
          ],
          journals: [
            {
              id: "100-200-1",
              kind: "rename",
              source: "Eski.mkv",
              target: "Yeni.mkv",
              status: "committed",
              canUndo: true,
            },
          ],
        };
      case "preview_release_backup_restore":
        return {
          backup: "C:\\Arsiv\\.Bolum.mkv.aabbccddeeff.backup",
          destination: "C:\\Arsiv\\Bolum.mkv",
          size: 1048576,
          mtimeNs: 123456,
          tracks: [1, 1, 2],
          sha256: "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
          detail: "ok",
        };
      case "apply_release_backup_restore":
        return "Bolum.mkv";
      case "undo_release_recovery_journal":
        throw { code: "conflict", message: "Taşınan dosya sonradan değişmiş veya eski ad dolu; güvenli geri alma reddedildi." };
      default:
        throw new Error(String(command));
    }
  });

  render(<App />);

  // 1. Operation Center live CPU/RAM metrics & cancellation
  fireEvent.click(screen.getByRole("button", { name: "İşlem Merkezi" }));
  const telemetry = await screen.findByTestId("live-system-metrics");
  expect(telemetry.textContent).toContain("%18.4");
  expect(telemetry.textContent).toContain("44.6 MB");
  expect(telemetry.textContent).toContain("8192 / 16384 MB");
  fireEvent.click(screen.getByRole("button", { name: "Durdur" }));
  expect(invoke).toHaveBeenCalledWith("cancel_release_operation", { taskId: "op-1001" });

  // 2. Recovery Center backup restore & post-move journal conflict
  fireEvent.click(screen.getByRole("button", { name: "Kurtarma Merkezi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Klasör seç ve tara" }));
  fireEvent.click(await screen.findByRole("button", { name: "Önizle ve geri yükle" }));
  fireEvent.click(await screen.findByRole("button", { name: "Onayla ve geri yükle (.backup korunur)" }));
  expect(invoke).toHaveBeenCalledWith("apply_release_backup_restore", expect.objectContaining({ confirmed: true }));

  fireEvent.click(screen.getByRole("button", { name: "İşlem Günlükleri ve Geri Alma" }));
  const query = screen.getByLabelText("İşlem geçmişinde ara");
  fireEvent.change(query, { target: { value: "olmayan" } });
  expect(screen.getByText("Aramayla eşleşen işlem bulunamadı.")).toBeTruthy();
  fireEvent.change(query, { target: { value: "yeni.mkv" } });
  fireEvent.click(await screen.findByRole("button", { name: "Güvenli geri al" }));
  expect(
    await screen.findByText("Taşınan dosya sonradan değişmiş veya eski ad dolu; güvenli geri alma reddedildi."),
  ).toBeTruthy();
});

it("can switch to the operation center while MKV analysis runs and cancel the job", async () => {
  vi.stubEnv("MODE", "production");
  let rejectAnalysis: (reason: unknown) => void = () => {};
  let running = false;
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "get_app_info") return appInfoFixture;
    if (command === "analyze_release_mkv") {
      running = true;
      return new Promise((_, reject) => { rejectAnalysis = reject; });
    }
    if (command === "get_release_operations_snapshot") return {
      entries: [{ id: "op-2000", title: "MKV dosya analizi", state: running ? "active" : "cancelled",
        detail: "1/2 · Ornek.mkv", updatedAt: "15:18:00" }],
      activeCount: running ? 1 : 0, doneCount: 0, failedCount: 0, cancelledCount: running ? 0 : 1,
    };
    if (command === "cancel_release_operation") {
      running = false;
      rejectAnalysis({ code: "cancelled" });
      return true;
    }
    throw new Error(String(command));
  });
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Dosya seç ve analiz et" }));
  fireEvent.click(screen.getByRole("button", { name: "İşlem Merkezi" }));
  expect(await screen.findByText(/Ornek\.mkv \(15:18:00\)/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Durdur" }));
  expect(invoke).toHaveBeenCalledWith("cancel_release_operation", { taskId: "op-2000" });
  fireEvent.click(screen.getByRole("button", { name: "MKV Merkezi" }));
  expect(await screen.findByText("İşlem iptal edildi; kaynak dosya korundu.")).toBeTruthy();
});
