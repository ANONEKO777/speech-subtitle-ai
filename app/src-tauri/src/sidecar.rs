//! Starts the Python backend, reads its `READY port=<n> token=<t>` line, and kills it, with every
//! process it started, when the window closes or the app exits.
//!
//! A build made with an installer overlay (see `build.rs`) runs the packaged backend
//! (`backend/vst-backend.exe` in the resource folder, or `backend/vst-backend` on a Mac) with the
//! bundled FFmpeg, and on a Mac the bundled whisper-cli. A developer build, from `tauri dev` or
//! `tauri build` without an overlay, runs it from the repository's virtual environment.

use serde::Serialize;
use std::ffi::OsString;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;
use tauri::{AppHandle, Emitter, Manager, Runtime};

use crate::notice::{self, Notice, Said};
use crate::platform;

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Backend {
    pub port: u16,
    pub token: String,
}

/// What the shell knows about the backend. It is never both ready and failed.
#[derive(Default)]
enum Status {
    #[default]
    Starting,
    Ready(Backend),
    /// Why the backend did not start or ended, kept for a window that was not listening when
    /// `backend-failed` was sent.
    Failed(Said),
}

/// What the shell tells a window that listens.
#[derive(Debug, PartialEq)]
enum News {
    Ready(Backend),
    Failed(Said),
}

#[derive(Default)]
struct Inner {
    status: Status,
    /// Set by `stop()`, so a backend that ends then is not started again.
    stopped: bool,
    /// The thread that follows the backend started last.
    watcher: Option<JoinHandle<()>>,
    /// How many times a backend that died after it was ready has been started again.
    restarts: u32,
    child: Option<Child>,
    #[cfg(windows)]
    job: Option<job::Job>,
}

