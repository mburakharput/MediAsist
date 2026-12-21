//! Embedded native Windows video engine backed by system-installed 64-bit `libvlc.dll`.
//!
//! Renders hardware-accelerated video (10-bit HEVC, MKV, AC3/EAC3/DTS, etc.) directly inside
//! MediAsist's video preview box via a borderless, non-activating Win32 owned viewport window
//! (`WS_POPUP | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`), with zero external player UI, zero taskbar
//! presence, zero transcoding, and ~15ms seeking to any timestamp.
#![cfg(windows)]

use serde::{Deserialize, Serialize};
use std::{
    ffi::{CStr, CString, c_char, c_int, c_void},
    fs,
    os::windows::ffi::OsStrExt,
    path::{Path, PathBuf},
    ptr,
    sync::{
        Arc, Mutex,
        mpsc::{self, Sender},
    },
    time::Duration,
};

type Hmodule = *mut c_void;
type Hwnd = *mut c_void;
type Hinstance = *mut c_void;
type Hbrush = *mut c_void;
type Lresult = isize;
type Wparam = usize;
type Lparam = isize;
type WndProc = unsafe extern "system" fn(Hwnd, u32, Wparam, Lparam) -> Lresult;

const WS_POPUP: u32 = 0x8000_0000;
const WS_CLIPCHILDREN: u32 = 0x0200_0000;
const WS_CLIPSIBLINGS: u32 = 0x0400_0000;
const WS_EX_TOOLWINDOW: u32 = 0x0000_0080;
const WS_EX_NOACTIVATE: u32 = 0x0800_0000;
const SWP_NOSIZE: u32 = 0x0001;
const SWP_NOMOVE: u32 = 0x0002;
const SWP_NOZORDER: u32 = 0x0004;
const SWP_NOACTIVATE: u32 = 0x0010;
const SWP_SHOWWINDOW: u32 = 0x0040;
const SWP_HIDEWINDOW: u32 = 0x0080;
const SWP_NOOWNERZORDER: u32 = 0x0200;
const SWP_ASYNCWINDOWPOS: u32 = 0x4000;
const SW_HIDE: i32 = 0;
const WM_APP: u32 = 0x8000;
const WM_APP_CMD: u32 = WM_APP + 17;
const WM_TIMER: u32 = 0x0113;
const VIDEO_MOUSE_TIMER: usize = 1;
const VK_LBUTTON: i32 = 0x01;
const WM_DESTROY: u32 = 0x0002;
const WM_MOUSEACTIVATE: u32 = 0x0021;
const WM_MOUSEWHEEL: u32 = 0x020A;
const GW_OWNER: u32 = 4;
const MA_NOACTIVATE: Lresult = 3;

#[repr(C)]
struct WndClassW {
    style: u32,
    lpfn_wnd_proc: WndProc,
    cb_cls_extra: i32,
    cb_wnd_extra: i32,
    h_instance: Hinstance,
    h_icon: *mut c_void,
    h_cursor: *mut c_void,
    hbr_background: Hbrush,
    lpsz_menu_name: *const u16,
    lpsz_class_name: *const u16,
}

#[repr(C)]
struct Msg {
    hwnd: Hwnd,
    message: u32,
    w_param: Wparam,
    l_param: Lparam,
    time: u32,
    pt_x: i32,
    pt_y: i32,
}

#[repr(C)]
struct Point {
    x: i32,
    y: i32,
}

unsafe extern "system" {
    fn ClientToScreen(hwnd: Hwnd, pt: *mut Point) -> i32;
    fn LoadLibraryW(name: *const u16) -> Hmodule;
    fn SetDllDirectoryW(path: *const u16) -> i32;
    fn GetProcAddress(module: Hmodule, name: *const c_char) -> *mut c_void;
    fn GetModuleHandleW(name: *const u16) -> Hinstance;
    fn RegisterClassW(wc: *const WndClassW) -> u16;
    fn CreateWindowExW(
        ex_style: u32,
        class_name: *const u16,
        window_name: *const u16,
        style: u32,
        x: i32,
        y: i32,
        width: i32,
        height: i32,
        parent: Hwnd,
        menu: *mut c_void,
        instance: Hinstance,
        param: *mut c_void,
    ) -> Hwnd;
    fn DestroyWindow(hwnd: Hwnd) -> i32;
    fn SetWindowPos(
        hwnd: Hwnd,
        insert_after: Hwnd,
        x: i32,
        y: i32,
        cx: i32,
        cy: i32,
        flags: u32,
    ) -> i32;
    fn ShowWindow(hwnd: Hwnd, cmd_show: i32) -> i32;
    fn PostMessageW(hwnd: Hwnd, msg: u32, w_param: Wparam, l_param: Lparam) -> i32;
    fn GetMessageW(msg: *mut Msg, hwnd: Hwnd, min: u32, max: u32) -> i32;
    fn TranslateMessage(msg: *const Msg) -> i32;
    fn DispatchMessageW(msg: *const Msg) -> Lresult;
    fn DefWindowProcW(hwnd: Hwnd, msg: u32, w_param: Wparam, l_param: Lparam) -> Lresult;
    fn SetTimer(hwnd: Hwnd, id: usize, interval: u32, callback: *const c_void) -> usize;
    fn KillTimer(hwnd: Hwnd, id: usize) -> i32;
    fn GetAsyncKeyState(key: i32) -> i16;
    fn GetCursorPos(point: *mut Point) -> i32;
    fn WindowFromPoint(point: Point) -> Hwnd;
    fn IsChild(parent: Hwnd, child: Hwnd) -> i32;
    fn GetWindow(hwnd: Hwnd, cmd: u32) -> Hwnd;
    fn EnumChildWindows(
        parent: Hwnd,
        enum_func: unsafe extern "system" fn(Hwnd, Lparam) -> i32,
        l_param: Lparam,
    ) -> i32;
    fn GetClassNameW(hwnd: Hwnd, class_name: *mut u16, max_count: i32) -> i32;
    fn EnableWindow(hwnd: Hwnd, enable: i32) -> i32;
    fn IsWindowEnabled(hwnd: Hwnd) -> i32;
    fn PostQuitMessage(exit_code: i32);
    fn CreateSolidBrush(color: u32) -> Hbrush;
    fn SetWindowRgn(hwnd: Hwnd, hrgn: *mut c_void, redraw: i32) -> i32;
    fn CreateRoundRectRgn(x1: i32, y1: i32, x2: i32, y2: i32, w: i32, h: i32) -> *mut c_void;
    fn DeleteObject(ho: *mut c_void) -> i32;
}

