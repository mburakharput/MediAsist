"""Reconstruct the exact reviewed helper files from official vendor archives."""
import ast
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import tempfile
import urllib.request
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
VENDORS = {
    "ffmpeg": ("https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.0.2-full_build.7z", "f0e46253c70dfe902bac915dfb4224f0cf1b7c6eeab9da2ccc9a5581f9a71b13"),
    "mkvtoolnix": ("https://mkvtoolnix.download/windows/releases/103.0/mkvtoolnix-64-bit-103.0.7z", "01d76dbfdbd5615d9e02f69b0710d1429a902d47a98c8eee33bd884c4fcb3cbf"),
    "7zip": ("https://downloads.sourceforge.net/project/sevenzip/7-Zip/26.04/7z2604-x64.exe", "d54bf805f9f3704d1e8db2fa3498ae7ef2df0312b40b558e7c71c734430a665d"),
}
MAX_BYTES = 512 * 1024 * 1024

def digest(data):
    return hashlib.sha256(data).hexdigest()

def approved_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and (host in {"www.gyan.dev", "mkvtoolnix.download", "downloads.sourceforge.net"}
                 or host.endswith(".dl.sourceforge.net")))

class VendorRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not approved_url(newurl):
            raise ValueError("Unapproved vendor redirect host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def download(url, expected, target):
    if not approved_url(url):
        raise ValueError("Unapproved vendor URL")
    opener = urllib.request.build_opener(VendorRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "MediAsist-CI-helper-verification"})
    total = 0
    value = hashlib.sha256()
    with opener.open(request, timeout=120) as reply, target.open("wb") as output:
        while block := reply.read(1024 * 1024):
            total += len(block)
            if total > MAX_BYTES:
                raise ValueError("Vendor archive exceeds size limit")
            value.update(block)
            output.write(block)
    if value.hexdigest() != expected:
        raise ValueError("Vendor archive checksum mismatch")
    return total

def entries(seven, archive):
    result = subprocess.run([seven, "l", "-slt", str(archive)], check=True, capture_output=True, text=True, encoding="utf8", errors="replace")
    payload = result.stdout.split("----------", 1)[-1]
    return [line[7:].replace("\\", "/") for line in payload.splitlines() if line.startswith("Path = ")]

def select_entry(names, vendor, relative):
    suffix = relative.split("/", 1)[1]
    if vendor == "ffmpeg" and suffix.endswith(".exe"):
        suffix = "bin/" + suffix
    elif vendor == "mkvtoolnix" and suffix in {"COPYING.txt", "README.txt"}:
        suffix = "doc/" + suffix
    elif vendor == "mkvtoolnix" and suffix.startswith("licenses/"):
        suffix = "doc/" + suffix
    matches = [name for name in names if name.lower() == suffix.lower() or name.lower().endswith("/" + suffix.lower())]
    if len(matches) != 1:
        raise ValueError("Pinned vendor member missing or ambiguous: " + relative)
    selected = matches[0]
    if selected.startswith("/") or ".." in selected.split("/") or ":" in selected:
        raise ValueError("Unsafe vendor member path")
    return selected

def extract_verified(seven, archive, member, expected, target):
    # Stream exactly one listed member; never unpack arbitrary archive paths.
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen([seven, "e", "-so", str(archive), member], stdout=subprocess.PIPE, stderr=errors)
        total = 0
        value = hashlib.sha256()
        try:
            with target.open("wb") as output:
                while block := process.stdout.read(1024 * 1024):
                    total += len(block)
                    if total > MAX_BYTES:
                        raise ValueError("Vendor member exceeds size limit")
                    value.update(block)
                    output.write(block)
            if process.wait(timeout=60) != 0:
                raise ValueError("Vendor extraction failed")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()
    if value.hexdigest() != expected:
        raise ValueError("Pinned helper checksum mismatch: " + target.name)

def matching_text(text, expected):
    plain = text.replace("\r\n", "\n")
    for candidate in (plain, plain.replace("\n", "\r\n")):
        data = candidate.encode("utf8")
        if digest(data) == expected:
            return data
    raise ValueError("Generated helper metadata differs from pinned manifest")

def main():
    from ci_environment import require_disposable_windows
    require_disposable_windows()
    config = json.loads((ROOT / "build-dependency.json").read_text())
    destination = ROOT / config["destination"]
    if not destination.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("Unsafe helper destination")
    for relative in config["files"]:
        if "\\" in relative or not (destination / relative).resolve().is_relative_to(destination.resolve()):
            raise ValueError("Unsafe helper manifest path")
    seven = shutil.which("7z") or shutil.which("7z.exe")
    if not seven:
        candidate = Path(os.environ.get("ProgramFiles", "")) / "7-Zip/7z.exe"
        if candidate.is_file():
            seven = str(candidate)
    if not seven:
        raise RuntimeError("The hosted runner's preinstalled 7-Zip is required")
    cache = ROOT / ".ci-vendor-cache"
    cache.mkdir(exist_ok=True)
    report = {}
    with tempfile.TemporaryDirectory(prefix="verified-helpers-", dir=cache) as temp:
        stage = Path(temp)
        for vendor, (url, archive_hash) in VENDORS.items():
            archive = stage / (vendor + ".archive")
            size = download(url, archive_hash, archive)
            names = entries(seven, archive)
            report[vendor] = {"url": url, "sha256": archive_hash, "bytes": size}
            for relative, expected in config["files"].items():
                if not relative.startswith(vendor + "/"):
                    continue
                target = stage / "files" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                extract_verified(seven, archive, select_entry(names, vendor, relative), expected, target)
                print("Verified helper:", relative, flush=True)
        # Reuse the exact notices literal already reviewed in the repository.
        tree = ast.parse((ROOT / "paketleme/AraclariHazirla.py").read_text(encoding="utf8"))
        literals = [call.args[0].value for call in ast.walk(tree) if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "write_text" and call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str) and "MediaSist ile" in call.args[0].value]
        if len(literals) != 1:
            raise ValueError("Reviewed notices literal is missing or ambiguous")
        (stage / "files/KAYNAKLAR.txt").write_bytes(matching_text(literals[0], config["files"]["KAYNAKLAR.txt"]))
        relative_names = [name for name in config["files"] if name != "bilesenler.json"]
        candidates = (sorted(relative_names), sorted(relative_names, key=str.casefold), sorted(relative_names, key=PureWindowsPath))
        metadata = None
        for names in candidates:
            values = {name: digest((stage / "files" / name).read_bytes()) for name in names}
            text = json.dumps(dict(schema=1, files=values), ensure_ascii=False, indent=2) + "\n"
            try:
                metadata = matching_text(text, config["files"]["bilesenler.json"])
                break
            except ValueError:
                pass
        if metadata is None:
            raise ValueError("Reconstructed component manifest does not match pinned metadata")
        (stage / "files/bilesenler.json").write_bytes(metadata)
        for relative, expected in config["files"].items():
            candidate = stage / "files" / relative
            if digest(candidate.read_bytes()) != expected:
                raise ValueError("Incomplete verified helper set")
        # Publish to the build tree only after the entire set has passed.
        for relative in config["files"]:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / "files" / relative, target)
    output = ROOT / "ci-diagnostics"
    output.mkdir(exist_ok=True)
    (output / "vendor-tools.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print("Every pinned helper and notice is verified.", flush=True)

if __name__ == "__main__":
    main()

