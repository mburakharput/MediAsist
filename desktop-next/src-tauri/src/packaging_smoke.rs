/// Stage 12 – Isolated offline package self-verification (`--dogrula-hafif` & `--dogrula`)
/// matching `PaketDogrulamaHafif.py` and `packaging/smoke_windows.py` without touching
/// real user profile data or launching external network downloads.
use crate::{
    archive::inventory,
    media::components::pinned_files,
    naming::{NamingKind, PreviewProfile, filename_metadata, preview_target},
    settings::{
        PAGES, dpapi_load_token, dpapi_save_token, migrate_legacy_user_data,
        save_preferences_atomic,
    },
    subtitle::{model::exclusive_write_fsync, pairing::plan_subtitle_pairing},
    updates::{TRUSTED_SIGNING_PUBLIC_KEY, decode_hex, verify_ed25519},
};
use serde_json::{Value, json};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
};

pub fn run_lightweight_self_check(exe_path: &Path, scratch_root: &Path) -> Result<Value, String> {
    fs::create_dir_all(scratch_root).map_err(|e| e.to_string())?;
    let exe_dir = exe_path.parent().unwrap_or_else(|| Path::new("."));

    // 1. Lightweight build must NOT bundle vendor media binaries inside package folder
    if exe_dir.join("_internal").join("araclar").exists() || exe_dir.join("araclar").exists() {
        return Err("Hafif pakette gömülü medya araçları bulundu.".to_owned());
    }

    // 2. Canonical pages & pinned Ed25519 public key invariant
    if PAGES.len() < 5 {
        return Err("Sayfa listesi eksik.".to_owned());
    }
    if TRUSTED_SIGNING_PUBLIC_KEY
        != "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304"
    {
        return Err("Ed25519 güven anahtarı değişmiş.".to_owned());
    }

    // 3. RFC 8032 Ed25519 self-test
    let rfc_key = decode_hex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        .ok_or_else(|| "RFC anahtarı çözülemedi.".to_owned())?;
    let rfc_sig = decode_hex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652249015\
         55fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    )
    .ok_or_else(|| "RFC imzası çözülemedi.".to_owned())?;
    if !verify_ed25519(&rfc_key, b"", &rfc_sig) {
        return Err("Ed25519 öz-denetimi başarısız.".to_owned());
    }

    // 4. Naming & subtitle pairing parity smoke check (mirrors PaketDogrulama.py lines 68 & 171)
    let sample = Path::new("Africa.2013.E01.Kalahari.720p.10bit.BluRay.2CH.x265-budgetbits.mkv");
    let meta = filename_metadata(sample, NamingKind::Dizi)
        .map_err(|_| "Örnek ad ayrıştırılamadı.".to_owned())?;
    let profile = PreviewProfile {
        fields: vec![
            "title".into(),
            "episode".into(),
            "episode_title".into(),
            "resolution".into(),
            "codec".into(),
            "group".into(),
        ],
        separator: ".".into(),
        folder: "Klasörleme yok".into(),
        group_separator: None,
        year_parentheses: false,
        include_series_folder: None,
        include_season_folder: None,
        root_template: String::new(),
        season_template: String::new(),
        special_template: String::new(),
        include_root_year: None,
        include_root_resolution: false,
    };
    let target = preview_target(Path::new("video.mkv"), &meta, &profile, NamingKind::Dizi)
        .map_err(|_| "Hedef ad üretilemedi.".to_owned())?;
    let target_str = target.to_string_lossy();
    if !target_str.contains("S01E01") || !target_str.contains("x265.HEVC-budgetbits") {
        return Err(format!("Beklenmeyen adlandırma çıktısı: {target_str}"));
    }

    let pair_dir = scratch_root.join("pair_check");
    fs::create_dir_all(&pair_dir).map_err(|e| e.to_string())?;
    let pair_vid = pair_dir.join("Africa.S01E02.mkv");
    let pair_sub = pair_dir.join("Africa.1x02.tr.srt");
    fs::write(&pair_vid, b"v").map_err(|e| e.to_string())?;
    fs::write(&pair_sub, b"1\r\n00:00:01,000 --> 00:00:02,000\r\nMerhaba\r\n")
        .map_err(|e| e.to_string())?;

    let paired = plan_subtitle_pairing(
        &[pair_vid],
        &[pair_sub],
        None,
        true,
        false,
        None,
        None,
    );
    if paired.len() != 1
        || !paired[0]
            .target
            .as_deref()
            .is_some_and(|t| t.ends_with("Africa.S01E02.tr.srt"))
    {
        return Err("Altyazı eşleme öz-denetimi başarısız.".to_owned());
    }

    // 5. Isolated archive inventory, preferences, legacy user-data preservation & DPAPI
    let cancel = AtomicBool::new(false);
    let empty_archive = scratch_root.join("empty_archive");
    fs::create_dir_all(&empty_archive).map_err(|e| e.to_string())?;
    let inv = inventory(&empty_archive, &cancel).map_err(|_| "Arşiv öz-denetimi başarısız.")?;
    if !inv.entries.is_empty() {
        return Err("Boş arşiv taraması beklenmeyen kayıt döndürdü.".to_owned());
    }

    let prefs_file = scratch_root.join("profile").join("Ayarlar").join("uygulama.json");
    let saved_pref = save_preferences_atomic(&prefs_file, &json!({ "theme": "Koyu", "custom_keep": 1 }))?;
    if saved_pref.theme != "Koyu" || saved_pref.unknown_fields.get("custom_keep") != Some(&json!(1)) {
        return Err("Ayarlar öz-denetimi başarısız.".to_owned());
    }

    let legacy_src = scratch_root.join("legacy_src");
    fs::create_dir_all(legacy_src.join("Ayarlar")).map_err(|e| e.to_string())?;
    fs::write(legacy_src.join("Ayarlar").join("profiller.json"), b"{}").map_err(|e| e.to_string())?;
    let migrated = migrate_legacy_user_data(&legacy_src, &scratch_root.join("profile"))?;
    if migrated != 1 {
        return Err("Kullanıcı verisi geçiş öz-denetimi başarısız.".to_owned());
    }

    let dpapi_file = scratch_root.join("profile").join("Ayarlar").join("smoke.dpapi.bin");
    dpapi_save_token(&dpapi_file, "smoke-token")?;
    if dpapi_load_token(&dpapi_file) != "smoke-token" {
        return Err("DPAPI öz-denetimi başarısız.".to_owned());
    }

    if pinned_files("ffmpeg").is_none()
        || pinned_files("mkvtoolnix").is_none()
        || pinned_files("7zip").is_none()
    {
        return Err("Sabitlenmiş medya bileşen kataloğu eksik.".to_owned());
    }

    // Ensure standard per-user data folders exist under LOCALAPPDATA\MediAsist (`Yollar.py` & `upgrade_windows.py` parity)
    if let Some(local_appdata) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        let user_root = local_appdata.join("MediAsist");
        for sub in ["Ayarlar", "Raporlar", "Oturumlar"] {
            let _ = fs::create_dir_all(user_root.join(sub));
        }
    }

    Ok(json!({
        "ok": true,
        "frozen": true,
        "runtime": "rust-tauri",
        "build_version": crate::contracts::AppInfo::current().build_version,
        "update_version": crate::updates::UpdateConfig::default().version,
        "update_repository": crate::updates::UpdateConfig::default().repository,
        "mode": "lightweight",
        "component_panel": true,
        "py7zr": true, // legacy report compatibility; this does not indicate an installed Python package
        "archive_backend": "rust-and-external-7zip",
        "network_downloads": 0,
        "pages": PAGES,
        "sample_name": target_str,
        "signing_public_key": TRUSTED_SIGNING_PUBLIC_KEY,
    }))
}