unsafe extern "system" fn disable_vlc_child_proc(hwnd: Hwnd, _l_param: Lparam) -> i32 {
    unsafe {
        if IsWindowEnabled(hwnd) != 0 {
            EnableWindow(hwnd, 0);
        }
    }
    1
}

unsafe extern "system" fn find_webview_child_proc(hwnd: Hwnd, l_param: Lparam) -> i32 {
    let mut buf = [0u16; 64];
    let len = unsafe { GetClassNameW(hwnd, buf.as_mut_ptr(), buf.len() as i32) };
    if len > 0 {
        let name = String::from_utf16_lossy(&buf[..len as usize]);
        if name == "Chrome_RenderWidgetHostHWND" {
            let out = l_param as *mut Hwnd;
            if !out.is_null() {
                unsafe { *out = hwnd };
            }
            return 0;
        }
    }
    1
}

static WHEEL_CALLBACK: std::sync::OnceLock<Mutex<Option<Box<dyn Fn(i32) + Send + Sync>>>> =
    std::sync::OnceLock::new();

pub fn set_wheel_callback<F: Fn(i32) + Send + Sync + 'static>(cb: F) {
    let lock = WHEEL_CALLBACK.get_or_init(|| Mutex::new(None));
    if let Ok(mut guard) = lock.lock() {
        *guard = Some(Box::new(cb));
    }
}

unsafe extern "system" fn viewport_wnd_proc(
    hwnd: Hwnd,
    msg: u32,
    w_param: Wparam,
    l_param: Lparam,
) -> Lresult {
    match msg {
        WM_MOUSEACTIVATE => MA_NOACTIVATE,
        WM_MOUSEWHEEL => {
            let wheel_delta = ((w_param >> 16) & 0xFFFF) as i16 as i32;
            if wheel_delta != 0
                && let Some(lock) = WHEEL_CALLBACK.get()
                && let Ok(guard) = lock.lock()
                && let Some(cb) = guard.as_ref()
            {
                cb(-wheel_delta);
            }
            unsafe {
                let owner = GetWindow(hwnd, GW_OWNER);
                if !owner.is_null() {
                    let mut target: Hwnd = std::ptr::null_mut();
                    EnumChildWindows(owner, find_webview_child_proc, &mut target as *mut Hwnd as Lparam);
                    let dest = if !target.is_null() { target } else { owner };
                    PostMessageW(dest, WM_MOUSEWHEEL, w_param, l_param);
                }
            }
            0
        }
        WM_DESTROY => {
            unsafe { PostQuitMessage(0) };
            0
        }
        _ => unsafe { DefWindowProcW(hwnd, msg, w_param, l_param) },
    }
}

fn wide_null(value: &str) -> Vec<u16> {
    value.encode_utf16().chain(std::iter::once(0)).collect()
}

fn wide_path(path: &Path) -> Vec<u16> {
    path.as_os_str()
        .encode_wide()
        .chain(std::iter::once(0))
        .collect()
}

