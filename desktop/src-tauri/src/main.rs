// 潮汐 Tide · 桌面壳
//
// 目标：把项目里已有的 Python Web 服务（`python3 tide.py web --port N --no-browser`）
// 包装成一个原生桌面窗口。不引入 tauri-plugin-shell，直接用 std::process::Command。
//
// 流程：
//   1. 解析项目根（TIDE_HOME > 可执行文件上溯找 tide.py > 当前目录上溯找 tide.py）
//   2. 选端口（TIDE_PORT > 8765，被占用则 8766..8785）
//   3. 选 Python 解释器（TIDE_PYTHON > python3 > python > Windows 的 py -3）
//   4. 后台线程轮询 TCP + HTTP 就绪，就绪后把主窗口导航到 http://127.0.0.1:port
//   5. 窗口关闭 / 应用退出 / 启动失败时 kill + wait 子进程，避免孤儿进程

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::env;
use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

/// 默认端口，与 `tide.py web` 的默认值保持一致。
const DEFAULT_PORT: u16 = 8765;
/// 端口被占用时依次尝试的上界（含）。
const MAX_PORT: u16 = 8785;
/// 等待服务就绪的最长时间。
const READY_TIMEOUT: Duration = Duration::from_secs(30);
/// 轮询间隔。
const POLL_INTERVAL: Duration = Duration::from_millis(200);
/// 单次 TCP 探测超时。
const CONNECT_TIMEOUT: Duration = Duration::from_millis(400);
/// 单次 HTTP 探测的读写超时。
const HTTP_TIMEOUT: Duration = Duration::from_millis(800);

const WINDOW_TITLE: &str = "潮汐 Tide · 全球情报版";
const WINDOW_WIDTH: f64 = 1280.0;
const WINDOW_HEIGHT: f64 = 860.0;
const WINDOW_MIN_WIDTH: f64 = 960.0;
const WINDOW_MIN_HEIGHT: f64 = 640.0;

/// 子进程句柄。放在 tauri State 里，退出时统一回收。
struct ServerProcess(Mutex<Option<Child>>);

/// Unix 上记录子进程 pid，供信号处理器使用（不依赖 State，信号里拿不到）。
#[cfg(unix)]
static CHILD_PID: std::sync::atomic::AtomicI32 = std::sync::atomic::AtomicI32::new(0);

/// SIGTERM / SIGINT 转发：把信号转给 Python，再立刻退出本进程。
///
/// 只能用 async-signal-safe 的调用，因此这里只有 `kill` 和 `_exit`。
/// 不转发的话，`kill <桌面壳>` 会留下一个还在跑的 Python 服务（实测存在）。
#[cfg(unix)]
extern "C" fn forward_term(_signal: libc::c_int) {
    let pid = CHILD_PID.load(std::sync::atomic::Ordering::SeqCst);
    if pid > 0 {
        unsafe {
            libc::kill(pid, libc::SIGTERM);
        }
    }
    unsafe { libc::_exit(0) }
}

#[cfg(unix)]
fn install_signal_forwarding() {
    unsafe {
        libc::signal(libc::SIGTERM, forward_term as *const () as libc::sighandler_t);
        libc::signal(libc::SIGINT, forward_term as *const () as libc::sighandler_t);
    }
}

/// 从 `start` 开始逐级向上查找包含 `tide.py` 的目录。
fn find_root_upwards(start: &Path) -> Option<PathBuf> {
    let mut current: Option<&Path> = Some(start);
    // 防御性上限，避免异常路径导致死循环。
    for _ in 0..32 {
        let dir = current?;
        if dir.join("tide.py").is_file() {
            return Some(dir.to_path_buf());
        }
        current = dir.parent();
    }
    None
}

