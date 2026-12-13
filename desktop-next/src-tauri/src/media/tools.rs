use crate::file_safety::inspect_existing;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MediaTool {
    Ffmpeg,
    Ffprobe,
    Mkvmerge,
    Mkvpropedit,
    Mkvextract,
    SevenZip,
}

impl MediaTool {
    pub const ALL: [Self; 6] = [
        Self::Ffmpeg, Self::Ffprobe, Self::Mkvmerge,
        Self::Mkvpropedit, Self::Mkvextract, Self::SevenZip,
    ];

    pub(crate) fn layout(self) -> (&'static str, &'static str) {
        match self {
            Self::Ffmpeg => ("ffmpeg", "ffmpeg.exe"),
            Self::Ffprobe => ("ffmpeg", "ffprobe.exe"),
            Self::Mkvmerge => ("mkvtoolnix", "mkvmerge.exe"),
            Self::Mkvpropedit => ("mkvtoolnix", "mkvpropedit.exe"),
            Self::Mkvextract => ("mkvtoolnix", "mkvextract.exe"),
            Self::SevenZip => ("7zip", "7z.exe"),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ToolOrigin {
    Bundled,
    Development,
}

#[derive(Debug, PartialEq, Eq)]
pub struct ToolLocation {
    pub path: PathBuf,
    pub origin: ToolOrigin,
}

/// Finds allowlisted tool filenames under caller-approved absolute roots.
/// Presence alone does not verify versions, compatibility or trust.
pub struct ToolDiscovery<'a> {
    pub bundled_root: &'a Path,
    pub development_roots: &'a [PathBuf],
    pub bundled_only: bool,
}

fn plain_file(root: &Path, name: &str) -> bool {
    inspect_existing(root, name).is_ok_and(|metadata| metadata.is_file())
}

impl ToolDiscovery<'_> {
    pub fn find(&self, tool: MediaTool) -> Option<ToolLocation> {
        let (folder, executable) = tool.layout();
        let relative = format!("{folder}/{executable}");
        if plain_file(self.bundled_root, &relative)
            && (tool != MediaTool::SevenZip || plain_file(self.bundled_root, "7zip/7z.dll"))
        {
            return Some(ToolLocation {
                path: self.bundled_root.join(relative),
                origin: ToolOrigin::Bundled,
            });
        }
        if self.bundled_only {
            return None;
        }
        self.development_roots.iter().find(|root| plain_file(root, executable))
            .map(|root| ToolLocation { path: root.join(executable), origin: ToolOrigin::Development })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use std::fs;

    #[test]
    fn prefers_bundled_tools_and_obeys_private_only_mode() {
        let bundle = TestDirectory::new();
        let external = TestDirectory::new();
        fs::create_dir(bundle.0.join("ffmpeg")).unwrap();
        fs::write(bundle.0.join("ffmpeg/ffmpeg.exe"), b"fixture").unwrap();
        fs::create_dir(bundle.0.join("ffmpeg/ffprobe.exe")).unwrap();
        fs::write(external.0.join("ffmpeg.exe"), b"external").unwrap();
        fs::write(external.0.join("ffprobe.exe"), b"external").unwrap();
        let roots = [external.0.clone()];
        let mut discovery = ToolDiscovery {
            bundled_root: &bundle.0, development_roots: &roots, bundled_only: true,
        };
        assert_eq!(discovery.find(MediaTool::Ffmpeg).unwrap().origin, ToolOrigin::Bundled);
        assert!(discovery.find(MediaTool::Ffprobe).is_none());
        discovery.bundled_only = false;
        assert_eq!(discovery.find(MediaTool::Ffprobe).unwrap().origin, ToolOrigin::Development);
        assert!(discovery.find(MediaTool::Mkvmerge).is_none());
    }

    #[test]
    fn bundled_seven_zip_requires_both_executable_and_library() {
        let bundle = TestDirectory::new();
        fs::create_dir(bundle.0.join("7zip")).unwrap();
        fs::write(bundle.0.join("7zip/7z.exe"), b"fixture").unwrap();
        let discovery = ToolDiscovery {
            bundled_root: &bundle.0, development_roots: &[], bundled_only: true,
        };
        assert!(discovery.find(MediaTool::SevenZip).is_none());
        fs::write(bundle.0.join("7zip/7z.dll"), b"fixture").unwrap();
        assert_eq!(discovery.find(MediaTool::SevenZip).unwrap().origin, ToolOrigin::Bundled);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and MEDIASIST_TEST_LEGACY_FILES"]
    fn bundled_discovery_matches_legacy_python_layout() {
        let bundle = TestDirectory::new();
        for tool in MediaTool::ALL {
            let (folder, filename) = tool.layout();
            fs::create_dir_all(bundle.0.join(folder)).unwrap();
            fs::write(bundle.0.join(folder).join(filename), b"fixture").unwrap();
        }
        let discovery = ToolDiscovery {
            bundled_root: &bundle.0, development_roots: &[], bundled_only: true,
        };
        let rust: Vec<_> = MediaTool::ALL.into_iter().map(|tool| discovery.find(tool).is_some()).collect();
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set test Python path");
        let legacy = std::env::var_os("MEDIASIST_TEST_LEGACY_FILES").expect("set legacy source path");
        let output = std::process::Command::new(python).args([
            "-I", "-B", "-c",
            "import json,sys\nfrom pathlib import Path\nsys.path.insert(0,sys.argv[1])\nimport BilesenYollari as b\nb.BUNDLED_ROOT=Path(sys.argv[2])\nprint(json.dumps([b.bundled_path(name) is not None for name in b.LAYOUT]))",
        ]).arg(legacy).arg(&bundle.0).output().unwrap();
        assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
        assert_eq!(serde_json::from_slice::<Vec<bool>>(&output.stdout).unwrap(), rust);
    }
}
