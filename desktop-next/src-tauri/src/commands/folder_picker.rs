use crate::contracts::{AppError, ErrorCode};
use std::{ffi::OsString, os::windows::ffi::{OsStrExt, OsStringExt}, path::PathBuf};
use tauri::{Runtime, WebviewWindow, async_runtime::channel};
use windows::core::{implement, Interface, PCWSTR, Ref, BOOL, HRESULT};
use std::sync::{Arc, Mutex};
use windows::Win32::{
    Foundation::{ERROR_CANCELLED, HWND},
    System::Com::{CLSCTX_INPROC_SERVER, CoCreateInstance, CoTaskMemFree},
    UI::Shell::{
        FOS_ALLOWMULTISELECT, FOS_FILEMUSTEXIST, FOS_FORCEFILESYSTEM, FOS_PICKFOLDERS,
        FileOpenDialog, FileSaveDialog, IFileDialog, IFileOpenDialog, IFileSaveDialog,
        IShellItem, SHCreateItemFromParsingName, SIGDN_FILESYSPATH,
        IFileDialogCustomize, IFileDialogEvents, IFileDialogEvents_Impl,
        IFileDialogControlEvents, IFileDialogControlEvents_Impl,
        FDE_SHAREVIOLATION_RESPONSE, FDE_OVERWRITE_RESPONSE, FDESVR_DEFAULT, FDEOR_DEFAULT,
        CDCS_ENABLED, CDCS_VISIBLE,
    },
};

pub async fn pick_folder<R: Runtime>(window: WebviewWindow<R>) -> Result<PathBuf, AppError> {
    pick_path(window, PickerMode::Folder(None)).await
}

pub async fn pick_rar_tools_folder<R: Runtime>(window: WebviewWindow<R>) -> Result<PathBuf, AppError> {
    pick_path(window, PickerMode::Folder(Some("RAR / 7Z için 7-Zip kurulum klasörünü seçin"))).await
}

pub async fn pick_archive_file<R: Runtime>(window: WebviewWindow<R>) -> Result<PathBuf, AppError> {
    pick_path(window, PickerMode::ArchiveFile).await
}

pub async fn pick_file<R: Runtime>(window: WebviewWindow<R>) -> Result<PathBuf, AppError> {
    pick_file_from(window, None).await
}

pub async fn pick_file_from<R: Runtime>(
    window: WebviewWindow<R>, folder: Option<PathBuf>,
) -> Result<PathBuf, AppError> {
    pick_path(window, PickerMode::File(folder)).await
}

pub async fn pick_manifest_output<R: Runtime>(window: WebviewWindow<R>) -> Result<PathBuf, AppError> {
    pick_save_path(window, "json", "MediAsist-butunluk.json").await
}

pub async fn pick_save_path<R: Runtime>(
    window: WebviewWindow<R>,
    default_ext: &str,
    default_name: &str,
) -> Result<PathBuf, AppError> {
    pick_path(
        window,
        PickerMode::Save {
            ext: default_ext.to_owned(),
            name: default_name.to_owned(),
        },
    )
    .await
}

pub async fn pick_files<R: Runtime>(window: WebviewWindow<R>, limit: usize) -> Result<Vec<PathBuf>, AppError> {
    pick_paths(window, PickerMode::Files(limit)).await
}

/// File selection and the current folder share one native dialog. Only this
/// caller gets the extra button; existing open/save/folder pickers are unchanged.
pub async fn pick_pairing_sources<R: Runtime>(window: WebviewWindow<R>, limit: usize) -> Result<Vec<PathBuf>, AppError> {
    pick_paths(window, PickerMode::PairingSources(limit)).await
}

const ADD_CURRENT_FOLDER: u32 = 1001;

#[implement(IFileDialogEvents, IFileDialogControlEvents)]
struct PairingDialogEvents {
    folder: Arc<Mutex<Option<PathBuf>>>,
}

