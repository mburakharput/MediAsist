use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppInfo {
    pub schema_version: u32,
    pub app_name: String,
    pub build_version: String,
    pub migration_stage: MigrationStage,
}

impl AppInfo {
    pub fn current() -> Self {
        Self {
            schema_version: 1,
            app_name: "MediAsist".to_owned(),
            build_version: env!("CARGO_PKG_VERSION").to_owned(),
            migration_stage: MigrationStage::Shell,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MigrationStage {
    Shell,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    InvalidInput,
    Io,
    Conflict,
    ExternalTool,
    Cancelled,
    Internal,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct AppError {
    pub code: ErrorCode,
    pub message: String,
    pub retryable: bool,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq, Serialize)]
#[serde(transparent)]
pub struct TaskId(pub String);

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TaskState {
    Queued,
    Running,
    Cancelled,
    Succeeded,
    Failed,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TaskProgress {
    pub task_id: TaskId,
    pub state: TaskState,
    pub completed: Option<u64>,
    pub total: Option<u64>,
    pub message: String,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct EventEnvelope<T> {
    pub schema_version: u32,
    pub event_id: String,
    pub payload: T,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(tag = "event", content = "data", rename_all = "snake_case")]
pub enum AppEvent {
    TaskProgress(EventEnvelope<TaskProgress>),
}

pub mod compatibility;

#[cfg(test)]
mod tests {
    use super::{
        AppError, AppEvent, AppInfo, ErrorCode, MigrationStage, TaskId, TaskProgress, TaskState,
    };

    #[test]
    fn app_info_round_trip_uses_versioned_camel_case_contract() {
        let info = AppInfo::current();
        let mut fixture: AppInfo =
            serde_json::from_str(include_str!("../../contracts/v1/app_info.fixture.json"))
                .expect("parse shared app-info fixture");
        // Wire-format fixture is version-independent; release version comes from Cargo.
        fixture.build_version = env!("CARGO_PKG_VERSION").to_owned();
        assert_eq!(info, fixture);

        let value = serde_json::to_value(&info).expect("serialize app info");

        assert_eq!(value["schemaVersion"], 1);
        assert_eq!(value["appName"], "MediAsist");
        assert_eq!(value["buildVersion"], env!("CARGO_PKG_VERSION"));
        assert_eq!(value["migrationStage"], "shell");
        let restored = serde_json::from_value::<AppInfo>(value).expect("deserialize app info");
        assert_eq!(restored, info);
    }

    #[test]
    fn error_and_task_contracts_use_stable_wire_names() {
        let error = AppError {
            code: ErrorCode::Conflict,
            message: "Operation was not applied.".to_owned(),
            retryable: false,
        };
        let error_json = serde_json::to_value(&error).expect("serialize error");
        assert_eq!(error_json["code"], "conflict");
        assert_eq!(error_json["retryable"], false);

        let progress = TaskProgress {
            task_id: TaskId("task-1".to_owned()),
            state: TaskState::Running,
            completed: None,
            total: None,
            message: "Analyzing".to_owned(),
        };
        let progress_json = serde_json::to_value(&progress).expect("serialize progress");
        assert_eq!(progress_json["taskId"], "task-1");
        assert_eq!(progress_json["state"], "running");
        assert!(progress_json["completed"].is_null());
        assert!(progress_json["total"].is_null());
        assert_eq!(progress_json["message"], "Analyzing");
        assert_eq!(MigrationStage::Shell, AppInfo::current().migration_stage);
    }

    #[test]
    fn task_event_matches_the_shared_versioned_fixture() {
        let event: AppEvent = serde_json::from_str(include_str!(
            "../../contracts/v1/task_progress_event.fixture.json"
        ))
        .expect("parse shared task event fixture");
        let actual = serde_json::to_value(event).expect("serialize task event");
        let expected: serde_json::Value = serde_json::from_str(include_str!(
            "../../contracts/v1/task_progress_event.fixture.json"
        ))
        .expect("parse expected task event fixture");

        assert_eq!(actual, expected);
    }
}