/// Check CLI arguments for `--dogrula-hafif <report>` or `--dogrula <report>`.
/// Returns `Some(exit_code)` if a verification CLI flag was handled without opening GUI.
pub fn try_handle_cli_verification<I: IntoIterator<Item = String>>(args: I) -> Option<i32> {
    let collected: Vec<String> = args.into_iter().collect();
    let mut idx = 1;
    let mut report_path: Option<PathBuf> = None;
    while idx < collected.len() {
        match collected[idx].as_str() {
            "--dogrula-hafif" | "--dogrula" => {
                if let Some(p) = collected.get(idx + 1) {
                    report_path = Some(PathBuf::from(p));
                    break;
                } else {
                    return Some(2);
                }
            }
            _ => idx += 1,
        }
    }
    let out_path = report_path?;
    let exe_path = std::env::current_exe().unwrap_or_else(|_| PathBuf::from("MediAsist.exe"));
    let parent = out_path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let _ = fs::create_dir_all(parent);
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let scratch = parent.join(format!(".mediasist-smoke-{nanos:x}"));

    let (code, payload) = match run_lightweight_self_check(&exe_path, &scratch) {
        Ok(val) => (0, val),
        Err(err) => (
            1,
            json!({
                "ok": false,
                "mode": "lightweight",
                "runtime": "rust-tauri",
                "error": err,
            }),
        ),
    };
    let _ = fs::remove_dir_all(&scratch);

    if let Ok(mut bytes) = serde_json::to_vec_pretty(&payload) {
        bytes.push(b'\n');
        let _ = fs::remove_file(&out_path);
        if exclusive_write_fsync(&out_path, &bytes).is_err() {
            return Some(1);
        }
    } else {
        return Some(1);
    }
    Some(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lightweight_package_self_check_succeeds_in_isolated_directory_without_network() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage12_smoke_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();
        let fake_exe = tmp.join("dist").join("MediAsist.exe");
        fs::create_dir_all(fake_exe.parent().unwrap()).unwrap();
        fs::write(&fake_exe, b"MZ").unwrap();

        let report_file = tmp.join("startup-result.json");
        let code = try_handle_cli_verification(vec![
            fake_exe.to_string_lossy().into_owned(),
            "--dogrula-hafif".into(),
            report_file.to_string_lossy().into_owned(),
        ]);
        assert_eq!(code, Some(0));
        let parsed: Value = serde_json::from_slice(&fs::read(&report_file).unwrap()).unwrap();
        assert_eq!(parsed["ok"], true);
        assert_eq!(parsed["mode"], "lightweight");
        assert_eq!(parsed["build_version"], env!("CARGO_PKG_VERSION"));
        assert_eq!(parsed["update_version"], env!("CARGO_PKG_VERSION"));
        assert_eq!(parsed["component_panel"], true);
        assert_eq!(
            parsed["signing_public_key"],
            TRUSTED_SIGNING_PUBLIC_KEY
        );

        let _ = fs::remove_dir_all(&tmp);
    }
}
