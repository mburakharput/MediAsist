use super::{MediaTool, ToolProcessError, process};
use crate::file_safety::{ExistingPathError, FileIdentity, open_existing_file};
use serde_json::Value;
use std::{
    collections::{HashMap, HashSet},
    os::windows::fs::MetadataExt,
    path::Path,
    process::Command,
    sync::{Mutex, OnceLock, atomic::AtomicBool},
    time::Duration,
};

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct InspectionCacheKey {
    tool_kind: u8,
    identity: FileIdentity,
    size: u64,
    last_write_time: u64,
}

fn inspection_cache() -> &'static Mutex<HashMap<InspectionCacheKey, MediaReport>> {
    static CACHE: OnceLock<Mutex<HashMap<InspectionCacheKey, MediaReport>>> = OnceLock::new();
    CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

#[derive(Debug)]
pub enum InspectionError {
    UnsupportedFile,
    Source(ExistingPathError),
    Executable(ExistingPathError),
    Process(ToolProcessError),
    InvalidReport,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MediaTrack {
    pub id: u64,
    pub kind: String,
    pub codec: Option<String>,
    pub language: Option<String>,
    pub name: Option<String>,
    pub is_default: bool,
    pub channels: Option<u64>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MediaReport {
    pub tracks: Vec<MediaTrack>,
    pub raw: Value,
}

pub fn inspect_ffprobe(
    tool_dir: &Path, root: &Path, relative: &str, cancel: &AtomicBool,
) -> Result<MediaReport, InspectionError> {
    inspect(MediaTool::Ffprobe, tool_dir, root, relative, cancel)
}

pub fn inspect_mkvmerge(
    tool_dir: &Path, root: &Path, relative: &str, cancel: &AtomicBool,
) -> Result<MediaReport, InspectionError> {
    inspect(MediaTool::Mkvmerge, tool_dir, root, relative, cancel)
}

pub fn demuxer(relative: &str) -> Option<&'static str> {
    match Path::new(relative).extension()?.to_str()?.to_ascii_lowercase().as_str() {
        "mkv" | "mka" | "mks" | "webm" => Some("matroska"),
        "mp4" | "mov" | "m4v" | "m4a" => Some("mov"),
        "avi" => Some("avi"),
        "ts" | "m2ts" | "mts" => Some("mpegts"),
        "mpg" | "mpeg" | "vob" => Some("mpeg"),
        "mp3" => Some("mp3"),
        "wav" => Some("wav"),
        "flac" => Some("flac"),
        "opus" => Some("ogg"),
        "ac3" => Some("ac3"),
        "srt" => Some("srt"),
        "ass" | "ssa" => Some("ass"),
        "vtt" => Some("webvtt"),
        _ => None,
    }
}

fn inspect(
    tool: MediaTool, tool_dir: &Path, root: &Path, relative: &str, cancel: &AtomicBool,
) -> Result<MediaReport, InspectionError> {
    let format = demuxer(relative).ok_or(InspectionError::UnsupportedFile)?;
    let mut source = open_existing_file(root, relative).map_err(InspectionError::Source)?;
    let cache_key = source.reader().metadata().ok().map(|meta| InspectionCacheKey {
        tool_kind: if tool == MediaTool::Ffprobe { 1 } else { 2 },
        identity: source.identity(),
        size: meta.len(),
        last_write_time: meta.last_write_time(),
    });
    if let Some(key) = cache_key
        && let Ok(guard) = inspection_cache().lock()
        && let Some(cached) = guard.get(&key)
    {
        return Ok(cached.clone());
    }
    let executable = tool.layout().1;
    let _executable = open_existing_file(tool_dir, executable).map_err(InspectionError::Executable)?;
    let mut command = Command::new(tool_dir.join(executable));
    command.current_dir(tool_dir).env_clear();
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", system_root);
    }
    if tool == MediaTool::Ffprobe {
        command.args(["-v", "error", "-protocol_whitelist", "file", "-f", format]);
        if format == "mov" {
            command.args(["-enable_drefs", "0"]);
        }
        command.args(["-show_streams", "-show_format", "-of", "json", "-i"]);
    } else {
        command.arg("-J");
    }
    command.arg(root.join(relative));
    let output = process::run(command, Duration::from_secs(120), 8 * 1024 * 1024, cancel)
        .map_err(InspectionError::Process)?;
    let report = parse_report(tool, &output.stdout).ok_or(InspectionError::InvalidReport)?;
    if let Some(key) = cache_key
        && let Ok(mut guard) = inspection_cache().lock()
    {
        if guard.len() >= 512 {
            guard.clear();
        }
        guard.insert(key, report.clone());
    }
    Ok(report)
}