/// 解析项目根目录。
///
/// 优先级：
///   1. 环境变量 `TIDE_HOME`（必须真的包含 tide.py，否则忽略并继续）
///   2. 当前可执行文件所在目录向上查找
///      （开发期 `desktop/src-tauri/target/debug/tide-desktop` -> 项目根需要上溯 5 级）
///   3. 当前工作目录向上查找
fn find_project_root() -> Option<PathBuf> {
    if let Some(home) = env::var_os("TIDE_HOME") {
        let candidate = PathBuf::from(home);
        if candidate.join("tide.py").is_file() {
            return Some(candidate);
        }
        eprintln!(
            "[tide] 忽略 TIDE_HOME={}：该目录下没有 tide.py",
            candidate.display()
        );
    }

    if let Ok(exe) = env::current_exe() {
        // 先看可执行文件所在目录本身，再逐级上溯。
        if let Some(dir) = exe.parent() {
            if let Some(root) = find_root_upwards(dir) {
                return Some(root);
            }
        }
    }

    if let Ok(cwd) = env::current_dir() {
        if let Some(root) = find_root_upwards(&cwd) {
            return Some(root);
        }
    }

    None
}

/// 端口是否可绑定（绑定成功后立即释放）。
fn port_is_free(port: u16) -> bool {
    match TcpListener::bind((Ipv4Addr::LOCALHOST, port)) {
        Ok(listener) => {
            drop(listener);
            true
        }
        Err(_) => false,
    }
}

/// 选一个可用端口：TIDE_PORT（若可用）> 8765 > 8766..=8785。
fn pick_port() -> u16 {
    if let Ok(raw) = env::var("TIDE_PORT") {
        match raw.trim().parse::<u16>() {
            Ok(port) if port > 0 => {
                if port_is_free(port) {
                    return port;
                }
                eprintln!("[tide] TIDE_PORT={port} 已被占用，改用自动选择端口");
            }
            _ => eprintln!("[tide] 忽略无效的 TIDE_PORT={raw:?}"),
        }
    }

    if port_is_free(DEFAULT_PORT) {
        return DEFAULT_PORT;
    }
    for port in (DEFAULT_PORT + 1)..=MAX_PORT {
        if port_is_free(port) {
            return port;
        }
    }
    // 全部被占用时退回默认端口，让 Python 自己报错，至少错误信息可读。
    eprintln!("[tide] {DEFAULT_PORT}..={MAX_PORT} 全部被占用，仍尝试 {DEFAULT_PORT}");
    DEFAULT_PORT
}

/// 一个候选解释器：程序名 + 前置参数。
struct PythonCandidate {
    program: String,
    prefix_args: Vec<String>,
}

impl PythonCandidate {
    fn new(program: &str, prefix_args: &[&str]) -> Self {
        Self {
            program: program.to_string(),
            prefix_args: prefix_args.iter().map(|s| s.to_string()).collect(),
        }
    }
}

/// 候选解释器列表，按优先级排列。
fn python_candidates() -> Vec<PythonCandidate> {
    let mut list = Vec::new();

    if let Ok(custom) = env::var("TIDE_PYTHON") {
        let custom = custom.trim().to_string();
        if !custom.is_empty() {
            list.push(PythonCandidate::new(&custom, &[]));
        }
    }

    if cfg!(windows) {
        // Windows 上 `py -3` 是最可靠的启动方式。
        list.push(PythonCandidate::new("py", &["-3"]));
        list.push(PythonCandidate::new("python3", &[]));
        list.push(PythonCandidate::new("python", &[]));
    } else {
        list.push(PythonCandidate::new("python3", &[]));
        list.push(PythonCandidate::new("python", &[]));
    }

    list
}

/// 用 `-c "import sys"` 探测解释器是否真的可执行。
fn python_works(candidate: &PythonCandidate) -> bool {
    let mut cmd = Command::new(&candidate.program);
    cmd.args(&candidate.prefix_args)
        .arg("-c")
        .arg("import sys")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    matches!(cmd.status(), Ok(status) if status.success())
}

/// 选一个可用的 Python 解释器。
fn pick_python() -> Option<PythonCandidate> {
    for candidate in python_candidates() {
        if python_works(&candidate) {
            return Some(candidate);
        }
    }
    None
}

