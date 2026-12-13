use crate::{commands, file_safety::tests::TestDirectory};
use std::{
    borrow::Cow,
    collections::BTreeMap,
    fs,
    path::Path,
    sync::{Arc, atomic::{AtomicBool, Ordering}, mpsc},
    time::Duration,
};
use tauri::{
    AppHandle, Assets, State, WebviewUrl, WebviewWindowBuilder, Wry,
    test::mock_context,
    utils::assets::{AssetKey, AssetsIter, CspHash},
    webview::PageLoadEvent,
};

struct SmokeAssets(BTreeMap<String, Vec<u8>>);

impl Assets<Wry> for SmokeAssets {
    fn get(&self, key: &AssetKey) -> Option<Cow<'_, [u8]>> {
        self.0.get(key.as_ref()).map(|bytes| Cow::Borrowed(bytes.as_slice()))
    }

    fn iter(&self) -> Box<AssetsIter<'_>> {
        Box::new(self.0.iter().map(|(key, bytes)| {
            (Cow::Borrowed(key.as_str()), Cow::Borrowed(bytes.as_slice()))
        }))
    }

    fn csp_hashes(&self, _: &AssetKey) -> Box<dyn Iterator<Item = CspHash<'_>> + '_> {
        Box::new(std::iter::empty())
    }
}

struct SmokeState {
    passed: Arc<AtomicBool>,
    finished: mpsc::Sender<()>,
}

#[tauri::command]
fn report_webview_smoke(app: AppHandle, state: State<'_, SmokeState>, passed: bool, checkpoint: String) {
    if !passed {
        eprintln!("WebView2 workflow failed at {checkpoint}");
    }
    state.passed.store(passed, Ordering::Relaxed);
    let _ = state.finished.send(());
    app.exit(i32::from(!passed));
}