impl IFileDialogEvents_Impl for PairingDialogEvents_Impl {
    fn OnFileOk(&self, _: Ref<'_, IFileDialog>) -> windows::core::Result<()> { Ok(()) }
    fn OnFolderChanging(&self, _: Ref<'_, IFileDialog>, _: Ref<'_, IShellItem>) -> windows::core::Result<()> { Ok(()) }
    fn OnFolderChange(&self, dialog: Ref<'_, IFileDialog>) -> windows::core::Result<()> {
        // Shell locations such as This PC are not filesystem folders.
        let dialog = dialog.ok()?;
        let is_folder = unsafe { dialog.GetFolder() }
            .and_then(|item| filesystem_shell_path(&item))
            .is_ok_and(|path| path.is_dir());
        let state = if is_folder { CDCS_ENABLED | CDCS_VISIBLE } else { CDCS_VISIBLE };
        let controls: IFileDialogCustomize = dialog.cast()?;
        unsafe { controls.SetControlState(ADD_CURRENT_FOLDER, state) }
    }
    fn OnSelectionChange(&self, _: Ref<'_, IFileDialog>) -> windows::core::Result<()> { Ok(()) }
    fn OnShareViolation(&self, _: Ref<'_, IFileDialog>, _: Ref<'_, IShellItem>) -> windows::core::Result<FDE_SHAREVIOLATION_RESPONSE> { Ok(FDESVR_DEFAULT) }
    fn OnTypeChange(&self, _: Ref<'_, IFileDialog>) -> windows::core::Result<()> { Ok(()) }
    fn OnOverwrite(&self, _: Ref<'_, IFileDialog>, _: Ref<'_, IShellItem>) -> windows::core::Result<FDE_OVERWRITE_RESPONSE> { Ok(FDEOR_DEFAULT) }
}

impl IFileDialogControlEvents_Impl for PairingDialogEvents_Impl {
    fn OnItemSelected(&self, _: Ref<'_, IFileDialogCustomize>, _: u32, _: u32) -> windows::core::Result<()> { Ok(()) }
    fn OnButtonClicked(&self, controls: Ref<'_, IFileDialogCustomize>, id: u32) -> windows::core::Result<()> {
        if id != ADD_CURRENT_FOLDER { return Ok(()); }
        let dialog: IFileDialog = controls.ok()?.cast()?;
        let item = unsafe { dialog.GetFolder()? };
        let folder = filesystem_shell_path(&item)?;
        if !folder.is_dir() { return Ok(()); }
        // Close with success, then use our explicit folder result instead of GetResults.
        // The event runs synchronously on the same STA as Show.
        unsafe { dialog.Close(HRESULT(0))?; }
        if let Ok(mut selected) = self.folder.lock() { *selected = Some(folder); }
        Ok(())
    }
    fn OnCheckButtonToggled(&self, _: Ref<'_, IFileDialogCustomize>, _: u32, _: BOOL) -> windows::core::Result<()> { Ok(()) }
    fn OnControlActivating(&self, _: Ref<'_, IFileDialogCustomize>, _: u32) -> windows::core::Result<()> { Ok(()) }
}

enum PickerMode {
    Folder(Option<&'static str>),
    File(Option<PathBuf>),
    ArchiveFile,
    Files(usize),
    PairingSources(usize),
    Save { ext: String, name: String },
}

async fn pick_path<R: Runtime>(window: WebviewWindow<R>, mode: PickerMode) -> Result<PathBuf, AppError> {
    pick_paths(window, mode).await?.pop().ok_or_else(picker_error)
}

async fn pick_paths<R: Runtime>(window: WebviewWindow<R>, mode: PickerMode) -> Result<Vec<PathBuf>, AppError> {
    let (send, mut receive) = channel(1);
    let owner = window.clone();
    window
        .run_on_main_thread(move || {
            let selected = owner
                .hwnd()
                .map_err(|_| picker_error())
                .and_then(|handle| select_path(handle, mode));
            let _ = send.try_send(selected);
        })
        .map_err(|_| picker_error())?;
    receive.recv().await.ok_or_else(picker_error)?
}

fn select_path(owner: HWND, mode: PickerMode) -> Result<Vec<PathBuf>, AppError> {
    // The Tauri UI thread has an STA and the dialog is owned by its window.
    unsafe {
        let dialog: IFileDialog = match &mode {
            PickerMode::Save { ext, name } => {
                let save: IFileSaveDialog = CoCreateInstance(&FileSaveDialog, None, CLSCTX_INPROC_SERVER)
                    .map_err(|_| picker_error())?;
                let mut ext_w: Vec<u16> = std::ffi::OsStr::new(ext).encode_wide().collect();
                ext_w.push(0);
                let mut name_w: Vec<u16> = std::ffi::OsStr::new(name).encode_wide().collect();
                name_w.push(0);
                save.SetDefaultExtension(PCWSTR(ext_w.as_ptr())).map_err(|_| picker_error())?;
                save.SetFileName(PCWSTR(name_w.as_ptr())).map_err(|_| picker_error())?;
                save.cast().map_err(|_| picker_error())?
            }
            PickerMode::Folder(_) | PickerMode::File(_) | PickerMode::ArchiveFile | PickerMode::Files(_) | PickerMode::PairingSources(_) => {
                let open: IFileOpenDialog = CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER)
                    .map_err(|_| picker_error())?;
                open.cast().map_err(|_| picker_error())?
            }
        };
        let options = dialog.GetOptions().map_err(|_| picker_error())?;
        let kind = match mode {
            PickerMode::Folder(_) => FOS_PICKFOLDERS,
            PickerMode::File(_) | PickerMode::ArchiveFile => FOS_FILEMUSTEXIST,
            PickerMode::Files(_) | PickerMode::PairingSources(_) => FOS_FILEMUSTEXIST | FOS_ALLOWMULTISELECT,
            PickerMode::Save { .. } => options,
        };
        dialog
            .SetOptions(options | kind | FOS_FORCEFILESYSTEM)
            .map_err(|_| picker_error())?;
        if let PickerMode::File(Some(folder)) = &mode {
            let folder: Vec<u16> = folder.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
            if let Ok(item) = SHCreateItemFromParsingName::<_, _, IShellItem>(PCWSTR(folder.as_ptr()), None) {
                let _ = dialog.SetFolder(&item);
            }
        }
        let title = match &mode {
            PickerMode::Folder(title) => *title,
            PickerMode::ArchiveFile => Some("Arşiv dosyası seçin (ZIP, RAR, 7Z veya RAR parçası)"),
            PickerMode::PairingSources(_) => Some("Eşleştirme için dosya, arşiv veya klasör ekleyin"),
            _ => None,
        };
        if let Some(title) = title {
            let title: Vec<u16> = title.encode_utf16().chain(std::iter::once(0)).collect();
            dialog.SetTitle(PCWSTR(title.as_ptr())).map_err(|_| picker_error())?;
        }
        let folder = Arc::new(Mutex::new(None));
        let subscription = if matches!(&mode, PickerMode::PairingSources(_)) {
            let controls: IFileDialogCustomize = dialog.cast().map_err(|_| picker_error())?;
            let label: Vec<u16> = "Bu klasörü ekle".encode_utf16().chain(std::iter::once(0)).collect();
            controls.AddPushButton(ADD_CURRENT_FOLDER, PCWSTR(label.as_ptr())).map_err(|_| picker_error())?;
            controls.MakeProminent(ADD_CURRENT_FOLDER).map_err(|_| picker_error())?;
            let events: IFileDialogEvents = PairingDialogEvents { folder: folder.clone() }.into();
            Some(dialog.Advise(&events).map_err(|_| picker_error())?)
        } else { None };
        let shown = dialog.Show(Some(owner));
        if let Some(cookie) = subscription { let _ = dialog.Unadvise(cookie); }
        if let Err(error) = shown {
            if error.code() == ERROR_CANCELLED.to_hresult() {
                return Err(AppError {
                    code: ErrorCode::InvalidInput,
                    message: "Seçim iptal edildi.".into(),
                    retryable: true,
                });
            }
            return Err(picker_error());
        }
        if let Some(folder) = folder.lock().map_err(|_| picker_error())?.take() {
            return Ok(vec![folder]);
        }
        if let PickerMode::Files(limit) | PickerMode::PairingSources(limit) = mode {
            let open: IFileOpenDialog = dialog.cast().map_err(|_| picker_error())?;
            let items = open.GetResults().map_err(|_| picker_error())?;
            let count = items.GetCount().map_err(|_| picker_error())?;
            if count as usize > limit {
                return Err(AppError {
                    code: ErrorCode::InvalidInput,
                    message: format!("Bir işlemde en fazla {limit} dosya seçin."),
                    retryable: true,
                });
            }
            return (0..count).map(|index| {
                let item = items.GetItemAt(index).map_err(|_| picker_error())?;
                filesystem_path(&item)
            }).collect();
        }
        let item = dialog.GetResult().map_err(|_| picker_error())?;
        Ok(vec![filesystem_path(&item)?])
    }
}

fn filesystem_path(item: &IShellItem) -> Result<PathBuf, AppError> {
    filesystem_shell_path(item).map_err(|_| picker_error())
}

fn filesystem_shell_path(item: &IShellItem) -> windows::core::Result<PathBuf> {
    unsafe {
        let path = item.GetDisplayName(SIGDN_FILESYSPATH)?;
        let selected = PathBuf::from(OsString::from_wide(path.as_wide()));
        CoTaskMemFree(Some(path.0.cast()));
        Ok(selected)
    }
}

fn picker_error() -> AppError {
    AppError {
        code: ErrorCode::Io,
        message: "Windows seçim penceresi açılamadı.".into(),
        retryable: true,
    }
}