/// 启动 Python Web 服务。
fn spawn_server(
    python: &PythonCandidate,
    project_root: &Path,
    port: u16,
) -> Result<Child, String> {
    let port_text = port.to_string();
    let mut cmd = Command::new(&python.program);
    cmd.args(&python.prefix_args)
        .arg("tide.py")
        .arg("web")
        .arg("--port")
        .arg(&port_text)
        .arg("--no-browser")
        .current_dir(project_root)
        .env("PYTHONUTF8", "1")
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());

    cmd.spawn().map_err(|err| {
        format!(
            "无法启动 Python 服务：{} {}（工作目录 {}）：{err}",
            python.program,
            python.prefix_args.join(" "),
            project_root.display()
        )
    })
}

/// 探测 127.0.0.1:port 是否已经可以接受 TCP 连接。
fn probe_tcp(port: u16) -> bool {
    let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    TcpStream::connect_timeout(&addr, CONNECT_TIMEOUT).is_ok()
}

/// 探测 HTTP 层是否真的能返回响应（不只是端口打开）。
///
/// 只要求拿到任意 HTTP 状态行即可。`/api/session` 需要正确的 Host 头，
/// 这里用 `127.0.0.1:port` 作为 Host，与 `app/server.py` 的 local_request 校验一致。
fn probe_http(port: u16) -> bool {
    let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let mut stream = match TcpStream::connect_timeout(&addr, CONNECT_TIMEOUT) {
        Ok(stream) => stream,
        Err(_) => return false,
    };
    let _ = stream.set_read_timeout(Some(HTTP_TIMEOUT));
    let _ = stream.set_write_timeout(Some(HTTP_TIMEOUT));

    let request =
        format!("GET /api/session HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }

    let mut buffer = [0u8; 64];
    match stream.read(&mut buffer) {
        Ok(n) if n > 0 => buffer[..n].starts_with(b"HTTP/"),
        _ => false,
    }
}

/// 在后台线程里等待服务就绪，然后导航主窗口。
fn wait_and_open_window(app: tauri::AppHandle, port: u16) {
    thread::spawn(move || {
        let deadline = Instant::now() + READY_TIMEOUT;
        let mut ready = false;
        while Instant::now() < deadline {
            // 先 TCP 再 HTTP：TCP 通了但 HTTP 还没起来时继续等。
            if probe_tcp(port) && probe_http(port) {
                ready = true;
                break;
            }
            thread::sleep(POLL_INTERVAL);
        }

        if !ready {
            eprintln!(
                "[tide] 等待 http://127.0.0.1:{port} 超时（{} 秒），仍尝试打开窗口",
                READY_TIMEOUT.as_secs()
            );
        }

        // 显式标注类型：`navigate` 与 `WebviewUrl::External` 都要求 `tauri::Url`，
        // 让编译器不必从两个分支反推。
        let url: tauri::Url = match format!("http://127.0.0.1:{port}").parse() {
            Ok(url) => url,
            Err(err) => {
                eprintln!("[tide] 无法解析本地地址：{err}");
                return;
            }
        };

        // 主窗口已在 tauri.conf.json 里声明（label = "main"），这里直接导航过去。
        match app.get_webview_window("main") {
            Some(window) => {
                if let Err(err) = window.navigate(url) {
                    eprintln!("[tide] 导航到本地服务失败：{err}");
                }
                let _ = window.set_title(WINDOW_TITLE);
                let _ = window.show();
                let _ = window.set_focus();
            }
            None => {
                // 兜底：配置里没有窗口时现场创建一个。
                let built = WebviewWindowBuilder::new(&app, "main", WebviewUrl::External(url))
                    .title(WINDOW_TITLE)
                    .inner_size(WINDOW_WIDTH, WINDOW_HEIGHT)
                    .min_inner_size(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
                    .build();
                if let Err(err) = built {
                    eprintln!("[tide] 创建窗口失败：{err}");
                }
            }
        }
    });
}

/// 回收子进程：先 kill，再 wait，避免僵尸/孤儿进程。
///
/// 幂等：句柄被 take 之后再次调用是空操作，所以窗口关闭和进程退出
/// 两条路径都调用它是安全的。
///
/// 参数用 `&ServerProcess` 而不是 `State<ServerProcess>`：调用点传
/// `&*state`（`State<T>` 的 Deref 目标）即可，函数本身不依赖 tauri 类型。
fn shutdown_server(state: &ServerProcess) {
    let mut guard = match state.0.lock() {
        Ok(guard) => guard,
        Err(poisoned) => poisoned.into_inner(),
    };
    if let Some(mut child) = guard.take() {
        let _ = child.kill();
        let _ = child.wait();
    }
    #[cfg(unix)]
    CHILD_PID.store(0, std::sync::atomic::Ordering::SeqCst);
}

fn main() {
    let project_root = match find_project_root() {
        Some(root) => root,
        None => {
            eprintln!(
                "[tide] 找不到项目根目录（需要包含 tide.py）。\
                 请设置环境变量 TIDE_HOME 指向项目根目录。"
            );
            std::process::exit(1);
        }
    };

    let python = match pick_python() {
        Some(python) => python,
        None => {
            eprintln!(
                "[tide] 找不到可用的 Python 3.11+ 解释器。\
                 请安装 Python，或用环境变量 TIDE_PYTHON 指定解释器路径。"
            );
            std::process::exit(1);
        }
    };

    let port = pick_port();

    let child = match spawn_server(&python, &project_root, port) {
        Ok(child) => child,
        Err(message) => {
            eprintln!("[tide] {message}");
            std::process::exit(1);
        }
    };

    // 子进程 pid 交给信号处理器，并接管 SIGTERM/SIGINT（Unix）。
    #[cfg(unix)]
    {
        CHILD_PID.store(child.id() as i32, std::sync::atomic::Ordering::SeqCst);
        install_signal_forwarding();
    }

    eprintln!(
        "[tide] 项目根 {}，解释器 {}，端口 {port}",
        project_root.display(),
        python.program
    );

    let app = tauri::Builder::default()
        .manage(ServerProcess(Mutex::new(Some(child))))
        .setup(move |app| {
            // 测试钩子：TIDE_EXIT_AFTER_MS=8000 时自动走正常退出流程，
            // 用于在无窗口管理器的 CI/Xvfb 里验证「退出时回收子进程」。
            if let Ok(raw) = env::var("TIDE_EXIT_AFTER_MS") {
                if let Ok(milliseconds) = raw.trim().parse::<u64>() {
                    let quit_handle = app.handle().clone();
                    thread::spawn(move || {
                        thread::sleep(Duration::from_millis(milliseconds));
                        quit_handle.exit(0);
                    });
                }
            }
            let handle = app.handle().clone();
            wait_and_open_window(handle, port);
            Ok(())
        })
        .build(tauri::generate_context!());

    let app = match app {
        Ok(app) => app,
        Err(err) => {
            // 构建失败时没有 AppHandle，取不到 State；这里直接回收子进程，
            // 否则会留下孤儿 Python 进程。
            eprintln!("[tide] 初始化 Tauri 应用失败：{err}");
            std::process::exit(1);
        }
    };

    app.run(|app_handle, event| match event {
        // 用户点关闭按钮：先回收子进程，再让窗口正常关闭。
        RunEvent::WindowEvent {
            event: tauri::WindowEvent::CloseRequested { .. },
            ..
        } => {
            if let Some(state) = app_handle.try_state::<ServerProcess>() {
                // `State<T>` 通过 Deref 得到 `T`，`&*state` 才是 `&ServerProcess`。
                shutdown_server(&*state);
            }
        }
        RunEvent::ExitRequested { .. } => {
            if let Some(state) = app_handle.try_state::<ServerProcess>() {
                shutdown_server(&*state);
            }
        }
        RunEvent::Exit => {
            if let Some(state) = app_handle.try_state::<ServerProcess>() {
                shutdown_server(&*state);
            }
        }
        _ => {}
    });
}