impl Inner {
    /// Ends the backend that is held, with its children.
    fn end_backend(&mut self) {
        #[cfg(windows)]
        let job = self.job.take();
        if let Some(mut child) = self.child.take() {
            // The job is ended while the backend lives. The backend ties its programs to a job of its
            // own, which Windows closes as soon as the backend dies. They then leave this job's list
            // before they have exited, and cannot be waited on.
            #[cfg(windows)]
            match job {
                Some(job) => job.end(),
                None => kill_tree(child.id()),
            }
            #[cfg(unix)]
            crate::group::end(&mut child);
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

#[derive(Default)]
pub struct BackendState(Mutex<Inner>);

impl BackendState {
    pub fn ready(&self) -> Option<Backend> {
        match &self.0.lock().unwrap().status {
            Status::Ready(backend) => Some(backend.clone()),
            _ => None,
        }
    }

    pub fn failure(&self) -> Option<Said> {
        match &self.0.lock().unwrap().status {
            Status::Failed(said) => Some(said.clone()),
            _ => None,
        }
    }

    fn set(&self, status: Status) {
        self.0.lock().unwrap().status = status;
    }

    /// Gives the backend up: ends what is left of it, so that no process runs behind a failed state,
    /// keeps `said` for a window that does not listen yet, then tells the one that does.
    fn fail(&self, said: Said, tell: &mut impl FnMut(News)) {
        {
            let mut inner = self.0.lock().unwrap();
            inner.end_backend();
            inner.status = Status::Failed(said.clone());
        }
        tell(News::Failed(said));
    }

    /// Whether no backend process runs: the one started has exited, or none is held. A process that
    /// is starting, hung or cannot be asked about still counts as running.
    pub fn ended(&self) -> bool {
        match &mut self.0.lock().unwrap().child {
            None => true,
            Some(child) => matches!(child.try_wait(), Ok(Some(_))),
        }
    }

    /// Ends the backend and all of its children. Safe to call more than once.
    pub fn stop(&self) {
        let mut inner = self.0.lock().unwrap();
        inner.stopped = true;
        inner.end_backend();
    }

    /// Takes back `stop()`: waits for the threads that follow the stopped backend, so that none can
    /// act on the next one, then forgets that backend. False when nothing was stopped.
    fn reopen(&self) -> bool {
        if !self.0.lock().unwrap().stopped {
            return false;
        }
        // A thread that was restarting the backend can keep its successor's thread while this waits.
        loop {
            let watcher = self.0.lock().unwrap().watcher.take();
            let Some(watcher) = watcher else { break };
            let _ = watcher.join();
        }
        *self.0.lock().unwrap() = Inner::default();
        true
    }
}

/// Starts a backend again after `stop()`, for an installer that did not start after all. A backend
/// that was not stopped is left as it is.
pub fn revive<R: Runtime>(app: &AppHandle<R>) {
    if app.state::<BackendState>().reopen() {
        start(app.clone());
    }
}

/// The repository this build was made from. A build that carries its backend has none, so the path
/// on the machine that built it is never run.
#[cfg(not(ships_backend))]
fn repository() -> Option<PathBuf> {
    Some(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join(".."))
}

#[cfg(ships_backend)]
fn repository() -> Option<PathBuf> {
    None
}

/// The packaged backend and its FFmpeg, in the folders the installer puts beside the app.
#[derive(Debug, PartialEq)]
struct Packaged {
    exe: PathBuf,
    ffmpeg: PathBuf,
    /// The resource folder, when it also carries programs the backend would otherwise have to
    /// find on the machine (`runtimes/`, which only the Mac app has).
    programs: Option<PathBuf>,
}

fn packaged_in(resources: &Path) -> Option<Packaged> {
    let exe = resources.join("backend").join(platform::here::packaged_backend());
    exe.is_file().then(|| Packaged {
        exe,
        ffmpeg: resources.join("ffmpeg"),
        programs: resources.join("runtimes").is_dir().then(|| resources.to_path_buf()),
    })
}

/// What runs the backend.
#[derive(Debug, PartialEq)]
enum Source {
    Packaged(Packaged),
    /// An interpreter running the backend of a repository.
    Repository { python: PathBuf, root: PathBuf },
}

/// A developer build runs the interpreter `python` names (`VST_BACKEND_PYTHON`, which the drivers
/// set) on its repository, or else the repository's own virtual environment. A build without a
/// repository runs the backend beside it and nothing else, whatever `python` says. `Err` is the
/// program such a build lacks.
fn source(repository: Option<PathBuf>, python: Option<OsString>, resources: &Path) -> Result<Source, PathBuf> {
    let Some(root) = repository else {
        let expected = || resources.join("backend").join(platform::here::packaged_backend());
        return packaged_in(resources).map(Source::Packaged).ok_or_else(expected);
    };
    let python = python.map(PathBuf::from).unwrap_or_else(|| root.join(platform::here::venv_python()));
    Ok(Source::Repository { python, root })
}

/// The packaged backend, told where its FFmpeg and the other programs inside the app are. A
/// variable the person already set (`set`) is left as it is.
fn packaged_command(p: &Packaged, set: impl Fn(&str) -> bool) -> Command {
    let mut cmd = Command::new(&p.exe);
    if let Some(dir) = p.exe.parent() {
        cmd.current_dir(dir);
    }
    let folders = [("VST_FFMPEG_DIR", Some(&p.ffmpeg)), ("VST_BUNDLE_DIR", p.programs.as_ref())];
    for (name, folder) in folders {
        if let Some(folder) = folder.filter(|_| !set(name)) {
            cmd.env(name, folder);
        }
    }
    cmd
}

fn command<R: Runtime>(app: &AppHandle<R>) -> Result<Command, Said> {
    let resources = app.path().resource_dir().unwrap_or_default();
    let chosen = source(repository(), std::env::var_os("VST_BACKEND_PYTHON"), &resources)
        .map_err(|missing| {
            // The resource folder comes in the `\\?\` spelling, which no person reads.
            let path = missing.to_string_lossy();
            notice::BACKEND_MISSING.with(&[("path", path.trim_start_matches(r"\\?\"))])
        })?;
    let mut cmd = match chosen {
        Source::Packaged(p) => packaged_command(&p, |name| std::env::var_os(name).is_some()),
        Source::Repository { python, root } => {
            let mut cmd = Command::new(python);
            cmd.args(["-m", "backend.main"]).current_dir(root);
            cmd
        }
    };
    if let Some(dir) = std::env::var_os("VST_PROJECTS") {
        cmd.arg("--projects").arg(dir);
    }
    Ok(cmd)
}

fn parse_ready(line: &str) -> Option<Backend> {
    let rest = line.strip_prefix("READY ")?;
    let (mut port, mut token) = (None, None);
    for part in rest.split_whitespace() {
        match part.split_once('=') {
            Some(("port", v)) => port = v.parse().ok(),
            Some(("token", v)) => token = Some(v.to_string()),
            _ => {}
        }
    }
    Some(Backend { port: port?, token: token? })
}

/// Fallback when the job object could not be set up: ends the backend and the whisper and llama
/// processes below it through their parent links.
#[cfg(windows)]
fn kill_tree(pid: u32) {
    use std::os::windows::process::CommandExt;
    let _ = Command::new("taskkill")
        .args(["/PID", &pid.to_string(), "/T", "/F"])
        .creation_flags(0x0800_0000)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

/// How much of the backend's stderr is kept to explain a failed start.
const STDERR_KEEP: usize = 64 * 1024;

/// A backend that stops before it is ready names its own sentences on lines with this prefix
/// (`notice_lines` in `backend/core/notices.py`).
const NOTICE_PREFIX: &str = "VST_NOTICE ";

/// What the window shows for a backend that ended before it was ready: what it printed, without
/// the notice lines, and those notices beside it. A line that does not parse stays in the output.
fn exited_early(output: &str) -> Said {
    let mut printed = String::new();
    let mut inner = Vec::new();
    for line in output.split_inclusive('\n') {
        let sent = line.strip_prefix(NOTICE_PREFIX);
        match sent.and_then(|json| serde_json::from_str::<Notice>(json.trim_end()).ok()) {
            Some(notice) => inner.push(notice),
            None => printed.push_str(line),
        }
    }
    let mut said = notice::BACKEND_EXITED_EARLY.with(&[("detail", &printed)]);
    said.notices.extend(inner);
    said
}

/// A backend that dies after it was ready is started again this many times. The queue is on disk,
/// so a restart resumes the running item, and the page follows the new port and token.
const MAX_RESTARTS: u32 = 5;

/// A backend that ran this long since it was ready counts as healthy: its death starts the restart
/// count again, so five crashes over days of uptime do not leave it dead for good.
const HEALTHY_FOR: std::time::Duration = std::time::Duration::from_secs(10 * 60);

/// Takes `child` as the running backend. A backend that is still in the slot (one that died after
/// it was ready) is ended first, with its group, so the new one does not start beside programs
/// the old one left. A child that arrives after `stop()` is ended instead and `false` is returned.
fn adopt(inner: &mut Inner, mut child: Child) -> bool {
    if inner.stopped {
        let _ = child.kill();
        let _ = child.wait();
        return false;
    }
    #[cfg(windows)]
    {
        inner.job = job::Job::adopt(&child);
        if inner.job.is_none() {
            eprintln!("cannot put the backend in a job object; stop() will kill its process tree instead");
        }
    }
    #[cfg(unix)]
    crate::group::end_previous(&mut inner.child);
    inner.child = Some(child);
    true
}

fn announce<R: Runtime>(app: &AppHandle<R>, news: News) {
    let _ = match news {
        News::Ready(backend) => app.emit("backend-ready", backend),
        News::Failed(said) => app.emit("backend-failed", said),
    };
}

pub fn start<R: Runtime>(app: AppHandle<R>) {
    if app.state::<BackendState>().0.lock().unwrap().stopped {
        return;
    }
    let mut cmd = match command(&app) {
        Ok(cmd) => cmd,
        Err(said) => {
            app.state::<BackendState>().fail(said, &mut |news| announce(&app, news));
            return;
        }
    };
    cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    #[cfg(unix)]
    crate::group::lead_own_group(&mut cmd);
    let mut child = match cmd.spawn() {
        Ok(child) => child,
        Err(e) => {
            let said = notice::BACKEND_SPAWN_FAILED.with(&[("error", &e.to_string())]);
            app.state::<BackendState>().fail(said, &mut |news| announce(&app, news));
            return;
        }
    };
    let stdout = child.stdout.take().expect("piped");
    let stderr = child.stderr.take().expect("piped");
    if !adopt(&mut app.state::<BackendState>().0.lock().unwrap(), child) {
        return;
    }
    let tail = Arc::new(Mutex::new(Vec::<u8>::new()));
    let tail_writer = Arc::clone(&tail);
    std::thread::spawn(move || {
        let mut stderr = stderr;
        let mut chunk = [0u8; 8192];
        while let Ok(n @ 1..) = stderr.read(&mut chunk) {
            let mut kept = tail_writer.lock().unwrap();
            kept.extend_from_slice(&chunk[..n]);
            if kept.len() > STDERR_KEEP {
                let excess = kept.len() - STDERR_KEEP;
                kept.drain(..excess);
            }
        }
    });
    let handle = app.clone();
    let state = handle.state::<BackendState>();
    // Locked until the handle is kept, so the thread cannot start a successor before that.
    let mut inner = state.0.lock().unwrap();
    inner.watcher = Some(std::thread::spawn(move || {
        let again = watch(&app.state::<BackendState>(), BufReader::new(stdout), &tail, &mut |news| announce(&app, news));
        if again {
            std::thread::sleep(std::time::Duration::from_millis(500));
            start(app);
        }
    }));
}

/// Follows one backend's stdout until it ends and reports each READY line. Returns true when the
/// backend is to be started again. Otherwise it has said why not, unless the window closed.
fn watch(state: &BackendState, mut out: impl BufRead, tail: &Mutex<Vec<u8>>, tell: &mut impl FnMut(News)) -> bool {
    let mut raw = Vec::new();
    let mut ready_at = None;
    loop {
        raw.clear();
        if !matches!(out.read_until(b'\n', &mut raw), Ok(1..)) {
            break;
        }
        if let Some(backend) = parse_ready(String::from_utf8_lossy(&raw).trim_end()) {
            ready_at.get_or_insert_with(std::time::Instant::now);
            state.set(Status::Ready(backend.clone()));
            tell(News::Ready(backend));
        }
    }
    let Some(ready_at) = ready_at else {
        std::thread::sleep(std::time::Duration::from_millis(200));
        let text = String::from_utf8_lossy(&tail.lock().unwrap()).into_owned();
        state.fail(exited_early(&text), tell);
        return false;
    };
    {
        let mut inner = state.0.lock().unwrap();
        if inner.stopped {
            return false;
        }
        if ready_at.elapsed() >= HEALTHY_FOR {
            inner.restarts = 0;
        }
        if inner.restarts < MAX_RESTARTS {
            inner.restarts += 1;
            inner.status = Status::Starting;
            return true;
        }
    }
    state.fail(notice::BACKEND_STOPPED.say(), tell);
    false
}

#[cfg(windows)]
mod job {
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use std::time::Duration;
    use windows_sys::Win32::Foundation::{CloseHandle, HANDLE, WAIT_OBJECT_0};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectBasicProcessIdList,
        JobObjectExtendedLimitInformation, QueryInformationJobObject, SetInformationJobObject,
        TerminateJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_ACTIVE_PROCESS,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    use windows_sys::Win32::System::Threading::{OpenProcess, WaitForMultipleObjects, PROCESS_SYNCHRONIZE};

    /// How long the processes of a job that was told to end get to exit.
    const GONE_WITHIN: Duration = Duration::from_secs(5);

    /// A job object that kills every process in it when its handle closes, which also happens
    /// when the app is killed, so a hard-killed app leaves no backend behind.
    pub struct Job(HANDLE);

    // SAFETY: a job handle is a kernel object id that any thread may use or close.
    unsafe impl Send for Job {}

    impl Job {
        pub fn adopt(child: &Child) -> Option<Job> {
            // SAFETY: plain Win32 calls, with a live process handle owned by `child`.
            unsafe {
                let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
                if handle.is_null() {
                    return None;
                }
                let job = Job(handle);
                let assigned = job.limit(JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
                    && AssignProcessToJobObject(handle, child.as_raw_handle() as HANDLE) != 0;
                assigned.then_some(job)
            }
        }

        /// Sets the job's limits to `flags`, where a limit on active processes means one.
        fn limit(&self, flags: u32) -> bool {
            // SAFETY: a zeroed, correctly sized info struct for a live job handle.
            unsafe {
                let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
                info.BasicLimitInformation.LimitFlags = flags;
                info.BasicLimitInformation.ActiveProcessLimit = 1;
                SetInformationJobObject(
                    self.0,
                    JobObjectExtendedLimitInformation,
                    (&raw const info).cast(),
                    std::mem::size_of_val(&info) as u32,
                ) != 0
            }
        }

        /// Ends every process of the job and returns once they have exited, so that none still has
        /// a file open that an installer is about to replace.
        pub fn end(self) {
            self.end_after(|| {});
        }

        /// `end`, with `listed` run between the list of the processes to wait on and their end.
        pub fn end_after(self, listed: impl FnOnce()) {
            // From here on no process of the job can start another, so the list below is complete.
            self.limit(JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_ACTIVE_PROCESS);
            // The job stops counting a process before the process has exited, so each one is waited
            // on.
            let running: Vec<HANDLE> = self
                .processes()
                .into_iter()
                // SAFETY: opening a process by id only to wait on it.
                .map(|id| unsafe { OpenProcess(PROCESS_SYNCHRONIZE, 0, id) })
                .filter(|handle| !handle.is_null())
                .collect();
            listed();
            // SAFETY: the job handle is live until `self` is dropped, and each process handle is
            // closed once, after the wait.
            unsafe {
                TerminateJobObject(self.0, 1);
                let count = running.len() as u32;
                let within = GONE_WITHIN.as_millis() as u32;
                if count > 0 && WaitForMultipleObjects(count, running.as_ptr(), 1, within) >= WAIT_OBJECT_0 + count {
                    eprintln!("processes of the backend are still ending after {GONE_WITHIN:?}");
                }
                for handle in running {
                    CloseHandle(handle);
                }
            }
        }

        /// The ids of the processes in the job, at most 64, which is what one wait takes.
        pub fn processes(&self) -> Vec<u32> {
            #[repr(C)]
            struct List {
                assigned: u32,
                listed: u32,
                ids: [usize; 64],
            }
            // SAFETY: `List` is laid out as JOBOBJECT_BASIC_PROCESS_ID_LIST with room for 64 ids,
            // and its size is passed.
            unsafe {
                let mut list: List = std::mem::zeroed();
                let size = std::mem::size_of_val(&list) as u32;
                QueryInformationJobObject(
                    self.0,
                    JobObjectBasicProcessIdList,
                    (&raw mut list).cast(),
                    size,
                    std::ptr::null_mut(),
                );
                list.ids[..list.listed as usize].iter().map(|id| *id as u32).collect()
            }
        }
    }

    impl Drop for Job {
        fn drop(&mut self) {
            // SAFETY: the handle was created in `adopt` and is closed once.
            unsafe { CloseHandle(self.0) };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_backend_that_ends_early_sends_its_output_without_the_notice_lines_and_the_notices_beside_it() {
        let line = r#"VST_NOTICE {"code": "platform.unsupported", "params": {"system": "Linux"}, "message": "Not here."}"#;
        let said = exited_early(&format!("starting\r\n{line}\r\nerror: Not here.\r\n"));

        assert_eq!(said.message, "The backend stopped before it was ready.\nstarting\r\nerror: Not here.\r\n");
        assert_eq!(
            said.notices.iter().map(|n| n.code.as_str()).collect::<Vec<_>>(),
            ["shell.backend.exitedEarly", "platform.unsupported"]
        );
        assert_eq!(said.notices[0].message, said.message);
        assert_eq!(said.notices[1].message, "Not here.");
    }

    #[test]
    fn a_line_that_only_looks_like_a_notice_stays_in_the_output() {
        let said = exited_early("VST_NOTICE not json\n");

        assert_eq!(said.notices.len(), 1);
        assert!(said.message.ends_with("VST_NOTICE not json\n"));
    }

    const READY: &[u8] = b"READY port=5 token=t\n";

    /// Follows a backend that printed `out`, and returns whether it is to be started again and what the window was told.
    fn follow(state: &BackendState, out: &[u8], stderr: &str) -> (bool, Vec<News>) {
        let mut told = Vec::new();
        let again = watch(state, out, &Mutex::new(stderr.as_bytes().to_vec()), &mut |news| told.push(news));
        (again, told)
    }

    fn ready_backend() -> Backend {
        Backend { port: 5, token: "t".into() }
    }

    fn with_restarts(restarts: u32) -> BackendState {
        BackendState(Mutex::new(Inner { restarts, ..Inner::default() }))
    }

    #[test]
    fn a_backend_that_ends_when_the_restarts_are_used_up_is_not_ready_and_its_failure_is_kept() {
        let state = with_restarts(MAX_RESTARTS);

        let (again, told) = follow(&state, READY, "");

        assert!(!again);
        assert_eq!(state.ready(), None, "a window that reloads must not be told of a dead backend");
        assert_eq!(state.failure(), Some(notice::BACKEND_STOPPED.say()));
        assert_eq!(told, [News::Ready(ready_backend()), News::Failed(notice::BACKEND_STOPPED.say())]);
    }

    #[test]
    fn a_ready_backend_that_ends_with_a_restart_left_is_started_again_and_is_not_ready_meanwhile() {
        let state = with_restarts(MAX_RESTARTS - 1);

        let (again, told) = follow(&state, READY, "");

        assert!(again);
        assert_eq!(state.ready(), None);
        assert_eq!(state.failure(), None);
        assert_eq!(told, [News::Ready(ready_backend())]);
    }

    #[test]
    fn a_backend_that_ends_before_it_is_ready_keeps_what_it_printed_for_a_window_that_asks_late() {
        let state = BackendState::default();

        let (again, told) = follow(&state, b"starting\n", "no module");

        assert!(!again);
        assert_eq!(state.failure(), Some(exited_early("no module")));
        assert_eq!(told, [News::Failed(exited_early("no module"))]);
    }

    #[test]
    fn a_backend_the_shell_gives_up_leaves_no_process_behind() {
        let state = with_restarts(MAX_RESTARTS);
        assert!(adopt(&mut state.0.lock().unwrap(), long_lived().spawn().unwrap()));

        follow(&state, READY, "");

        assert!(state.0.lock().unwrap().child.is_none(), "its stdout ended, and it was still running");
    }

    #[test]
    fn a_backend_that_is_ready_again_clears_the_failure() {
        let state = BackendState::default();
        state.fail(notice::BACKEND_STOPPED.say(), &mut |_| {});

        state.set(Status::Ready(ready_backend()));

        assert_eq!(state.failure(), None);
        assert_eq!(state.ready(), Some(ready_backend()));
    }

    #[test]
    fn a_backend_that_ends_because_the_window_closed_is_not_a_failure() {
        let state = BackendState::default();
        state.stop();

        let (again, told) = follow(&state, READY, "");

        assert!(!again);
        assert_eq!(state.failure(), None);
        assert_eq!(told, [News::Ready(ready_backend())]);
    }

    fn long_lived() -> Command {
        #[cfg(unix)]
        let mut cmd = {
            let mut cmd = Command::new("sh");
            cmd.args(["-c", "sleep 60 & echo up; wait"]);
            crate::group::lead_own_group(&mut cmd);
            cmd
        };
        #[cfg(windows)]
        let mut cmd = {
            let mut cmd = Command::new("ping");
            cmd.args(["-n", "60", "127.0.0.1"]);
            cmd
        };
        cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null());
        cmd
    }

    impl BackendState {
        /// A state that holds a running process, for the tests of what stops it.
        pub(crate) fn holding_a_process() -> BackendState {
            let state = BackendState::default();
            assert!(adopt(&mut state.0.lock().unwrap(), long_lived().spawn().unwrap()));
            state
        }

        pub(crate) fn held_process(&self) -> Option<u32> {
            self.0.lock().unwrap().child.as_ref().map(Child::id)
        }
    }

    /// Handles on running processes, taken before they are told to end.
    #[cfg(windows)]
    struct Watched(Vec<windows_sys::Win32::Foundation::HANDLE>);

    #[cfg(windows)]
    impl Watched {
        fn new(ids: &[u32]) -> Watched {
            use windows_sys::Win32::System::Threading::{OpenProcess, PROCESS_SYNCHRONIZE};
            // SAFETY: opening a process by id only to wait on it.
            let handles: Vec<_> = ids.iter().map(|id| unsafe { OpenProcess(PROCESS_SYNCHRONIZE, 0, *id) }).collect();
            assert!(handles.iter().all(|handle| !handle.is_null()), "a program ended before it was watched");
            Watched(handles)
        }

        fn running(&self) -> usize {
            use windows_sys::Win32::Foundation::WAIT_OBJECT_0;
            use windows_sys::Win32::System::Threading::WaitForSingleObject;
            // SAFETY: each handle is open until `self` is dropped.
            self.0.iter().filter(|handle| unsafe { WaitForSingleObject(**handle, 0) } != WAIT_OBJECT_0).count()
        }
    }

    #[cfg(windows)]
    impl Drop for Watched {
        fn drop(&mut self) {
            for handle in &self.0 {
                // SAFETY: each handle came from `OpenProcess` and is closed once.
                unsafe { windows_sys::Win32::Foundation::CloseHandle(*handle) };
            }
        }
    }

    /// A backend that started eight programs, as the real one starts whisper, llama and FFmpeg.
    #[cfg(windows)]
    #[test]
    fn stop_returns_once_every_program_the_backend_started_is_gone() {
        use std::os::windows::process::CommandExt;
        let ping = "ping -n 60 127.0.0.1 >nul";
        let mut cmd = Command::new("cmd");
        cmd.raw_arg(format!("/c {}{ping}", format!("start /b {ping} & ").repeat(7)));
        cmd.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        let state = BackendState::default();
        assert!(adopt(&mut state.0.lock().unwrap(), cmd.spawn().unwrap()));
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(20);
        let ids = loop {
            let ids = state.0.lock().unwrap().job.as_ref().expect("a job").processes();
            if ids.len() == 9 || std::time::Instant::now() >= deadline {
                break ids;
            }
            std::thread::sleep(std::time::Duration::from_millis(20));
        };
        let watched = Watched::new(&ids);

        state.stop();

        assert_eq!(ids.len(), 9, "cmd and its eight programs");
        assert_eq!(watched.running(), 0, "programs of the backend still ran when stop() returned");
    }

    /// The folder in which a stand-in backend says what it started. The `stand_in_` tests below are
    /// its parts: each is run by this test program, started again, and does nothing without it.
    #[cfg(windows)]
    const STAND_IN: &str = "VST_TEST_STAND_IN";

    /// This test program again, running only the part `name`. Each part starts only the next one.
    #[cfg(windows)]
    fn part(name: &str) -> Command {
        let mut cmd = Command::new(std::env::current_exe().unwrap());
        cmd.args([&format!("sidecar::tests::{name}"), "--exact", "--ignored"]);
        cmd.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        cmd
    }

    #[cfg(windows)]
    fn wait_for(file: &Path) {
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(60);
        while !file.exists() {
            assert!(std::time::Instant::now() < deadline, "{} never appeared", file.display());
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
    }

    /// As a venv's `python.exe` does: starts the interpreter in a job that ends with the launcher.
    #[cfg(windows)]
    #[test]
    #[ignore = "a part of the stand-in backend"]
    fn stand_in_launcher() {
        if std::env::var_os(STAND_IN).is_none() {
            return;
        }
        let mut interpreter = part("stand_in_backend").spawn().unwrap();
        let _tied = job::Job::adopt(&interpreter).expect("a job");
        let _ = interpreter.wait();
    }

    /// As the backend does with whisper, llama and FFmpeg: starts programs, each tied to a job that
    /// Windows closes when this process dies.
    #[cfg(windows)]
    #[test]
    #[ignore = "a part of the stand-in backend"]
    fn stand_in_backend() {
        let Some(dir) = std::env::var_os(STAND_IN).map(PathBuf::from) else { return };
        let programs: Vec<Child> = (0..3).map(|_| part("stand_in_program").spawn().unwrap()).collect();
        let _tied: Vec<_> = programs.iter().map(|p| job::Job::adopt(p).expect("a job")).collect();
        for program in &programs {
            wait_for(&dir.join(program.id().to_string()));
        }
        let ids: Vec<String> = programs.iter().map(|p| p.id().to_string()).collect();
        std::fs::write(dir.join("ids.part"), ids.join(" ")).unwrap();
        std::fs::rename(dir.join("ids.part"), dir.join("ids")).unwrap();
        std::thread::sleep(std::time::Duration::from_secs(60));
    }

    /// A program with enough memory that Windows takes a while to end it, as it does a model server.
    #[cfg(windows)]
    #[test]
    #[ignore = "a part of the stand-in backend"]
    fn stand_in_program() {
        let Some(dir) = std::env::var_os(STAND_IN).map(PathBuf::from) else { return };
        let mut held = vec![0u8; 400 << 20];
        for page in held.chunks_mut(4096) {
            page[0] = 1;
        }
        std::fs::write(dir.join(std::process::id().to_string()), "").unwrap();
        std::thread::sleep(std::time::Duration::from_secs(60));
        std::hint::black_box(&held);
    }

    /// The backend's own job closes when the backend dies, so `stop()` must end the shell's job
    /// first. Run for a backend of one process, as packaged, and for one below a launcher.
    #[cfg(windows)]
    #[test]
    fn stop_returns_once_the_programs_the_backend_tied_to_itself_are_gone() {
        for first in ["stand_in_backend", "stand_in_launcher"] {
            let dir = std::env::temp_dir().join(format!("vst-{first}-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            std::fs::create_dir_all(&dir).unwrap();
            let state = BackendState::default();
            assert!(adopt(&mut state.0.lock().unwrap(), part(first).env(STAND_IN, &dir).spawn().unwrap()));
            wait_for(&dir.join("ids"));
            let ids: Vec<u32> = std::fs::read_to_string(dir.join("ids")).unwrap().split(' ').map(|id| id.parse().unwrap()).collect();
            let watched = Watched::new(&ids);

            state.stop();

            let running = watched.running();
            let _ = std::fs::remove_dir_all(&dir);
            assert_eq!(ids.len(), 3);
            assert_eq!(running, 0, "{first}: programs the backend tied to itself still ran when stop() returned");
        }
    }

    /// A program that starts after the list is made would not be waited on.
    #[cfg(windows)]
    #[test]
    fn no_program_of_the_backend_can_start_another_once_those_to_wait_on_are_listed() {
        use std::io::Write;
        // A backend that does what it is told on its stdin, so it can be told to start a program.
        let mut cmd = Command::new("cmd");
        cmd.args(["/d", "/q"]).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        let mut backend = cmd.spawn().unwrap();
        let mut told = backend.stdin.take().unwrap();
        // Bytes, because cmd writes in the code page of the machine.
        let mut says = BufReader::new(backend.stdout.take().unwrap())
            .split(b'\n')
            .map_while(Result::ok)
            .map(|line| String::from_utf8_lossy(&line).trim_end().to_string());
        let job = job::Job::adopt(&backend).expect("a job");
        let mut answer = None;

        job.end_after(|| {
            writeln!(told, "ping -n 1 127.0.0.1 >nul && echo it-started || echo it-was-refused").unwrap();
            answer = says.find(|line| line.ends_with("it-started") || line.ends_with("it-was-refused"));
        });

        let _ = backend.wait();
        let answer = answer.expect("cmd answered");
        assert!(answer.ends_with("it-was-refused"), "{answer}");
    }

    #[test]
    fn a_backend_started_again_after_a_stop_has_all_its_restarts() {
        let state = with_restarts(MAX_RESTARTS);
        state.stop();
        assert!(state.reopen());

        let (again, _) = follow(&state, READY, "");

        assert!(again);
    }

    #[test]
    fn a_reopened_backend_hears_nothing_more_from_the_threads_of_the_stopped_one() {
        let state = Arc::new(BackendState::holding_a_process());
        state.set(Status::Ready(Backend { port: 1, token: "t".into() }));
        // As after a stop during a restart: the thread keeps a successor's thread, and that one reports late.
        let late = Arc::clone(&state);
        let first = std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_millis(200));
            let later = Arc::clone(&late);
            late.0.lock().unwrap().watcher = Some(std::thread::spawn(move || {
                std::thread::sleep(std::time::Duration::from_millis(200));
                later.set(Status::Failed(notice::BACKEND_STOPPED.say()));
            }));
        });
        state.0.lock().unwrap().watcher = Some(first);
        state.stop();

        assert!(state.reopen());

        std::thread::sleep(std::time::Duration::from_millis(500));
        assert_eq!(state.failure(), None);
        assert!(state.ready().is_none(), "the stopped backend's address is gone");
        assert!(adopt(&mut state.0.lock().unwrap(), long_lived().spawn().unwrap()), "a new backend is taken");
        state.stop();
    }

    #[test]
    fn a_backend_that_was_not_stopped_is_not_reopened() {
        let state = BackendState::holding_a_process();
        state.set(Status::Ready(Backend { port: 1, token: "t".into() }));

        assert!(!state.reopen());

        assert!(!state.ended());
        assert_eq!(state.ready().map(|b| b.port), Some(1));
        state.stop();
    }

    #[test]
    fn a_child_that_arrives_after_stop_is_ended_and_not_kept() {
        let mut inner = Inner { stopped: true, ..Inner::default() };
        let child = long_lived().spawn().unwrap();

        assert!(!adopt(&mut inner, child));
        assert!(inner.child.is_none());
    }

    #[test]
    fn a_new_child_takes_the_slot() {
        let mut inner = Inner::default();
        let child = long_lived().spawn().unwrap();
        let pid = child.id();

        assert!(adopt(&mut inner, child));
        assert_eq!(inner.child.as_ref().map(Child::id), Some(pid));
        let mut kept = inner.child.take().unwrap();
        let _ = kept.kill();
        let _ = kept.wait();
    }

    #[test]
    fn the_backend_counts_as_ended_only_once_its_process_has_exited_or_none_is_held() {
        let state = BackendState::default();
        assert!(state.ended(), "no process is held");

        assert!(adopt(&mut state.0.lock().unwrap(), long_lived().spawn().unwrap()));
        assert!(!state.ended(), "it runs, and has not said it is ready");

        state.0.lock().unwrap().child.as_mut().unwrap().kill().unwrap();
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(10);
        while !state.ended() && std::time::Instant::now() < deadline {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(state.ended(), "the process exited and is still held, as before a restart");

        state.stop();
        assert!(state.ended(), "stopped");
    }

    #[cfg(unix)]
    #[test]
    fn adopting_a_new_backend_ends_the_group_of_the_one_it_replaces() {
        let mut old = long_lived().spawn().unwrap();
        let mut up = [0u8; 3];
        old.stdout.take().unwrap().read_exact(&mut up).unwrap();
        let group = old.id() as libc::pid_t;
        let _ = old.kill();
        let mut inner = Inner { child: Some(old), ..Inner::default() };
        // SAFETY: signal 0 only checks that the group can be signalled.
        let exists = |g| unsafe { libc::killpg(g, 0) == 0 };
        assert!(exists(group), "the old leader died but its sleep must still be there");

        let new = long_lived().spawn().unwrap();
        let new_pid = new.id();
        assert!(adopt(&mut inner, new));

        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(5);
        while exists(group) && std::time::Instant::now() < deadline {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(!exists(group), "the replaced backend left programs of its group running");
        assert_eq!(inner.child.as_ref().map(Child::id), Some(new_pid));
        let mut kept = inner.child.take().unwrap();
        crate::group::end(&mut kept);
        let _ = kept.wait();
    }

    /// A resource folder, with the packaged backend in it when `filled`.
    fn resources(name: &str, filled: bool) -> PathBuf {
        let resources = std::env::temp_dir().join(format!("vst-{name}-{}", std::process::id()));
        let backend = resources.join("backend");
        std::fs::create_dir_all(&backend).unwrap();
        if filled {
            std::fs::write(backend.join(platform::here::packaged_backend()), b"x").unwrap();
        }
        resources
    }

    #[test]
    fn a_build_that_carries_its_backend_runs_it_whatever_the_environment_names() {
        let resources = resources("packaged", true);

        let chosen = source(None, Some("custom-python".into()), &resources);
        std::fs::remove_dir_all(&resources).unwrap();

        let exe = resources.join("backend").join(platform::here::packaged_backend());
        assert_eq!(chosen, Ok(Source::Packaged(Packaged { exe, ffmpeg: resources.join("ffmpeg"), programs: None })));
    }

    #[test]
    fn a_resource_folder_with_runtimes_is_named_to_the_backend_as_carrying_programs() {
        let resources = std::env::temp_dir().join(format!("vst-carries-{}", std::process::id()));
        std::fs::create_dir_all(resources.join("backend")).unwrap();
        std::fs::create_dir_all(resources.join("runtimes")).unwrap();
        std::fs::write(resources.join("backend").join(platform::here::packaged_backend()), b"x").unwrap();

        let found = packaged_in(&resources).unwrap();
        std::fs::remove_dir_all(&resources).unwrap();

        assert_eq!(found.programs, Some(resources));
    }

    fn envs(cmd: &Command) -> Vec<(String, PathBuf)> {
        cmd.get_envs()
            .filter_map(|(name, value)| Some((name.to_string_lossy().into_owned(), PathBuf::from(value?))))
            .collect()
    }

    fn mac_app(programs: Option<PathBuf>) -> Packaged {
        Packaged { exe: PathBuf::from("res/backend/vst-backend"), ffmpeg: PathBuf::from("res/ffmpeg"), programs }
    }

    #[test]
    fn the_packaged_backend_is_told_where_ffmpeg_and_the_programs_are() {
        let told = envs(&packaged_command(&mac_app(Some("res".into())), |_| false));

        assert_eq!(told, [("VST_BUNDLE_DIR".to_string(), PathBuf::from("res")), ("VST_FFMPEG_DIR".to_string(), PathBuf::from("res/ffmpeg"))]);
    }

    #[test]
    fn an_app_without_programs_names_only_its_ffmpeg_as_the_windows_one_always_did() {
        let told = envs(&packaged_command(&mac_app(None), |_| false));

        assert_eq!(told, [("VST_FFMPEG_DIR".to_string(), PathBuf::from("res/ffmpeg"))]);
    }

    #[test]
    fn a_variable_the_person_set_is_not_replaced() {
        let told = envs(&packaged_command(&mac_app(Some("res".into())), |name| name == "VST_FFMPEG_DIR"));

        assert_eq!(told, [("VST_BUNDLE_DIR".to_string(), PathBuf::from("res"))]);
        assert!(envs(&packaged_command(&mac_app(Some("res".into())), |_| true)).is_empty());
    }

    #[test]
    fn a_build_that_lacks_its_backend_names_it_and_runs_nothing_else() {
        let resources = resources("lacking", false);

        let chosen = source(None, Some("custom-python".into()), &resources);
        std::fs::remove_dir_all(&resources).unwrap();

        assert_eq!(chosen, Err(resources.join("backend").join(platform::here::packaged_backend())));
    }

    #[test]
    fn a_developer_build_runs_its_virtual_environment_even_beside_a_packaged_backend() {
        let resources = resources("developer", true);
        let root = PathBuf::from("repo");

        let chosen = source(Some(root.clone()), None, &resources);
        std::fs::remove_dir_all(&resources).unwrap();

        assert_eq!(chosen, Ok(Source::Repository { python: root.join(platform::here::venv_python()), root }));
    }

    #[test]
    fn in_a_developer_build_an_explicit_python_beats_the_virtual_environment() {
        let chosen = source(Some("repo".into()), Some("custom-python".into()), Path::new("nowhere"));

        assert_eq!(chosen, Ok(Source::Repository { python: "custom-python".into(), root: "repo".into() }));
    }

    #[test]
    fn this_build_of_the_tests_has_the_repository_it_was_made_from() {
        assert!(repository().is_some_and(|root| root.join("backend").join("main.py").is_file()));
    }
}