fn is_pe_x64(path: &Path) -> bool {
    let Ok(bytes) = fs::read(path) else {
        return false;
    };
    if bytes.len() < 0x44 || &bytes[0..2] != b"MZ" {
        return false;
    }
    let pe_off = u32::from_le_bytes([bytes[0x3C], bytes[0x3D], bytes[0x3E], bytes[0x3F]]) as usize;
    if pe_off + 6 > bytes.len() || &bytes[pe_off..pe_off + 4] != b"PE\0\0" {
        return false;
    }
    let machine = u16::from_le_bytes([bytes[pe_off + 4], bytes[pe_off + 5]]);
    machine == 0x8664
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NativePlayerEngineDto {
    pub engine: String,
    pub available: bool,
    pub path: Option<String>,
    pub detail: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct NativeAudioTrack {
    pub id: i32,
    pub name: String,
}

#[repr(C)]
struct AudioTrackDescription {
    id: c_int,
    name: *const c_char,
    next: *mut AudioTrackDescription,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NativeVideoStatusDto {
    pub active: bool,
    pub playing: bool,
    pub current_ms: u64,
    pub duration_ms: u64,
    #[serde(default)]
    pub audio_tracks: Vec<NativeAudioTrack>,
    #[serde(default)]
    pub audio_track_id: Option<i32>,
    pub error: Option<String>,
}

pub fn find_libvlc_dir() -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Some(local) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        candidates.push(local.join("MediAsist").join("components").join("vlc"));
    }
    for key in ["ProgramFiles", "ProgramW6432"] {
        if let Some(pf) = std::env::var_os(key).map(PathBuf::from) {
            candidates.push(pf.join("VideoLAN").join("VLC"));
        }
    }
    candidates.push(PathBuf::from(r"C:\Program Files\VideoLAN\VLC"));

    for dir in candidates {
        let dll = dir.join("libvlc.dll");
        let core = dir.join("libvlccore.dll");
        let plugins = dir.join("plugins");
        if dll.is_file() && core.is_file() && plugins.is_dir() && is_pe_x64(&dll) {
            return Some(dir);
        }
    }
    None
}

pub fn detect_native_player_engine() -> NativePlayerEngineDto {
    if let Some(dir) = find_libvlc_dir() {
        let dll = dir.join("libvlc.dll");
        NativePlayerEngineDto {
            engine: "VLC (libVLC x64)".to_owned(),
            available: true,
            path: Some(dll.to_string_lossy().to_string()),
            detail: "Bilgisayardaki 64-bit VLC motoru algılandı · Altyazı Stüdyosu'nda gömülü anlık oynatma etkin."
                .to_owned(),
        }
    } else {
        NativePlayerEngineDto {
            engine: "VLC (libVLC x64)".to_owned(),
            available: false,
            path: None,
            detail: "64-bit VLC (libvlc.dll) bulunamadı · Kurulursa MKV/10-bit HEVC videolar dönüştürmesiz gömülü oynar."
                .to_owned(),
        }
    }
}

type FnLibvlcNew = unsafe extern "C" fn(c_int, *const *const c_char) -> *mut c_void;
type FnLibvlcRelease = unsafe extern "C" fn(*mut c_void);
type FnLibvlcMediaNewPath = unsafe extern "C" fn(*mut c_void, *const c_char) -> *mut c_void;
type FnLibvlcMediaRelease = unsafe extern "C" fn(*mut c_void);
type FnLibvlcMediaPlayerNew = unsafe extern "C" fn(*mut c_void) -> *mut c_void;
type FnLibvlcMediaPlayerRelease = unsafe extern "C" fn(*mut c_void);
type FnLibvlcMediaPlayerSetMedia = unsafe extern "C" fn(*mut c_void, *mut c_void);
type FnLibvlcMediaPlayerSetHwnd = unsafe extern "C" fn(*mut c_void, *mut c_void);
type FnLibvlcMediaPlayerPlay = unsafe extern "C" fn(*mut c_void) -> c_int;
type FnLibvlcMediaPlayerSetPause = unsafe extern "C" fn(*mut c_void, c_int);
type FnLibvlcMediaPlayerStop = unsafe extern "C" fn(*mut c_void);
type FnLibvlcMediaPlayerGetTime = unsafe extern "C" fn(*mut c_void) -> i64;
type FnLibvlcMediaPlayerSetTime = unsafe extern "C" fn(*mut c_void, i64);
type FnLibvlcMediaPlayerGetLength = unsafe extern "C" fn(*mut c_void) -> i64;
type FnLibvlcMediaPlayerIsPlaying = unsafe extern "C" fn(*mut c_void) -> c_int;
type FnLibvlcMediaPlayerSetRate = unsafe extern "C" fn(*mut c_void, f32) -> c_int;
type FnLibvlcVideoSetSpu = unsafe extern "C" fn(*mut c_void, c_int) -> c_int;
type FnLibvlcMediaPlayerAddSlave =
    unsafe extern "C" fn(*mut c_void, c_int, *const c_char, bool) -> c_int;

struct LibVlcApi {
    libvlc_new: FnLibvlcNew,
    libvlc_release: FnLibvlcRelease,
    libvlc_media_new_path: FnLibvlcMediaNewPath,
    libvlc_media_release: FnLibvlcMediaRelease,
    libvlc_media_player_new: FnLibvlcMediaPlayerNew,
    libvlc_media_player_release: FnLibvlcMediaPlayerRelease,
    libvlc_media_player_set_media: FnLibvlcMediaPlayerSetMedia,
    libvlc_media_player_set_hwnd: FnLibvlcMediaPlayerSetHwnd,
    libvlc_media_player_play: FnLibvlcMediaPlayerPlay,
    libvlc_media_player_set_pause: FnLibvlcMediaPlayerSetPause,
    libvlc_media_player_stop: FnLibvlcMediaPlayerStop,
    libvlc_media_player_get_time: FnLibvlcMediaPlayerGetTime,
    libvlc_media_player_set_time: FnLibvlcMediaPlayerSetTime,
    libvlc_media_player_get_length: FnLibvlcMediaPlayerGetLength,
    libvlc_media_player_is_playing: FnLibvlcMediaPlayerIsPlaying,
    libvlc_media_player_set_rate: FnLibvlcMediaPlayerSetRate,
    audio_track: Option<unsafe extern "C" fn(*mut c_void) -> c_int>,
    set_audio_track: Option<unsafe extern "C" fn(*mut c_void, c_int) -> c_int>,
    audio_tracks: Option<unsafe extern "C" fn(*mut c_void) -> *mut AudioTrackDescription>,
    release_tracks: Option<unsafe extern "C" fn(*mut AudioTrackDescription)>,
    libvlc_audio_set_volume: unsafe extern "C" fn(*mut c_void, c_int) -> c_int,
    libvlc_video_set_spu: FnLibvlcVideoSetSpu,
    libvlc_media_player_add_slave: Option<FnLibvlcMediaPlayerAddSlave>,
}

unsafe fn resolve_sym<T>(module: Hmodule, name: &[u8]) -> Result<T, String> {
    let cstr = CStr::from_bytes_with_nul(name).map_err(|_| "Geçersiz sembol adı".to_owned())?;
    let ptr = unsafe { GetProcAddress(module, cstr.as_ptr()) };
    if ptr.is_null() {
        return Err(format!(
            "libvlc.dll içinde {} sembolü bulunamadı.",
            cstr.to_string_lossy()
        ));
    }
    Ok(unsafe { std::mem::transmute_copy(&ptr) })
}

impl LibVlcApi {
    fn available_audio_tracks(&self, player: *mut c_void) -> Vec<NativeAudioTrack> {
        let (Some(list), Some(release), Some(_)) = (self.audio_tracks, self.release_tracks, self.set_audio_track) else {
            return Vec::new();
        };
        unsafe {
            let head = list(player);
            let mut node = head;
            let mut result = Vec::new();
            for _ in 0..128 {
                let Some(track) = node.as_ref() else { break };
                if track.id >= 0 {
                    let name = if track.name.is_null() { String::new() }
                        else { CStr::from_ptr(track.name).to_string_lossy().into_owned() };
                    result.push(NativeAudioTrack { id: track.id, name });
                }
                node = track.next;
            }
            if !head.is_null() { release(head); }
            result
        }
    }

    fn load(vlc_dir: &Path) -> Result<Self, String> {
        let dir_w = wide_path(vlc_dir);
        let core_w = wide_path(&vlc_dir.join("libvlccore.dll"));
        let vlc_w = wide_path(&vlc_dir.join("libvlc.dll"));

        unsafe {
            SetDllDirectoryW(dir_w.as_ptr());
        }
        let core = unsafe { LoadLibraryW(core_w.as_ptr()) };
        let module = unsafe { LoadLibraryW(vlc_w.as_ptr()) };
        unsafe {
            SetDllDirectoryW(ptr::null());
        }
        if core.is_null() || module.is_null() {
            return Err("libvlc.dll yüklenemedi.".to_owned());
        }

        unsafe {
            let add_slave = resolve_sym::<FnLibvlcMediaPlayerAddSlave>(
                module,
                b"libvlc_media_player_add_slave\0",
            )
            .ok();
            Ok(Self {
                libvlc_new: resolve_sym(module, b"libvlc_new\0")?,
                libvlc_release: resolve_sym(module, b"libvlc_release\0")?,
                libvlc_media_new_path: resolve_sym(module, b"libvlc_media_new_path\0")?,
                libvlc_media_release: resolve_sym(module, b"libvlc_media_release\0")?,
                libvlc_media_player_new: resolve_sym(module, b"libvlc_media_player_new\0")?,
                libvlc_media_player_release: resolve_sym(module, b"libvlc_media_player_release\0")?,
                libvlc_media_player_set_media: resolve_sym(
                    module,
                    b"libvlc_media_player_set_media\0",
                )?,
                libvlc_media_player_set_hwnd: resolve_sym(
                    module,
                    b"libvlc_media_player_set_hwnd\0",
                )?,
                libvlc_media_player_play: resolve_sym(module, b"libvlc_media_player_play\0")?,
                libvlc_media_player_set_pause: resolve_sym(
                    module,
                    b"libvlc_media_player_set_pause\0",
                )?,
                libvlc_media_player_stop: resolve_sym(module, b"libvlc_media_player_stop\0")?,
                libvlc_media_player_get_time: resolve_sym(
                    module,
                    b"libvlc_media_player_get_time\0",
                )?,
                libvlc_media_player_set_time: resolve_sym(
                    module,
                    b"libvlc_media_player_set_time\0",
                )?,
                libvlc_media_player_get_length: resolve_sym(
                    module,
                    b"libvlc_media_player_get_length\0",
                )?,
                libvlc_media_player_is_playing: resolve_sym(
                    module,
                    b"libvlc_media_player_is_playing\0",
                )?,
                audio_track: resolve_sym(module, b"libvlc_audio_get_track\0").ok(),
                set_audio_track: resolve_sym(module, b"libvlc_audio_set_track\0").ok(),
                audio_tracks: resolve_sym(module, b"libvlc_audio_get_track_description\0").ok(),
                release_tracks: resolve_sym(module, b"libvlc_track_description_list_release\0").ok(),
                libvlc_audio_set_volume: resolve_sym(module, b"libvlc_audio_set_volume\0")?,
                libvlc_media_player_set_rate: resolve_sym(
                    module,
                    b"libvlc_media_player_set_rate\0",
                )?,
                libvlc_video_set_spu: resolve_sym(module, b"libvlc_video_set_spu\0")?,
                libvlc_media_player_add_slave: add_slave,
            })
        }
    }
}

enum PlayerCmd {
    Open {
        path: PathBuf,
        start_ms: u64,
        auto_play: bool,
        subtitle_path: Option<PathBuf>,
    },
    SetBounds {
        x: i32,
        y: i32,
        width: i32,
        height: i32,
        visible: bool,
    },
    Seek {
        time_ms: u64,
        auto_play: bool,
    },
    SetAudioTrack {
        id: i32,
        reply: std::sync::mpsc::Sender<Result<(), String>>,
    },
    SetPause {
        paused: bool,
    },
    SetVolume { volume: u8 },
    SetRate {
        rate: f32,
    },
    SetSubtitle {
        subtitle_path: PathBuf,
    },
    PollStatus(Sender<NativeVideoStatusDto>),
    Close,
}

struct WorkerHandle {
    tx: Sender<PlayerCmd>,
    hwnd_raw: usize,
}

#[derive(Default)]
pub struct NativeVideoPlayerState {
    worker: Mutex<Option<WorkerHandle>>,
    snapshot: Arc<Mutex<NativeVideoStatusDto>>,
    last_client_bounds: Mutex<Option<(i32, i32, i32, i32, bool)>>,
}

fn path_to_file_uri(path: &Path) -> String {
    let raw = path.to_string_lossy().replace('\\', "/");
    let mut encoded = String::with_capacity(raw.len() + 16);
    encoded.push_str("file:///");
    for byte in raw.as_bytes() {
        match *byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'/' | b':' | b'-' | b'_' | b'.' | b'~' => {
                encoded.push(*byte as char);
            }
            b => {
                use std::fmt::Write;
                let _ = write!(&mut encoded, "%{b:02X}");
            }
        }
    }
    encoded
}

