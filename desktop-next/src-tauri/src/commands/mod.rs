use crate::contracts::AppInfo;

#[cfg(windows)]
pub mod archive;
#[cfg(windows)]
mod folder_picker;
#[cfg(all(windows, debug_assertions))]
pub mod providers;
#[cfg(all(windows, debug_assertions))]
pub mod media;
#[cfg(windows)]
pub mod subtitle;
#[cfg(all(windows, debug_assertions))]
pub mod recovery;
#[cfg(all(windows, debug_assertions))]
pub mod settings;
#[cfg(windows)]
pub mod poster_icon;
#[cfg(windows)]
pub mod release_preferences;
#[cfg(windows)]
pub mod release_components;
#[cfg(windows)]
pub mod release_integrity;
#[cfg(windows)]
pub mod release_jobs;
#[cfg(windows)]
pub mod release_mkv;
#[cfg(windows)]
pub mod release_recovery;

#[cfg(debug_assertions)]
pub mod title;
pub mod naming;

#[tauri::command]
pub fn get_app_info() -> AppInfo {
    AppInfo::current()
}

#[cfg(test)]
mod tests {
    use super::get_app_info;
    use crate::contracts::MigrationStage;

    #[test]
    fn app_info_command_returns_current_shell_metadata() {
        let info = get_app_info();
        assert_eq!(info.app_name, "MediAsist");
        assert_eq!(info.build_version, env!("CARGO_PKG_VERSION"));
        assert_eq!(info.migration_stage, MigrationStage::Shell);
    }
}
