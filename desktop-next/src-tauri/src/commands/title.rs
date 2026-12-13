use crate::contracts::{
    AppError, AppEvent, ErrorCode, EventEnvelope, TaskId, TaskProgress, TaskState,
};
use std::sync::atomic::{AtomicU64, Ordering};
use tauri::{AppHandle, Emitter, Runtime};

static NEXT_TASK: AtomicU64 = AtomicU64::new(1);

fn error(code: ErrorCode, message: &str, retryable: bool) -> AppError {
    AppError {
        code,
        message: message.to_owned(),
        retryable,
    }
}

fn progress<R: Runtime>(app: &AppHandle<R>, id: &str, sequence: u8, state: TaskState, message: &str) {
    let event = AppEvent::TaskProgress(EventEnvelope {
        schema_version: 1,
        event_id: format!("{id}-{sequence}"),
        payload: TaskProgress {
            task_id: TaskId(id.to_owned()),
            state,
            completed: None,
            total: None,
            message: message.to_owned(),
        },
    });
    let _ = app.emit("mediasist://task-progress", event);
}

#[tauri::command]
pub async fn normalize_title<R: Runtime>(
    app: AppHandle<R>,
    title: String,
) -> Result<String, AppError> {
    let id = format!("title-{}", NEXT_TASK.fetch_add(1, Ordering::Relaxed));
    progress(&app, &id, 1, TaskState::Running, "Başlık işleniyor.");
    let result = crate::naming::normalize_title(&title)
        .ok_or_else(|| error(ErrorCode::InvalidInput, "Başlık geçersiz.", false));
    let (state, message) = if result.is_ok() {
        (TaskState::Succeeded, "Başlık hazır.")
    } else {
        (TaskState::Failed, "Başlık işlenemedi.")
    };
    progress(&app, &id, 2, state, message);
    result
}