impl NativeVideoPlayerState {
    fn ensure_worker(&self, owner_hwnd: usize) -> Result<Sender<PlayerCmd>, String> {
        let mut guard = self
            .worker
            .lock()
            .map_err(|_| "Oynatıcı kilidi alınamadı.".to_owned())?;
        if let Some(existing) = guard.as_ref() {
            return Ok(existing.tx.clone());
        }

        let vlc_dir = find_libvlc_dir().ok_or_else(|| {
            "64-bit VLC (libvlc.dll) bulunamadı. Bileşenler ekranından kontrol edin.".to_owned()
        })?;
        let (tx, rx) = mpsc::channel::<PlayerCmd>();
        let (ready_tx, ready_rx) = mpsc::channel::<Result<usize, String>>();
        let snapshot = Arc::clone(&self.snapshot);

        std::thread::spawn(move || {
            let api = match LibVlcApi::load(&vlc_dir) {
                Ok(api) => api,
                Err(err) => {
                    let _ = ready_tx.send(Err(err));
                    return;
                }
            };

            let plugin_arg = format!("--plugin-path={}", vlc_dir.join("plugins").display());
            let args_c: Vec<CString> = [
                "--no-video-title-show",
                "--no-osd",
                "--no-mouse-events",
                "--no-keyboard-events",
                "--quiet",
                "--avcodec-hw=any",
                "--no-sub-autodetect-file",
                "--freetype-rel-fontsize=12",
                "--freetype-bold",
                "--freetype-outline-thickness=4",
                "--freetype-background-opacity=140",
                plugin_arg.as_str(),
            ]
            .iter()
            .filter_map(|s| CString::new(*s).ok())
            .collect();
            let argv: Vec<*const c_char> = args_c.iter().map(|s| s.as_ptr()).collect();

            let instance = unsafe { (api.libvlc_new)(argv.len() as c_int, argv.as_ptr()) };
            if instance.is_null() {
                let _ = ready_tx.send(Err("libVLC örneği başlatılamadı.".to_owned()));
                return;
            }
            let mp = unsafe { (api.libvlc_media_player_new)(instance) };
            if mp.is_null() {
                unsafe { (api.libvlc_release)(instance) };
                let _ = ready_tx.send(Err("libVLC oynatıcı oluşturulamadı.".to_owned()));
                return;
            }

            let hinstance = unsafe { GetModuleHandleW(ptr::null()) };
            let class_name = wide_null("MediAsistNativeVideoViewport");
            let brush = unsafe { CreateSolidBrush(0x001C_1107) }; // #07111c
            let wc = WndClassW {
                style: 0,
                lpfn_wnd_proc: viewport_wnd_proc,
                cb_cls_extra: 0,
                cb_wnd_extra: 0,
                h_instance: hinstance,
                h_icon: ptr::null_mut(),
                h_cursor: ptr::null_mut(),
                hbr_background: brush,
                lpsz_menu_name: ptr::null(),
                lpsz_class_name: class_name.as_ptr(),
            };
            unsafe { RegisterClassW(&wc) };

            let hwnd = unsafe {
                CreateWindowExW(
                    WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                    class_name.as_ptr(),
                    ptr::null(),
                    WS_POPUP | WS_CLIPCHILDREN | WS_CLIPSIBLINGS,
                    0,
                    0,
                    1,
                    1,
                    owner_hwnd as Hwnd,
                    ptr::null_mut(),
                    hinstance,
                    ptr::null_mut(),
                )
            };
            if hwnd.is_null() {
                unsafe {
                    (api.libvlc_media_player_release)(mp);
                    (api.libvlc_release)(instance);
                }
                let _ = ready_tx.send(Err("Gömülü video penceresi oluşturulamadı.".to_owned()));
                return;
            }

            unsafe { (api.libvlc_media_player_set_hwnd)(mp, hwnd) };
            let _ = ready_tx.send(Ok(hwnd as usize));

            // VLC can put the rendering child on a different thread. The top-level
            // viewport does not reliably receive that child's mouse messages.
            unsafe { SetTimer(hwnd, VIDEO_MOUSE_TIMER, 10, ptr::null()) };
            let mut left_was_down = unsafe { GetAsyncKeyState(VK_LBUTTON) } < 0;
            let mut loaded = false;
            let mut msg = Msg {
                hwnd: ptr::null_mut(),
                message: 0,
                w_param: 0,
                l_param: 0,
                time: 0,
                pt_x: 0,
                pt_y: 0,
            };

            loop {
                let res = unsafe { GetMessageW(&mut msg, ptr::null_mut(), 0, 0) };
                if res <= 0 {
                    break;
                }
                if msg.message == WM_APP_CMD {
                    while let Ok(cmd) = rx.try_recv() {
                        match cmd {
                            PlayerCmd::Open {
                                path,
                                start_ms,
                                auto_play,
                                subtitle_path,
                            } => {
                                unsafe { (api.libvlc_media_player_stop)(mp) };
                                if let Ok(c_path) = CString::new(path.to_string_lossy().as_bytes()) {
                                    let media = unsafe {
                                        (api.libvlc_media_new_path)(instance, c_path.as_ptr())
                                    };
                                    if !media.is_null() {
                                        unsafe {
                                            (api.libvlc_media_player_set_media)(mp, media);
                                            (api.libvlc_media_release)(media);
                                            let _ = (api.libvlc_media_player_play)(mp);
                                        }
                                        // Wait briefly for demuxer ready so initial seek & SPU stick.
                                        for _ in 0..30 {
                                            let len = unsafe {
                                                (api.libvlc_media_player_get_length)(mp)
                                            };
                                            if len > 0 {
                                                break;
                                            }
                                            std::thread::sleep(Duration::from_millis(15));
                                        }
                                        unsafe {
                                            let _ = (api.libvlc_video_set_spu)(mp, -1);
                                            if start_ms > 0 {
                                                (api.libvlc_media_player_set_time)(
                                                    mp,
                                                    start_ms as i64,
                                                );
                                            }
                                            if let (Some(add_slave), Some(sub)) =
                                                (api.libvlc_media_player_add_slave, subtitle_path)
                                                && let Ok(uri) = CString::new(path_to_file_uri(&sub))
                                            {
                                                let _ = add_slave(mp, 0, uri.as_ptr(), true);
                                            }
                                            if !auto_play {
                                                std::thread::sleep(Duration::from_millis(60));
                                                (api.libvlc_media_player_set_pause)(mp, 1);
                                            }
                                        }
                                        loaded = true;
                                    }
                                }
                            }
                            PlayerCmd::SetBounds {
                                x,
                                y,
                                width,
                                height,
                                visible,
                            } => unsafe {
                                if visible && width > 8 && height > 8 {
                                    SetWindowPos(
                                        hwnd,
                                        ptr::null_mut(),
                                        x,
                                        y,
                                        width,
                                        height,
                                        SWP_NOZORDER
                                            | SWP_NOOWNERZORDER
                                            | SWP_NOACTIVATE
                                            | SWP_SHOWWINDOW
                                            | SWP_ASYNCWINDOWPOS,
                                    );
                                    let rgn = CreateRoundRectRgn(0, 0, width + 1, height + 1, 16, 16);
                                    if !rgn.is_null() && SetWindowRgn(hwnd, rgn, 1) == 0 {
                                        DeleteObject(rgn);
                                    }
                                } else {
                                    SetWindowPos(
                                        hwnd,
                                        ptr::null_mut(),
                                        0,
                                        0,
                                        0,
                                        0,
                                        SWP_NOMOVE
                                            | SWP_NOSIZE
                                            | SWP_NOZORDER
                                            | SWP_NOOWNERZORDER
                                            | SWP_NOACTIVATE
                                            | SWP_HIDEWINDOW
                                            | SWP_ASYNCWINDOWPOS,
                                    );
                                }
                            },
                            PlayerCmd::Seek { time_ms, auto_play } => {
                                if loaded {
                                    unsafe {
                                        if auto_play && (api.libvlc_media_player_is_playing)(mp) == 0
                                        {
                                            let _ = (api.libvlc_media_player_play)(mp);
                                            for _ in 0..15 {
                                                if (api.libvlc_media_player_is_playing)(mp) != 0 {
                                                    break;
                                                }
                                                std::thread::sleep(Duration::from_millis(10));
                                            }
                                        }
                                        (api.libvlc_media_player_set_time)(mp, time_ms as i64);
                                        if auto_play {
                                            (api.libvlc_media_player_set_pause)(mp, 0);
                                        }
                                    }
                                }
                            }
                            PlayerCmd::SetPause { paused } => {
                                if loaded {
                                    unsafe {
                                        if paused {
                                            (api.libvlc_media_player_set_pause)(mp, 1);
                                        } else if (api.libvlc_media_player_is_playing)(mp) == 0 {
                                            let _ = (api.libvlc_media_player_play)(mp);
                                        } else {
                                            (api.libvlc_media_player_set_pause)(mp, 0);
                                        }
                                    }
                                }
                            }
                            PlayerCmd::SetVolume { volume } => {
                                if loaded {
                                    unsafe { let _ = (api.libvlc_audio_set_volume)(mp, i32::from(volume.min(100))); }
                                }
                            }
                            PlayerCmd::SetRate { rate } => {
                                if loaded {
                                    unsafe {
                                        let _ = (api.libvlc_media_player_set_rate)(
                                            mp,
                                            rate.clamp(0.25, 4.0),
                                        );
                                    }
                                }
                            }
                            PlayerCmd::SetSubtitle { subtitle_path } => {
                                if loaded
                                    && let Some(add_slave) = api.libvlc_media_player_add_slave
                                    && let Ok(uri) = CString::new(path_to_file_uri(&subtitle_path))
                                {
                                    unsafe {
                                        let _ = add_slave(mp, 0, uri.as_ptr(), true);
                                    }
                                }
                            }
                            PlayerCmd::SetAudioTrack { id, reply } => {
                                let selected = loaded && api.available_audio_tracks(mp).iter().any(|track| track.id == id)
                                    && api.set_audio_track.is_some_and(|set| unsafe { set(mp, id) == 0 });
                                let _ = reply.send(if selected { Ok(()) } else { Err("Ses izi seçilemedi.".into()) });
                            }
                            PlayerCmd::PollStatus(reply) => {
                                let (playing, current_ms, duration_ms) = if loaded {
                                    unsafe {
                                        let p = (api.libvlc_media_player_is_playing)(mp) != 0;
                                        let t = (api.libvlc_media_player_get_time)(mp).max(0) as u64;
                                        let d =
                                            (api.libvlc_media_player_get_length)(mp).max(0) as u64;
                                        (p, t, d)
                                    }
                                } else {
                                    (false, 0, 0)
                                };
                                let dto = NativeVideoStatusDto {
                                    active: loaded,
                                    playing,
                                    current_ms,
                                    duration_ms,
                                    audio_tracks: if loaded { api.available_audio_tracks(mp) } else { Vec::new() },
                                    audio_track_id: if loaded { api.audio_track.map(|get| unsafe { get(mp) }).filter(|id| *id >= 0) } else { None },
                                    error: None,
                                };
                                if let Ok(mut s) = snapshot.lock() {
                                    *s = dto.clone();
                                }
                                let _ = reply.send(dto);
                            }
                            PlayerCmd::Close => {
                                loaded = false;
                                unsafe {
                                    (api.libvlc_media_player_stop)(mp);
                                    ShowWindow(hwnd, SW_HIDE);
                                }
                            }
                        }
                    }
                    continue;
                }
                unsafe {
                    TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
                if msg.message == WM_TIMER && msg.w_param == VIDEO_MOUSE_TIMER && msg.hwnd == hwnd {
                    if loaded {
                        unsafe { EnumChildWindows(hwnd, disable_vlc_child_proc, 0) };
                    }
                    let left_down = unsafe { GetAsyncKeyState(VK_LBUTTON) } < 0;
                    let pressed = left_down && !left_was_down;
                    left_was_down = left_down;
                    if loaded && pressed {
                        let mut cursor = Point { x: 0, y: 0 };
                        if unsafe { GetCursorPos(&mut cursor) } != 0 {
                            let hit = unsafe { WindowFromPoint(cursor) };
                            if hit == hwnd || unsafe { IsChild(hwnd, hit) } != 0 {
                                unsafe {
                                    if (api.libvlc_media_player_is_playing)(mp) != 0 {
                                        (api.libvlc_media_player_set_pause)(mp, 1);
                                    } else {
                                        let _ = (api.libvlc_media_player_play)(mp);
                                    }
                                }
                            }
                        }
                    }
                }
            }

            unsafe {
                KillTimer(hwnd, VIDEO_MOUSE_TIMER);
                (api.libvlc_media_player_stop)(mp);
                (api.libvlc_media_player_release)(mp);
                (api.libvlc_release)(instance);
                DestroyWindow(hwnd);
            }
        });

        let hwnd_raw = ready_rx
            .recv_timeout(Duration::from_secs(5))
            .map_err(|_| "Gömülü video motoru zaman aşımına uğradı.".to_owned())??;
        let handle = WorkerHandle {
            tx: tx.clone(),
            hwnd_raw,
        };
        *guard = Some(handle);
        Ok(tx)
    }

    fn send(&self, owner_hwnd: Option<usize>, cmd: PlayerCmd) -> Result<(), String> {
        let hwnd_raw = {
            if let Some(owner) = owner_hwnd {
                let _ = self.ensure_worker(owner)?;
            }
            let guard = self
                .worker
                .lock()
                .map_err(|_| "Oynatıcı kilidi alınamadı.".to_owned())?;
            let Some(handle) = guard.as_ref() else {
                return Ok(());
            };
            handle
                .tx
                .send(cmd)
                .map_err(|_| "Oynatıcı iş parçacığı kapalı.".to_owned())?;
            handle.hwnd_raw
        };
        unsafe {
            PostMessageW(hwnd_raw as Hwnd, WM_APP_CMD, 0, 0);
        }
        Ok(())
    }

    pub fn open_media(
        &self,
        owner_hwnd: usize,
        path: PathBuf,
        start_ms: u64,
        auto_play: bool,
        subtitle_path: Option<PathBuf>,
    ) -> Result<(), String> {
        self.send(
            Some(owner_hwnd),
            PlayerCmd::Open {
                path,
                start_ms,
                auto_play,
                subtitle_path,
            },
        )
    }

    pub fn set_bounds(
        &self,
        owner_hwnd: usize,
        x: i32,
        y: i32,
        width: i32,
        height: i32,
        visible: bool,
    ) -> Result<(), String> {
        if let Ok(mut b) = self.last_client_bounds.lock() {
            *b = Some((x, y, width, height, visible));
        }
        let mut pt = Point { x, y };
        if visible && owner_hwnd != 0 {
            unsafe {
                ClientToScreen(owner_hwnd as Hwnd, &mut pt);
            }
        }
        self.send(
            Some(owner_hwnd),
            PlayerCmd::SetBounds {
                x: pt.x,
                y: pt.y,
                width,
                height,
                visible,
            },
        )
    }

    pub fn reapply_bounds(&self, owner_hwnd: usize) {
        let saved = self.last_client_bounds.lock().ok().and_then(|g| *g);
        if let Some((x, y, width, height, visible)) = saved {
            if !visible {
                return;
            }
            let mut pt = Point { x, y };
            if owner_hwnd != 0 {
                unsafe {
                    ClientToScreen(owner_hwnd as Hwnd, &mut pt);
                }
            }
            let _ = self.send(
                None,
                PlayerCmd::SetBounds {
                    x: pt.x,
                    y: pt.y,
                    width,
                    height,
                    visible,
                },
            );
        }
    }

    pub fn seek(&self, time_ms: u64, auto_play: bool) -> Result<(), String> {
        self.send(None, PlayerCmd::Seek { time_ms, auto_play })
    }

    pub fn set_pause(&self, paused: bool) -> Result<(), String> {
        self.send(None, PlayerCmd::SetPause { paused })
    }

    pub fn set_audio_track(&self, id: i32) -> Result<(), String> {
        let (reply_tx, reply_rx) = std::sync::mpsc::channel();
        self.send(None, PlayerCmd::SetAudioTrack { id, reply: reply_tx })?;
        reply_rx.recv_timeout(Duration::from_secs(2)).map_err(|_| "Ses izi değiştirilemedi.".to_owned())?
    }

    pub fn set_volume(&self, volume: u8) -> Result<(), String> {
        self.send(None, PlayerCmd::SetVolume { volume })
    }

    pub fn set_rate(&self, rate: f32) -> Result<(), String> {
        self.send(None, PlayerCmd::SetRate { rate })
    }

    pub fn set_subtitle(&self, subtitle_path: PathBuf) -> Result<(), String> {
        self.send(None, PlayerCmd::SetSubtitle { subtitle_path })
    }

    pub fn poll_status(&self) -> NativeVideoStatusDto {
        let (reply_tx, reply_rx) = mpsc::channel();
        if self.send(None, PlayerCmd::PollStatus(reply_tx)).is_err() {
            return NativeVideoStatusDto::default();
        }
        reply_rx
            .recv_timeout(Duration::from_millis(250))
            .unwrap_or_else(|_| {
                self.snapshot
                    .lock()
                    .map(|s| s.clone())
                    .unwrap_or_default()
            })
    }

    pub fn close(&self) {
        if let Ok(mut b) = self.last_client_bounds.lock() {
            *b = None;
        }
        let _ = self.send(None, PlayerCmd::Close);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detect_native_player_engine_returns_structured_status() {
        let info = detect_native_player_engine();
        assert!(!info.engine.is_empty());
        assert!(!info.detail.is_empty());
    }
}
