import { expect, it } from "vitest";
import { displayArchiveSource } from "./archiveSourceDisplay";

it("hides a directly supplied RAR archive container folder", () => {
  expect(displayArchiveSource("RAR-2024-1/Only.Murders.in.the.Building.S06E01.mkv"))
    .toBe("Only.Murders.in.the.Building.S06E01.mkv");
});

it("hides a directly supplied ZIP archive container folder", () => {
  expect(displayArchiveSource("ZIP-2024/Show.S01E01.mkv"))
    .toBe("Show.S01E01.mkv");
});

it("preserves existing imported archive path handling", () => {
  expect(displayArchiveSource("D:/Media/IceriAktarilanlar/RAR-2024-1/01_Show/Show.S01E01.mkv"))
    .toBe("Show.S01E01.mkv");
});

it("normalizes Windows separators", () => {
  expect(displayArchiveSource("RAR-2024-1\\Show.S01E01.mkv"))
    .toBe("Show.S01E01.mkv");
});

it("strips Desktop, parent folders, and AppData/Local prefixes to show only the file name", () => {
  expect(displayArchiveSource("Desktop/dizi/American Horror Story S13 (2026)/Show.S01E01.mkv"))
    .toBe("Show.S01E01.mkv");
  expect(displayArchiveSource("AppData/Local/com.mediasist.desktop.next/IceriAktarilanlar/RAR-123-0/Show.S01E01.mkv"))
    .toBe("Show.S01E01.mkv");
});
