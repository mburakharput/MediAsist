use std::{
    io::{self, Read},
    os::windows::process::CommandExt,
    process::{ChildStdout, Command, ExitStatus, Stdio},
    sync::{Arc, atomic::{AtomicBool, Ordering}},
    thread,
    time::{Duration, Instant},
};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug)]
pub enum ToolProcessError {
    Io(io::Error),
    Cancelled,
    Timeout,
    OutputLimit,
    Failed(ExitStatus),
    Reader,
}

#[derive(Debug)]
pub(crate) struct ToolOutput {
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

fn read_bounded(
    stream: impl Read,
    limit: usize,
    exceeded: &AtomicBool,
) -> Result<Vec<u8>, ToolProcessError> {
    let mut output = Vec::new();
    stream.take((limit as u64).saturating_add(1))
        .read_to_end(&mut output).map_err(ToolProcessError::Io)?;
    if output.len() > limit {
        exceeded.store(true, Ordering::Release);
        return Err(ToolProcessError::OutputLimit);
    }
    Ok(output)
}

/// Runs an already checked executable with bounded stdout and stderr.
pub(crate) fn run(
    command: Command,
    timeout: Duration,
    stream_limit: usize,
    cancel: &AtomicBool,
) -> Result<ToolOutput, ToolProcessError> {
    let (stdout, stderr) = run_with_stdout(command, timeout, stream_limit, cancel, move |stream, exceeded| {
        read_bounded(stream, stream_limit, exceeded)
    })?;
    Ok(ToolOutput { stdout, stderr })
}

/// Keeps cancellation and deadline monitoring active while a worker consumes stdout.
pub(crate) fn run_with_stdout<T: Send + 'static>(
    mut command: Command,
    timeout: Duration,
    stderr_limit: usize,
    cancel: &AtomicBool,
    read_stdout: impl FnOnce(ChildStdout, &AtomicBool) -> Result<T, ToolProcessError> + Send + 'static,
) -> Result<(T, Vec<u8>), ToolProcessError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(ToolProcessError::Cancelled);
    }
    let started = Instant::now();
    let mut child = command.creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped())
        .spawn().map_err(ToolProcessError::Io)?;
    let stdout = child.stdout.take().expect("configured stdout");
    let stderr = child.stderr.take().expect("configured stderr");
    let exceeded = Arc::new(AtomicBool::new(false));
    let output = {
        let flag = exceeded.clone();
        thread::spawn(move || read_stdout(stdout, &flag))
    };
    let diagnostics = {
        let flag = exceeded.clone();
        thread::spawn(move || read_bounded(stderr, stderr_limit, &flag))
    };
    let outcome = loop {
        if cancel.load(Ordering::Relaxed) {
            break Err(ToolProcessError::Cancelled);
        }
        if exceeded.load(Ordering::Acquire) {
            break Err(ToolProcessError::OutputLimit);
        }
        if started.elapsed() >= timeout {
            break Err(ToolProcessError::Timeout);
        }
        match child.try_wait() {
            Ok(Some(status)) if output.is_finished() && diagnostics.is_finished() => break Ok(status),
            Err(error) => break Err(ToolProcessError::Io(error)),
            _ => thread::sleep(Duration::from_millis(5)),
        }
    };
    let status = match outcome {
        Ok(status) => status,
        Err(error) => {
            let _ = child.kill();
            let _ = child.wait();
            return Err(error);
        }
    };
    let stdout = output.join().map_err(|_| ToolProcessError::Reader)??;
    let stderr = diagnostics.join().map_err(|_| ToolProcessError::Reader)??;
    if !status.success() {
        return Err(ToolProcessError::Failed(status));
    }
    Ok((stdout, stderr))
}

#[cfg(test)]
mod tests {
    use super::*;

    // Use the Rust test executable itself as the isolated child, not Python or a shell.
    const CHILD_MODE: &str = "MEDIASIST_PROCESS_TEST_CHILD";

    fn child(mode: &str) -> Command {
        let mut command = Command::new(std::env::current_exe().expect("test executable"));
        command.args(["--exact", "media::process::tests::process_child_fixture", "--ignored", "--nocapture"])
            .env(CHILD_MODE, mode);
        command
    }

    #[test]
    #[ignore = "internal Rust child-process fixture; invoked by process tests"]
    fn process_child_fixture() {
        match std::env::var(CHILD_MODE).as_deref() {
            Ok("streams") => { println!("mediasist-test-out"); eprintln!("mediasist-test-err"); }
            Ok("large") => println!("{}", "x".repeat(2_000_000)),
            Ok("exit7") => std::process::exit(7),
            Ok("sleep") => thread::sleep(Duration::from_secs(30)),
            _ => {}, // harmless if the test is invoked directly
        }
    }

    #[test]
    fn captures_streams_and_enforces_output_limit_and_exit_status() {
        let cancel = AtomicBool::new(false);
        let timeout = Duration::from_secs(5);
        let output = run(child("streams"), timeout, 4096, &cancel).unwrap();
        assert!(String::from_utf8_lossy(&output.stdout).contains("mediasist-test-out"));
        assert!(String::from_utf8_lossy(&output.stderr).contains("mediasist-test-err"));
        assert!(matches!(
            run(child("large"), timeout, 4096, &cancel),
            Err(ToolProcessError::OutputLimit)
        ));
        assert!(matches!(
            run(child("exit7"), timeout, 4096, &cancel),
            Err(ToolProcessError::Failed(status)) if status.code() == Some(7)
        ));
    }

    #[test]
    fn stops_long_process_on_timeout_or_cancellation() {
        let cancel = AtomicBool::new(false);
        let script = "sleep";
        assert!(matches!(
            run(child(script), Duration::from_millis(100), 4096, &cancel),
            Err(ToolProcessError::Timeout)
        ));
        thread::scope(|scope| {
            scope.spawn(|| {
                thread::sleep(Duration::from_millis(150));
                cancel.store(true, Ordering::Relaxed);
            });
            assert!(matches!(
                run(child(script), Duration::from_secs(5), 4096, &cancel),
                Err(ToolProcessError::Cancelled)
            ));
        });
    }
}