#[test]
#[ignore = "requires installed WebView2, an interactive Windows session, and development Vite assets"]
fn live_webview_loads_frontend_and_invokes_naming() {
    use commands::{archive, naming::transfer, providers};

    let dist = Path::new(env!("CARGO_MANIFEST_DIR")).join("target/live-webview-dist");
    let mut assets = BTreeMap::new();
    assets.insert("/index.html".into(), fs::read(dist.join("index.html")).expect("build Vite first"));
    for asset in fs::read_dir(dist.join("assets")).expect("read compiled assets") {
        let asset = asset.expect("read asset entry");
        if asset.file_type().expect("read asset type").is_file() {
            assets.insert(
                format!("/assets/{}", asset.file_name().to_string_lossy()),
                fs::read(asset.path()).expect("read compiled asset"),
            );
        }
    }
    let temporary = TestDirectory::new();
    let source_root = temporary.0.join("source");
    let target_root = temporary.0.join("target");
    let settings = temporary.0.join("settings");
    fs::create_dir(&source_root).unwrap();
    fs::create_dir(&target_root).unwrap();
    fs::create_dir(&settings).unwrap();
    let source = source_root.join("Film.2024.mkv");
    fs::write(&source, b"synthetic media").unwrap();
    fs::write(source_root.join("Dizi.2024.S01E01.mkv"), b"episode").unwrap();
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
        .unwrap().as_secs_f64();
    fs::write(settings.join("arsiv_analiz.json"), serde_json::json!({
        "version": 1,
        "records": {"development|Dizi|2024|Dizi": {
            "lookup_version": 2, "tvmaze_at": now,
            "tvmaze": {"match_status":"Eşleşti","show_id":9,"matched_title":"Dizi","episodes":[
                {"season":1,"number":1,"airdate":"2024-01-01"},
                {"season":1,"number":2,"airdate":"2024-01-02"}
            ]}
        }}
    }).to_string()).unwrap();
    let passed = Arc::new(AtomicBool::new(false));
    let (finished, watchdog) = mpsc::channel();
    let mut context = mock_context(SmokeAssets(assets));
    context.config_mut().identifier = "dev.mediasist.webviewsmoke".into();
    context.config_mut().app.with_global_tauri = true;
    let app = tauri::Builder::<Wry>::default()
        .any_thread()
        .manage(SmokeState { passed: passed.clone(), finished: finished.clone() })
        .manage(archive::DevelopmentArchive(Some(source_root.clone())))
        .manage(providers::DevelopmentProviders { settings: Some(settings), omdb_key: None })
        .manage(transfer::DevelopmentTransfer::new(Some((source_root, target_root.clone()))))
        .invoke_handler(tauri::generate_handler![
            commands::get_app_info, commands::naming::preview_development_name, report_webview_smoke,
            archive::scan_development_archive,
            providers::lookup_development_archive,
            transfer::prepare_development_transfer,
            transfer::apply_development_transfer,
            transfer::undo_development_transfer,
        ])
        .build(context)
        .expect("initialize real Tauri runtime");
    let _window = WebviewWindowBuilder::new(&app, "main", WebviewUrl::App("index.html".into()))
        .visible(false)
        .data_directory(temporary.0.join("webview"))
        .on_page_load(|window, event| {
            if event.event() != PageLoadEvent::Finished {
                return;
            }
            eprintln!("WebView2 finished navigation to {}", event.url());
            window.eval(r##"
            (async () => {
              const invoke = window.__TAURI_INTERNALS__?.invoke;
              if (!invoke) return;
              let checkpoint = "app startup";
              const find = (label) => [...document.querySelectorAll("button")]
                .find((button) => button.textContent.trim() === label && !button.disabled);
              const wait = async (condition) => {
                for (let attempt = 0; attempt < 40; attempt++) {
                  const value = condition();
                  if (value) return value;
                  await new Promise(resolve => setTimeout(resolve, 75));
                }
                throw new Error("condition not met");
              };
              const text = (expected) => document.body.innerText.includes(expected);
              const setInput = (input, value) => {
                Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, value);
                input.dispatchEvent(new Event("input", { bubbles: true }));
              };
              try {
                await wait(() => text("BAĞLI"));
                checkpoint = "archive inventory";
                (await wait(() => find("Arşivi tara"))).click();
                await wait(() => text("2 dosya · 22 bayt"));
                checkpoint = "cached episode coverage";
                const provider = document.querySelector("#provider-preview-title").parentElement;
                const [title, year] = provider.querySelectorAll("input");
                (await wait(() => find("Dizi · 2024"))).click();
                await wait(() => title.value === "Dizi" && year.value === "2024");
                (await wait(() => find("Arşiv bilgilerini ara"))).click();
                await wait(() => text("1 eksik bölüm · S01E02"));
                checkpoint = "naming form";
                const naming = document.querySelector("#naming-preview-title").parentElement;
                const input = naming.querySelector("input");
                setInput(input, "Film.2024.mkv");
                const profile = naming.querySelector("select");
                profile.value = "movie";
                profile.dispatchEvent(new Event("change", { bubbles: true }));
                find("Hedef adı göster").click();
                await wait(() => text("Film.(2024).mkv"));
                checkpoint = "two-root transfer plan";
                (await wait(() => find("İkinci klasöre taşıma planı"))).click();
                await wait(() => text("Film.2024.mkv → Film.(2024).mkv"));
                checkpoint = "apply verified transfer";
                (await wait(() => find("Taşımayı uygula"))).click();
                await wait(() => text("Dosya taşındı · Film.(2024).mkv"));
                checkpoint = "undo verified transfer";
                (await wait(() => find("Son taşımayı geri al"))).click();
                await wait(() => text("Dosya geri taşındı · Film.2024.mkv"));
                await invoke("report_webview_smoke", { passed: true, checkpoint });
              } catch (_) {
                await invoke("report_webview_smoke", { passed: false, checkpoint });
              }
            })();
            "##).expect("start live IPC smoke script");
        })
        .build()
        .expect("create real WebView2 window");
    let handle = app.handle().clone();
    let worker = std::thread::spawn(move || {
        if watchdog.recv_timeout(Duration::from_secs(25)).is_err() {
            eprintln!("WebView2 smoke watchdog expired before the IPC result arrived");
            handle.exit(1);
        }
    });
    let code = app.run_return(|_, _| {});
    let _ = finished.send(());
    worker.join().unwrap();
    assert_eq!(code, 0, "live WebView2 smoke test did not finish successfully");
    assert!(passed.load(Ordering::Relaxed), "WebView2 did not verify frontend and IPC");
    assert_eq!(fs::read(source).unwrap(), b"synthetic media");
    assert!(!target_root.join("Film.(2024).mkv").exists());
}

struct GeometrySmokeState {
    passed: Arc<AtomicBool>,
    report_json: Arc<std::sync::Mutex<String>>,
    finished: mpsc::Sender<()>,
}

