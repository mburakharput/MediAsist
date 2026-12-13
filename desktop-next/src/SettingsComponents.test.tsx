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

it("routes --bilesen-kurulum startup flag to Components and separates managed vs system scans and approval guard", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command, args) => {
    switch (command) {
      case "get_app_info":
        return appInfoFixture;
      case "load_release_preferences":
        return { theme: "Koyu", fontSize: "Normal", startPage: "İsimlendirme" };
      case "get_release_trust_info":
        return {
          trustedSigningPublicKey: "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304",
          repository: "mburakharput/uygulama-guncellemeleri",
          baseVersion: "2026.10.28.2",
          openComponentsOnStartup: true,
        };
      case "scan_release_components": {
        const inc = (args as { includeSystem: boolean }).includeSystem;
        return {
          schemaVersion: 1,
          allCompatible: inc,
          groups: [
            { group: "ffmpeg", status: inc ? "compatible" : "missing", tools: [{ name: "ffmpeg.exe", present: inc, origin: "System" }] },
            { group: "mkvtoolnix", status: inc ? "compatible" : "missing", tools: [{ name: "mkvmerge.exe", present: inc, origin: "System" }] },
            { group: "7zip", status: inc ? "compatible" : "missing", tools: [{ name: "7z.exe", present: inc, origin: "System" }] },
          ],
        };
      }
      case "install_release_component_zip":
        return {
          component: "ffmpeg",
          status: "installed",
          version: "9.0.2",
          directory: "C:\\Users\\Test\\AppData\\Local\\MediAsist\\components\\ffmpeg",
        };
      default:
        throw new Error(String(command));
    }
  });

  render(<App />);
  expect(await screen.findByRole("heading", { name: "Bileşenler" })).toBeTruthy();

  fireEvent.click(await screen.findByRole("button", { name: "Yönetilen bileşenleri tara" }));
  expect(await screen.findByText(/yönetilen bileşen klasörü/i)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("scan_release_components", { includeSystem: false });

  fireEvent.click(screen.getByRole("button", { name: "Sistem araçlarını da denetle" }));
  expect(await screen.findByText(/Tüm medya bileşenleri \(FFmpeg, MKVToolNix, 7-Zip\) uyumlu ve hazır/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("scan_release_components", { includeSystem: true });

  const installBtn = screen.getByRole("button", { name: /ZIP seç ve kur/ });
  expect((installBtn as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("SHA-256 doğrulamalı bileşen kurulumunu onaylıyorum"));
  expect((installBtn as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(installBtn);
  expect(await screen.findByText(/ffmpeg \(9\.0\.2\) doğrulanarak kuruldu/)).toBeTruthy();
});

it("displays the pinned Ed25519 key in release Settings and checks signed online updates", async () => {
  vi.stubEnv("MODE", "production");
  vi.mocked(invoke).mockImplementation(async (command) => {
    switch (command) {
      case "get_app_info":
        return appInfoFixture;
      case "load_release_preferences":
        return { theme: "Koyu", fontSize: "Normal", startPage: "İsimlendirme" };
      case "get_release_trust_info":
        return {
          trustedSigningPublicKey: "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304",
          repository: "mburakharput/uygulama-guncellemeleri",
          baseVersion: "2026.10.28.2",
          openComponentsOnStartup: false,
        };
      case "load_release_service_keys":
        return { tmdb: "missing", omdb: "stored" };
      case "check_release_online_updates":
        return {
          status: "Yeni imzalı sürüm doğrulandı: 2026.12.2.1",
          currentVersion: "2026.10.28.2",
          latestVersion: "2026.12.2.1",
          verifiedInstaller: {
            version: "2026.12.2.1",
            tag: "MediAsist-v2026.12.2.1",
            name: "MediAsist-2026.12.2.1-Setup-x64.exe",
            url: "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/MediAsist-v2026.12.2.1/MediAsist-2026.12.2.1-Setup-x64.exe",
            size: 4500000,
            sha256: "11223344556677889900aabbccddeeff11223344556677889900aabbccddeeff",
          },
        };
      case "download_release_installer":
        return "C:\\Downloads\\MediAsist-Setup.exe";
      default:
        throw new Error(String(command));
    }
  });

  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Ayarlar" }));
  expect(screen.queryByText(/Arşivde EU klasörüne girecek ülkeler/)).toBeNull();
  expect(screen.getByRole("heading", { name: "Görünüm ve Açılış" })).toBeTruthy();
  fireEvent.click(await screen.findByText(/İmzalı Güncelleme ve Ed25519 Güven Zinciri/));
  expect((await screen.findByTestId("release-pinned-ed25519")).textContent).toBe(
    "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304",
  );
  fireEvent.click(screen.getByRole("button", { name: "Çevrimiçi imzalı güncellemeleri denetle" }));
  expect(await screen.findByText("Yeni imzalı sürüm doğrulandı: 2026.12.2.1")).toBeTruthy();
  expect(screen.getByText("MediAsist-2026.12.2.1-Setup-x64.exe")).toBeTruthy();
  expect(invoke).not.toHaveBeenCalledWith("download_release_installer", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "Kurulum paketini indir" }));
  expect(await screen.findByText(/Doğrulanmış kurulum kaydedildi:/)).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("download_release_installer", {
    expectedVersion: "2026.12.2.1",
    expectedSha256: "11223344556677889900aabbccddeeff11223344556677889900aabbccddeeff",
  });
});
