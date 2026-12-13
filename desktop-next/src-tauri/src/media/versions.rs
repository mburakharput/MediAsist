use super::{MediaTool, ToolProcessError, process};
use crate::file_safety::{ExistingPathError, inspect_existing, open_existing_file};
use regex::Regex;
use std::{path::Path, process::Command, sync::atomic::AtomicBool, time::Duration};

const OUTPUT_LIMIT: usize = 64 * 1024;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ToolGroup {
    Ffmpeg,
    MkvToolNix,
    SevenZip,
}

impl ToolGroup {
    fn members(self) -> &'static [MediaTool] {
        match self {
            Self::Ffmpeg => &[MediaTool::Ffmpeg, MediaTool::Ffprobe],
            Self::MkvToolNix => &[MediaTool::Mkvmerge, MediaTool::Mkvpropedit, MediaTool::Mkvextract],
            Self::SevenZip => &[MediaTool::SevenZip],
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct ToolVersion([u32; 4]);

impl ToolVersion {
    pub fn parse(value: &str) -> Option<Self> {
        let mut version = [0; 4];
        let mut count = 0;
        for (index, part) in value.split('.').enumerate() {
            if part.is_empty() || !part.bytes().all(|byte| byte.is_ascii_digit()) {
                return None;
            }
            *version.get_mut(index)? = part.parse().ok()?;
            count += 1;
        }
        (count >= 2).then_some(Self(version))
    }

    pub fn display_short(&self) -> String {
        format!("{}.{}", self.0[0], self.0[1])
    }
}

#[derive(Debug)]
pub enum ProbeError {
    Path(ExistingPathError),
    Process(ToolProcessError),
    InvalidVersion,
}

#[derive(Debug)]
pub enum GroupStatus {
    Missing(Vec<&'static str>),
    ProbeFailed { tool: MediaTool, error: ProbeError },
    VersionMismatch(Vec<(MediaTool, ToolVersion)>),
    TooOld { found: ToolVersion, minimum: ToolVersion },
    Compatible(Vec<(MediaTool, ToolVersion)>),
}

fn version_command(tool: MediaTool) -> (&'static str, &'static str) {
    match tool {
        MediaTool::Ffmpeg => ("-version", r"^ffmpeg version\s+"),
        MediaTool::Ffprobe => ("-version", r"^ffprobe version\s+"),
        MediaTool::Mkvmerge => ("--version", r"^mkvmerge\s+v?"),
        MediaTool::Mkvpropedit => ("--version", r"^mkvpropedit\s+v?"),
        MediaTool::Mkvextract => ("--version", r"^mkvextract\s+v?"),
        MediaTool::SevenZip => ("i", r"^7-Zip\s+"),
    }
}

fn parse_report(tool: MediaTool, stdout: &[u8], stderr: &[u8]) -> Option<ToolVersion> {
    let (_, prefix) = version_command(tool);
    let pattern = Regex::new(&format!(r"(?im){prefix}([0-9]+(?:\.[0-9]+){{1,3}})(?:\b|$)"))
        .expect("static version probe");
    let output = format!("{}\n{}", String::from_utf8_lossy(stdout), String::from_utf8_lossy(stderr));
    ToolVersion::parse(pattern.captures(&output)?.get(1)?.as_str())
}

fn assess(
    group: ToolGroup,
    versions: Vec<(MediaTool, ToolVersion)>,
    minimum: Option<ToolVersion>,
) -> GroupStatus {
    let first = versions[0].1;
    let consistent = match group {
        ToolGroup::Ffmpeg => versions.iter().all(|(_, version)| version.0[..2] == first.0[..2]),
        ToolGroup::MkvToolNix => versions.iter().all(|(_, version)| *version == first),
        ToolGroup::SevenZip => true,
    };
    if !consistent {
        return GroupStatus::VersionMismatch(versions);
    }
    if let Some(minimum) = minimum
        && first < minimum
    {
        return GroupStatus::TooOld { found: first, minimum };
    }
    GroupStatus::Compatible(versions)
}

/// Probes a complete group in one trusted directory. Process failures never
/// mark a candidate compatible. This checks versions, not publisher trust.
pub fn check_tool_group(
    group: ToolGroup,
    folder: &Path,
    minimum: Option<ToolVersion>,
    timeout_per_tool: Duration,
    cancel: &AtomicBool,
) -> GroupStatus {
    let required = group.members().iter().map(|tool| tool.layout().1)
        .chain((group == ToolGroup::SevenZip).then_some("7z.dll"));
    let missing: Vec<_> = required.filter(|name| {
        !inspect_existing(folder, name).is_ok_and(|metadata| metadata.is_file())
    }).collect();
    if !missing.is_empty() {
        return GroupStatus::Missing(missing);
    }
    let mut versions = Vec::new();
    for &tool in group.members() {
        let executable = tool.layout().1;
        let (arg, _) = version_command(tool);
        let result = (|| {
            let _lease = open_existing_file(folder, executable).map_err(ProbeError::Path)?;
            let mut command = Command::new(folder.join(executable));
            command.arg(arg).current_dir(folder).env_clear();
            if let Some(system_root) = std::env::var_os("SystemRoot") {
                command.env("SystemRoot", system_root);
            }
            let output = process::run(command, timeout_per_tool, OUTPUT_LIMIT, cancel)
                .map_err(ProbeError::Process)?;
            parse_report(tool, &output.stdout, &output.stderr).ok_or(ProbeError::InvalidVersion)
        })();
        match result {
            Ok(version) => versions.push((tool, version)),
            Err(error) => return GroupStatus::ProbeFailed { tool, error },
        }
    }
    assess(group, versions, minimum)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;

    #[test]
    fn checks_version_family_and_minimum_using_recorded_reports() {
        let reports = [
            (MediaTool::Ffmpeg, &b"ffmpeg version 7.1.2-static\n"[..]),
            (MediaTool::Ffprobe, &b"ffprobe version 7.1.3\n"[..]),
        ];
        let versions: Vec<_> = reports.into_iter().map(|(tool, report)| (
            tool, parse_report(tool, b"", report).unwrap(),
        )).collect();
        assert!(matches!(assess(ToolGroup::Ffmpeg, versions.clone(), None), GroupStatus::Compatible(_)));
        assert!(matches!(assess(ToolGroup::Ffmpeg, versions, ToolVersion::parse("7.2")), GroupStatus::TooOld { .. }));
        let a = parse_report(MediaTool::Mkvmerge, b"mkvmerge v90.0 ('name')\r\n", b"").unwrap();
        let b = parse_report(MediaTool::Mkvextract, b"mkvextract v90.0.1\n", b"").unwrap();
        assert!(matches!(assess(ToolGroup::MkvToolNix,
            vec![(MediaTool::Mkvmerge, a), (MediaTool::Mkvpropedit, a), (MediaTool::Mkvextract, b)], None),
            GroupStatus::VersionMismatch(_)));
        assert_eq!(parse_report(MediaTool::Ffmpeg, b"not ffmpeg version 7.1", b""), None);
    }

    #[test]
    fn requires_complete_group_before_trying_any_executable() {
        let root = TestDirectory::new();
        std::fs::write(root.0.join("7z.exe"), b"not executable").unwrap();
        assert!(matches!(
            check_tool_group(ToolGroup::SevenZip, &root.0, None, Duration::from_secs(1), &AtomicBool::new(false)),
            GroupStatus::Missing(names) if names == ["7z.dll"]
        ));
    }
}