#[tauri::command]
fn resize_smoke_window(window: tauri::WebviewWindow, width: f64, height: f64) -> Result<(), String> {
    window
        .set_size(tauri::Size::Logical(tauri::LogicalSize::new(width, height)))
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn report_geometry_smoke(
    app: AppHandle,
    state: State<'_, GeometrySmokeState>,
    passed: bool,
    report: String,
) {
    if !passed {
        eprintln!("Stage 11 WebView2 geometry test failed: {report}");
    }
    *state.report_json.lock().unwrap() = report;
    state.passed.store(passed, Ordering::Relaxed);
    let _ = state.finished.send(());
    app.exit(i32::from(!passed));
}

#[test]
#[ignore = "requires installed WebView2, an interactive Windows session, and development Vite assets"]
fn live_webview_verifies_stage11_geometry_themes_and_10k_virtual_table() {
    let dist = Path::new(env!("CARGO_MANIFEST_DIR")).join("target/live-webview-dist");
    let mut assets = BTreeMap::new();
    assets.insert(
        "/index.html".into(),
        fs::read(dist.join("index.html")).expect("build Vite first"),
    );
    for asset in fs::read_dir(dist.join("assets")).expect("read compiled assets") {
        let asset = asset.expect("read asset entry");
        if asset.file_type().expect("read asset type").is_file() {
            assets.insert(
                format!("/assets/{}", asset.file_name().to_string_lossy()),
                fs::read(asset.path()).expect("read compiled asset"),
            );
        }
    }

    let temporary = TestDirectory::new();
    let passed = Arc::new(AtomicBool::new(false));
    let report_json = Arc::new(std::sync::Mutex::new(String::new()));
    let (finished, watchdog) = mpsc::channel();
    let mut context = mock_context(SmokeAssets(assets));
    context.config_mut().identifier = "dev.mediasist.stage11geometry".into();
    context.config_mut().app.with_global_tauri = true;

    let app = tauri::Builder::<Wry>::default()
        .any_thread()
        .manage(GeometrySmokeState {
            passed: passed.clone(),
            report_json: report_json.clone(),
            finished: finished.clone(),
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_app_info,
            resize_smoke_window,
            report_geometry_smoke,
        ])
        .build(context)
        .expect("initialize real Tauri runtime for Stage 11");

    let _window = WebviewWindowBuilder::new(&app, "main", WebviewUrl::App("index.html".into()))
        .visible(false)
        .inner_size(1180.0, 760.0)
        .data_directory(temporary.0.join("webview_geom"))
        .on_page_load(|window, event| {
            if event.event() != PageLoadEvent::Finished {
                return;
            }
            window
                .eval(
                    r##"
            (async () => {
              const invoke = window.__TAURI_INTERNALS__?.invoke;
              if (!invoke) return;
              const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
              const wait = async (cond) => {
                for (let i = 0; i < 40; i++) {
                  const v = cond();
                  if (v) return v;
                  await sleep(60);
                }
                throw new Error("timeout waiting for condition");
              };
              const findBtn = (label) => [...document.querySelectorAll("button")]
                .find((b) => b.textContent.trim() === label && !b.disabled);

              try {
                await wait(() => document.body.innerText.includes("BAĞLI"));
                const shell = document.querySelector('[data-testid="desktop-shell"]');
                const darkBg = getComputedStyle(shell).backgroundColor;

                // Switch to Açık theme and verify computed style changed under strict CSP
                findBtn("Tema: Koyu").click();
                await sleep(30);
                const lightBg = getComputedStyle(shell).backgroundColor;
                if (darkBg === lightBg) {
                  throw new Error("Theme CSS did not change background: " + darkBg);
                }

                const sizes = [
                  [680, 480],
                  [853, 533],
                  [960, 620],
                  [1024, 720],
                  [1180, 760],
                  [1280, 800],
                  [1360, 860],
                  [1920, 1080],
                ];
                const pages = [
                  "İsimlendirme",
                  "Arşiv Düzenleyici",
                  "Altyazı Stüdyosu",
                  "MKV Merkezi",
                  "İşlem Merkezi",
                  "Kurtarma Merkezi",
                  "Ayarlar",
                ];
                const scales = ["Küçük", "Normal", "Büyük"];
                const scaleSelect = document.querySelector('select[aria-label="Hızlı yazı boyutu"]');
                let checkedCombinations = 0;

                for (const [w, h] of sizes) {
                  await invoke("resize_smoke_window", { width: w, height: h });
                  await sleep(40);
                  for (const themeLabel of ["Açık", "Koyu"]) {
                    if (shell.getAttribute("data-theme") !== themeLabel) {
                      document.querySelector('button[aria-label="Temayı değiştir"]').click();
                      await sleep(15);
                    }
                    for (const sc of scales) {
                      scaleSelect.value = sc;
                      scaleSelect.dispatchEvent(new Event("change", { bubbles: true }));
                      await sleep(10);
                      for (const pg of pages) {
                        const navBtn = [...document.querySelectorAll("nav button")]
                          .find((b) => b.textContent.trim() === pg);
                        navBtn.click();
                        await sleep(10);
                        const sw = document.documentElement.scrollWidth;
                        const cw = document.documentElement.clientWidth;
                        if (sw > cw + 2) {
                          throw new Error(`Horizontal overflow at ${w}x${h} ${themeLabel} ${sc} ${pg}: scrollWidth=${sw} > clientWidth=${cw}`);
                        }
                        checkedCombinations++;
                      }
                    }
                  }
                }

                // Benchmark 10,000-row virtualized table in Altyazı Stüdyosu
                const studioBtn = [...document.querySelectorAll("nav button")]
                  .find((b) => b.textContent.trim() === "Altyazı Stüdyosu");
                studioBtn.click();
                await sleep(20);
                const t0 = performance.now();
                findBtn("10.000 satır yükle (sanal tablo)").click();
                const viewport = await wait(() => document.querySelector('[data-testid="virtual-subtitle-viewport"]'));
                const loadMs = +(performance.now() - t0).toFixed(2);
                const domRows = viewport.querySelectorAll("tbody tr.subtitle-row").length;
                if (domRows >= 50 || domRows < 5) {
                  throw new Error("Unexpected virtualized DOM row count: " + domRows);
                }

                // Scroll to middle of 10,000 rows (row ~5000)
                const tScroll0 = performance.now();
                viewport.scrollTop = 200000;
                viewport.dispatchEvent(new Event("scroll", { bubbles: true }));
                await wait(() => viewport.innerText.includes("Satır 5005"));
                const scrollMs = +(performance.now() - tScroll0).toFixed(2);

                const heapMb = performance.memory
                  ? +(performance.memory.usedJSHeapSize / (1024 * 1024)).toFixed(2)
                  : null;

                const summary = JSON.stringify({
                  dpr: window.devicePixelRatio,
                  checkedCombinations,
                  darkBg,
                  lightBg,
                  load10kMs: loadMs,
                  scroll10kMs: scrollMs,
                  domRowsRenderedFor10k: domRows,
                  jsHeapMb: heapMb,
                });
                await invoke("report_geometry_smoke", { passed: true, report: summary });
              } catch (err) {
                await invoke("report_geometry_smoke", {
                  passed: false,
                  report: String(err && err.stack ? err.stack : err),
                });
              }
            })();
            "##,
                )
                .expect("start Stage 11 WebView2 geometry script");
        })
        .build()
        .expect("create Stage 11 WebView2 window");

    let handle = app.handle().clone();
    let worker = std::thread::spawn(move || {
        if watchdog.recv_timeout(Duration::from_secs(45)).is_err() {
            eprintln!("Stage 11 WebView2 watchdog expired");
            handle.exit(1);
        }
    });
    let code = app.run_return(|_, _| {});
    let _ = finished.send(());
    worker.join().unwrap();
    let report = report_json.lock().unwrap().clone();
    eprintln!("Stage 11 WebView2 Report: {report}");
    assert_eq!(code, 0, "Stage 11 WebView2 test failed: {report}");
    assert!(passed.load(Ordering::Relaxed), "Stage 11 WebView2 did not pass: {report}");
}

#[test]
#[ignore = "requires installed WebView2, an interactive Windows session, and production dist/ assets"]
fn live_webview_verifies_production_sketch_layout_themes_scales_and_all_8_screens() {
    let dist = Path::new(env!("CARGO_MANIFEST_DIR")).join("../dist");
    let mut assets = BTreeMap::new();
    assets.insert(
        "/index.html".into(),
        fs::read(dist.join("index.html")).expect("run npm run build first"),
    );
    for asset in fs::read_dir(dist.join("assets")).expect("read compiled production assets") {
        let asset = asset.expect("read asset entry");
        if asset.file_type().expect("read asset type").is_file() {
            assets.insert(
                format!("/assets/{}", asset.file_name().to_string_lossy()),
                fs::read(asset.path()).expect("read compiled asset"),
            );
        }
    }

    let temporary = TestDirectory::new();
    let passed = Arc::new(AtomicBool::new(false));
    let report_json = Arc::new(std::sync::Mutex::new(String::new()));
    let (finished, watchdog) = mpsc::channel();
    let mut context = mock_context(SmokeAssets(assets));
    context.config_mut().identifier = format!(
        "dev.mediasist.prodaccept.{}",
        std::process::id()
    );
    context.config_mut().app.with_global_tauri = true;

    let app = tauri::Builder::<Wry>::default()
        .any_thread()
        .manage(GeometrySmokeState {
            passed: passed.clone(),
            report_json: report_json.clone(),
            finished: finished.clone(),
        })
        .manage(commands::release_preferences::PreferencesLock::default())
        .manage(crate::system_metrics::SystemMetricsState::default())
        .manage(commands::release_jobs::ReleaseJobCenter::default())
        .manage(commands::release_integrity::IntegrityJobs::default())
        .manage(commands::naming::rename::DevelopmentRenameState::new(None))
        .invoke_handler(tauri::generate_handler![
            commands::get_app_info,
            commands::release_preferences::load_release_preferences,
            commands::release_preferences::save_release_preferences,
            commands::release_preferences::load_release_service_keys,
            commands::release_preferences::get_release_trust_info,
            commands::release_jobs::get_release_operations_snapshot,
            commands::release_components::scan_release_components,
            commands::naming::rename::list_development_rename_history,
            resize_smoke_window,
            report_geometry_smoke,
        ])
        .build(context)
        .expect("initialize production acceptance Tauri runtime");

    let _window = WebviewWindowBuilder::new(&app, "main", WebviewUrl::App("index.html".into()))
        .visible(false)
        .inner_size(1280.0, 800.0)
        .data_directory(temporary.0.join("webview_prod"))
        .on_page_load(|window, event| {
            if event.event() != PageLoadEvent::Finished {
                return;
            }
            window
                .eval(
                    r##"
            (async () => {
              const invoke = window.__TAURI_INTERNALS__?.invoke;
              if (!invoke) return;
              const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
              const wait = async (cond) => {
                for (let i = 0; i < 50; i++) {
                  const v = cond();
                  if (v) return v;
                  await sleep(60);
                }
                throw new Error("timeout waiting for condition");
              };

              try {
                const shell = await wait(() => document.querySelector("main.release-workspace"));
                await wait(() => !document.body.innerText.includes("MediAsist başlatılıyor"));

                // 1. Verify approved dark-navy (#0b1828 -> rgb(11, 24, 40)) & sidebar (#101e30 -> rgb(16, 30, 48)) sketch palette
                const darkWindowBg = getComputedStyle(shell).backgroundColor;
                const sidebar = document.querySelector("aside.sidebar");
                const darkSidebarBg = getComputedStyle(sidebar).backgroundColor;
                const iconColor = getComputedStyle(document.querySelector(".release-page-icon")).color;
                if (darkWindowBg !== "rgb(11, 24, 40)") {
                  throw new Error("Expected dark-navy #0b1828 rgb(11, 24, 40), got " + darkWindowBg);
                }
                if (darkSidebarBg !== "rgb(16, 30, 48)") {
                  throw new Error("Expected sidebar #101e30 rgb(16, 30, 48), got " + darkSidebarBg);
                }
                if (iconColor !== "rgb(20, 216, 216)") {
                  throw new Error("Expected turquoise accent #14d8d8 rgb(20, 216, 216), got " + iconColor);
                }

                // 2. Verify all 8 production screens Across Koyu & Açık themes, 3 font scales, and 8 logical viewports
                // (covering 1024x720..1920x1080 at 100%..200% Windows scale!)
                const pages = [
                  "Arşiv Düzenleyici",
                  "İsimlendirme",
                  "Altyazı Stüdyosu",
                  "MKV Merkezi",
                  "İşlem Merkezi",
                  "Kurtarma Merkezi",
                  "Ayarlar",
                  "Bileşenler",
                ];
                const sizes = [
                  [683, 480],   // 1024x720 @ 150%
                  [819, 576],   // 1024x720 @ 125%
                  [960, 540],   // 1920x1080 @ 200%
                  [1024, 720],  // 1024x720 @ 100%
                  [1280, 800],
                  [1366, 768],
                  [1600, 900],
                  [1920, 1080], // 1920x1080 @ 100%
                ];
                const fontScales = ["Küçük", "Normal", "Büyük"];
                let checked = 0;
                let lightWindowBg = "";

                for (const theme of ["Koyu", "Açık"]) {
                  for (const fontSize of fontScales) {
                    // Apply theme & fontSize through real Ayarlar screen + save_release_preferences IPC!
                    document.querySelector('button[aria-label="Ayarlar"]').click();
                    await sleep(25);
                    const selects = [...document.querySelectorAll("section.dev-panel select")];
                    selects[0].value = theme;
                    selects[0].dispatchEvent(new Event("change", { bubbles: true }));
                    selects[1].value = fontSize;
                    selects[1].dispatchEvent(new Event("change", { bubbles: true }));
                    const saveBtn = [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Ayarları kaydet");
                    saveBtn.click();
                    await wait(() => shell.getAttribute("data-theme") === theme && shell.getAttribute("data-font-scale") === fontSize);
                    if (theme === "Açık" && !lightWindowBg) {
                      lightWindowBg = getComputedStyle(shell).backgroundColor;
                    }

                    for (const [w, h] of sizes) {
                      await invoke("resize_smoke_window", { width: w, height: h });
                      await sleep(25);
                      for (const pg of pages) {
                        const btn = document.querySelector(`button[aria-label="${pg}"]`);
                        if (!btn) throw new Error("Missing sidebar nav button: " + pg);
                        btn.click();
                        await sleep(10);
                        if (document.body.innerText.includes("henüz kullanıma açık değil")) {
                          throw new Error("Placeholder unavailable message still present on " + pg);
                        }
                        const sw = document.documentElement.scrollWidth;
                        const cw = document.documentElement.clientWidth;
                        if (sw > cw + 2) {
                          throw new Error(`Horizontal overflow on ${pg} at ${w}x${h} (${theme}/${fontSize}): ${sw} > ${cw}`);
                        }
                        checked++;
                      }
                    }
                  }
                }

                // 3. Verify live system telemetry in İşlem Merkezi and host tool scan in Bileşenler
                document.querySelector('button[aria-label="İşlem Merkezi"]').click();
                const metricsEl = await wait(() => document.querySelector('[data-testid="live-system-metrics"]'));
                const metricsText = metricsEl.innerText;

                document.querySelector('button[aria-label="Bileşenler"]').click();
                await sleep(20);
                const sysBtn = [...document.querySelectorAll("button")].find((b) => b.textContent.includes("Sistem araçlarını da denetle"));
                sysBtn.click();
                await wait(() => document.body.innerText.includes("uyumlu ve hazır"));

                const summary = JSON.stringify({
                  dpr: window.devicePixelRatio,
                  checkedCombinations: checked,
                  darkWindowBg,
                  darkSidebarBg,
                  turquoiseAccent: iconColor,
                  lightWindowBg,
                  metricsSample: metricsText.replace(/\s+/g, " ").trim(),
                  componentsAllCompatible: true,
                });
                await invoke("report_geometry_smoke", { passed: true, report: summary });
              } catch (err) {
                await invoke("report_geometry_smoke", {
                  passed: false,
                  report: String(err && err.stack ? err.stack : err),
                });
              }
            })();
            "##,
                )
                .expect("start production acceptance WebView2 script");
        })
        .build()
        .expect("create production acceptance WebView2 window");

    let handle = app.handle().clone();
    let worker = std::thread::spawn(move || {
        if watchdog.recv_timeout(Duration::from_secs(90)).is_err() {
            eprintln!("Production acceptance WebView2 watchdog expired");
            handle.exit(1);
        }
    });
    let code = app.run_return(|_, _| {});
    let _ = finished.send(());
    worker.join().unwrap();
    let report = report_json.lock().unwrap().clone();
    eprintln!("Production WebView2 Acceptance Report: {report}");
    assert_eq!(code, 0, "Production WebView2 acceptance failed: {report}");
    assert!(passed.load(Ordering::Relaxed), "Production WebView2 acceptance did not pass: {report}");
}