pub fn parse_report(tool: MediaTool, output: &[u8]) -> Option<MediaReport> {
    let raw: Value = serde_json::from_slice(output.strip_prefix(b"\xef\xbb\xbf").unwrap_or(output)).ok()?;
    let (list, id_key, kind_key, codec_key) = if tool == MediaTool::Ffprobe {
        ("streams", "index", "codec_type", "codec_name")
    } else {
        let container = raw.get("container")?;
        if !container.get("recognized")?.as_bool()?
            || !container.get("supported")?.as_bool()?
        {
            return None;
        }
        ("tracks", "id", "type", "codec")
    };
    let mut ids = HashSet::new();
    let mut tracks = Vec::new();
    for entry in raw.get(list)?.as_array()? {
        let id = entry.get(id_key)?.as_u64()?;
        if !ids.insert(id) {
            return None;
        }
        let kind = entry.get(kind_key)?.as_str()?.to_owned();
        let codec = match entry.get(codec_key) {
            Some(value) => Some(value.as_str()?.to_owned()),
            None => None,
        };
        let (language, name, is_default, channels) = if tool == MediaTool::Ffprobe {
            let tags = entry.get("tags");
            let lang = tags.and_then(|t| t.get("language")).and_then(|v| v.as_str()).map(|s| s.to_owned());
            let title = tags.and_then(|t| t.get("title")).and_then(|v| v.as_str()).map(|s| s.to_owned());
            let def = entry.get("disposition").and_then(|d| d.get("default")).and_then(|v| v.as_u64()).map(|d| d != 0).unwrap_or(false);
            let ch = entry.get("channels").and_then(|v| v.as_u64());
            (lang, title, def, ch)
        } else {
            let props = entry.get("properties");
            let lang = props.and_then(|p| p.get("language")).and_then(|v| v.as_str()).map(|s| s.to_owned());
            let title = props.and_then(|p| p.get("track_name")).and_then(|v| v.as_str()).map(|s| s.to_owned());
            let def = props.and_then(|p| p.get("default_track")).and_then(|v| v.as_bool()).unwrap_or(false);
            let ch = props.and_then(|p| p.get("audio_channels")).and_then(|v| v.as_u64());
            (lang, title, def, ch)
        };
        tracks.push(MediaTrack {
            id,
            kind,
            codec,
            language,
            name,
            is_default,
            channels,
        });
    }
    Some(MediaReport { tracks, raw })
}

#[cfg(test)]
pub mod tests {
    use super::*;

    #[test]
    #[ignore = "requires MEDIASIST_TEST_FFPROBE_DIR and MEDIASIST_TEST_MEDIA_DIR"]
    fn real_ffprobe_inspects_a_local_fixture_without_writing() {
        let tool_dir = std::env::var_os("MEDIASIST_TEST_FFPROBE_DIR").unwrap();
        let root = std::env::var_os("MEDIASIST_TEST_MEDIA_DIR").unwrap();
        let root = Path::new(&root);
        let relative = "Bölüm.mp4";
        let source = root.join(relative);
        let before = std::fs::read(&source).unwrap();
        let modified = std::fs::metadata(&source).unwrap().modified().unwrap();
        let report = inspect_ffprobe(Path::new(&tool_dir), root, relative, &AtomicBool::new(false))
            .unwrap();
        assert_eq!(report.tracks[0].kind, "video");
        assert_eq!(report.raw["streams"][0]["width"], 32);
        assert_eq!(std::fs::read(&source).unwrap(), before);
        assert_eq!(std::fs::metadata(&source).unwrap().modified().unwrap(), modified);
        assert_eq!(std::fs::read_dir(root).unwrap().count(), 1);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_MKVMERGE_DIR and MEDIASIST_TEST_MEDIA_DIR"]
    fn real_mkvmerge_inspects_a_local_fixture_without_writing() {
        let tool_dir = std::env::var_os("MEDIASIST_TEST_MKVMERGE_DIR").unwrap();
        let root = std::env::var_os("MEDIASIST_TEST_MEDIA_DIR").unwrap();
        let root = Path::new(&root);
        let relative = "Bölüm.mkv";
        let source = root.join(relative);
        let before = std::fs::read(&source).unwrap();
        let modified = std::fs::metadata(&source).unwrap().modified().unwrap();
        let report = inspect_mkvmerge(Path::new(&tool_dir), root, relative, &AtomicBool::new(false))
            .unwrap();
        assert_eq!(report.tracks[0].kind, "video");
        assert_eq!(std::fs::read(&source).unwrap(), before);
        assert_eq!(std::fs::metadata(&source).unwrap().modified().unwrap(), modified);
        assert_eq!(std::fs::read_dir(root).unwrap().count(), 1);
    }

    #[test]
    fn reads_tool_reports_and_preserves_extra_metadata() {
        let ffprobe = parse_report(MediaTool::Ffprobe, br#"{"streams":[{"index":1,"codec_type":"video","codec_name":"h264","width":1920,"tags":{"language":"tur","title":"Turkish"}}],"format":{"duration":"2.5"}}"#).unwrap();
        assert_eq!(ffprobe.tracks[0].codec.as_deref(), Some("h264"));
        assert_eq!(ffprobe.tracks[0].language.as_deref(), Some("tur"));
        assert_eq!(ffprobe.tracks[0].name.as_deref(), Some("Turkish"));
        assert_eq!(ffprobe.raw["streams"][0]["width"], 1920);

        let mkvmerge = parse_report(MediaTool::Mkvmerge, r#"{"container":{"recognized":true,"supported":true},"tracks":[{"id":0,"type":"subtitles","codec":"SubRip/SRT","properties":{"language":"tur","track_name":"Türkçe","default_track":true}}]}"#.as_bytes()).unwrap();
        assert_eq!(mkvmerge.tracks[0].kind, "subtitles");
        assert_eq!(mkvmerge.tracks[0].language.as_deref(), Some("tur"));
        assert_eq!(mkvmerge.tracks[0].name.as_deref(), Some("Türkçe"));
        assert!(mkvmerge.tracks[0].is_default);
        assert_eq!(mkvmerge.raw["tracks"][0]["properties"]["language"], "tur");
    }

    #[test]
    fn rejects_invalid_reports_and_playlist_extensions() {
        assert!(parse_report(MediaTool::Ffprobe, br#"{"streams":[{"index":0,"codec_type":"video"},{"index":0,"codec_type":"audio"}]}"#).is_none());
        assert!(parse_report(MediaTool::Mkvmerge, br#"{"container":{"recognized":false,"supported":false},"tracks":[]}"#).is_none());
        assert!(demuxer("playlist.m3u8").is_none());
        assert_eq!(demuxer("Bölüm.MKV"), Some("matroska"));
    }
}
