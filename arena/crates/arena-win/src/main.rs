//! Windows-хелпер арены: окна игры, фокус, клики.
//!
//! Вызывается ядром (`arena`) и нативно под Windows, и из WSL через interop:
//!   arena-win.exe find-windows [--min-width N]
//!   arena-win.exe focus --pid N
//!
//! Без внешних крейтов: только user32 через FFI.

#[cfg(windows)]
mod win {
    use std::ffi::OsString;
    use std::os::windows::ffi::OsStringExt;

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct Input {
        pub kind: u32,
        pub _pad: u32,
        pub data: [u8; 32],
    }

    impl Input {
        fn unicode(ch: u16, keyup: bool) -> Input {
            let mut input = Input { kind: 1, _pad: 0, data: [0u8; 32] };
            input.data[0] = 0; // wVk
            input.data[1] = 0;
            input.data[2..4].copy_from_slice(&ch.to_le_bytes()); // wScan
            let flags: u32 = if keyup { 0x0004 | 0x0002 } else { 0x0004 }; // UNICODE | KEYUP
            input.data[4..8].copy_from_slice(&flags.to_le_bytes());
            input
        }
    }

    #[repr(C)]
    #[derive(Clone, Copy, Default)]
    pub struct Point {
        pub x: i32,
        pub y: i32,
    }

    #[repr(C)]
    #[derive(Clone, Copy, Default)]
    pub struct Rect {
        pub left: i32,
        pub top: i32,
        pub right: i32,
        pub bottom: i32,
    }

    #[link(name = "user32")]
    extern "system" {
        pub fn EnumWindows(cb: extern "system" fn(isize, isize) -> i32, param: isize) -> i32;
        pub fn GetWindowThreadProcessId(hwnd: isize, pid: *mut u32) -> u32;
        pub fn GetClassNameW(hwnd: isize, buf: *mut u16, len: i32) -> i32;
        pub fn GetWindowTextW(hwnd: isize, buf: *mut u16, len: i32) -> i32;
        pub fn GetWindowRect(hwnd: isize, rect: *mut Rect) -> i32;
        pub fn GetClientRect(hwnd: isize, rect: *mut Rect) -> i32;
        pub fn IsWindowVisible(hwnd: isize) -> i32;
        pub fn SetForegroundWindow(hwnd: isize) -> i32;
    pub fn SetWindowTextW(hwnd: isize, text: *const u16) -> i32;
        pub fn MoveWindow(hwnd: isize, x: i32, y: i32, w: i32, h: i32, repaint: i32) -> i32;
        pub fn SetCursorPos(x: i32, y: i32) -> i32;
        pub fn ClientToScreen(hwnd: isize, point: *mut Point) -> i32;
        pub fn mouse_event(flags: u32, dx: u32, dy: u32, data: u32, extra: usize);
        pub fn PostMessageW(hwnd: isize, msg: u32, wparam: usize, lparam: isize) -> i32;
        pub fn keybd_event(vk: u8, scan: u8, flags: u32, extra: usize);
        pub fn SendInput(count: u32, inputs: *const Input, size: i32) -> u32;
        pub fn EnumChildWindows(hwnd: isize, cb: extern "system" fn(isize, isize) -> i32, param: isize) -> i32;
    }

    pub struct WindowInfo {
        pub hwnd: isize,
        pub pid: u32,
        pub class: String,
        pub title: String,
        pub rect: Rect,
        pub visible: bool,
    }

    pub fn wide_to_string(buf: &[u16]) -> String {
        let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
        OsString::from_wide(&buf[..len]).to_string_lossy().to_string()
    }

    pub fn enum_windows(mut f: impl FnMut(WindowInfo)) {
        struct Ctx<'a> {
            f: &'a mut dyn FnMut(WindowInfo),
        }
        extern "system" fn callback(hwnd: isize, param: isize) -> i32 {
            let ctx = unsafe { &mut *(param as *mut Ctx) };
            let mut pid = 0u32;
            unsafe { GetWindowThreadProcessId(hwnd, &mut pid) };

            let mut class_buf = [0u16; 256];
            let mut title_buf = [0u16; 512];
            unsafe {
                GetClassNameW(hwnd, class_buf.as_mut_ptr(), class_buf.len() as i32);
                GetWindowTextW(hwnd, title_buf.as_mut_ptr(), title_buf.len() as i32);
            }
            let mut rect = Rect::default();
            unsafe { GetWindowRect(hwnd, &mut rect) };
            let visible = unsafe { IsWindowVisible(hwnd) } != 0;

            (ctx.f)(WindowInfo {
                hwnd,
                pid,
                class: wide_to_string(&class_buf),
                title: wide_to_string(&title_buf),
                rect,
                visible,
            });
            1
        }

        let mut ctx = Ctx { f: &mut f };
        unsafe { EnumWindows(callback, &mut ctx as *mut Ctx as isize) };
    }

    pub fn same_process(a: &str, b: &str) -> bool {
        let norm = |s: &str| s.trim_end_matches(".exe").trim_end_matches(".EXE").to_ascii_lowercase();
        norm(a) == norm(b)
    }

    pub fn find_game_window(name: &str, min_width: i32) -> Option<WindowInfo> {
        let mut found = None;
        enum_windows(|w| {
            if found.is_some() {
                return;
            }
            let width = w.rect.right - w.rect.left;
            let height = w.rect.bottom - w.rect.top;
            if width < min_width || height < 400 {
                return;
            }
            if !same_process(&process_name(w.pid), name) {
                return;
            }
            found = Some(w);
        });
        found
    }

    pub fn find_launcher_window() -> Option<WindowInfo> {
        let mut found = None;
        enum_windows(|w| {
            if found.is_some() {
                return;
            }
            if !w.class.starts_with("TChaoslauncher") {
                return;
            }
            if w.rect.right - w.rect.left <= 100 {
                return;
            }
            found = Some(w);
        });
        found
    }

    /// Нажать кнопку Start в лаунчере через BM_CLICK — не зависит от фокуса окна.
    pub fn press_launcher_start(hwnd: isize) -> bool {
        struct Ctx { found: isize }
        extern "system" fn cb(child: isize, param: isize) -> i32 {
            let ctx = unsafe { &mut *(param as *mut Ctx) };
            let mut class = [0u16; 128];
            let mut text = [0u16; 128];
            unsafe {
                GetClassNameW(child, class.as_mut_ptr(), class.len() as i32);
                GetWindowTextW(child, text.as_mut_ptr(), text.len() as i32);
            }
            if wide_to_string(&class).eq_ignore_ascii_case("TButton")
                && wide_to_string(&text).trim().eq_ignore_ascii_case("Start")
            {
                ctx.found = child;
                return 0;
            }
            1
        }
        let mut ctx = Ctx { found: 0 };
        unsafe { EnumChildWindows(hwnd, cb, &mut ctx as *mut Ctx as isize) };
        if ctx.found != 0 {
            unsafe { PostMessageW(ctx.found, 0x00F5, 0, 0) };
            return true;
        }
        false
    }

    pub fn click_at(x: i32, y: i32) {
        unsafe {
            SetCursorPos(x, y);
            std::thread::sleep(std::time::Duration::from_millis(120));
            mouse_event(0x0002, 0, 0, 0, 0);
            std::thread::sleep(std::time::Duration::from_millis(90));
            mouse_event(0x0004, 0, 0, 0, 0);
        }
    }

    /// Ввод текста в окно игры без опоры на фокус: WM_CHAR в дочерний диалог.
    pub fn type_text(hwnd: isize, text: &str) {
        unsafe { SetForegroundWindow(hwnd) };
        std::thread::sleep(std::time::Duration::from_millis(250));
        for ch in text.chars() {
            match ch {
                '\t' => {
                    unsafe {
                        keybd_event(0x09, 0, 0, 0);
                        keybd_event(0x09, 0, 2, 0);
                    }
                }
                '\r' | '\n' => {
                    unsafe {
                        keybd_event(0x0D, 0, 0, 0);
                        keybd_event(0x0D, 0, 2, 0);
                    }
                }
                c => {
                    let code = c as u16;
                    let down = Input::unicode(code, false);
                    let up = Input::unicode(code, true);
                    unsafe {
                        SendInput(1, &down, std::mem::size_of::<Input>() as i32);
                        std::thread::sleep(std::time::Duration::from_millis(20));
                        SendInput(1, &up, std::mem::size_of::<Input>() as i32);
                    }
                }
            }
            std::thread::sleep(std::time::Duration::from_millis(30));
        }
    }
    pub fn process_name(pid: u32) -> String {
        // Без psapi: имя процесса узнаём через tasklist, этого достаточно.
        let out = std::process::Command::new("tasklist")
            .args(["/FI", &format!("PID eq {pid}"), "/NH", "/FO", "CSV"])
            .output();
        if let Ok(out) = out {
            let text = String::from_utf8_lossy(&out.stdout).to_string();
            if let Some(first) = text.lines().next() {
                if let Some(name) = first.split(',').next() {
                    return name.trim_matches('"').to_string();
                }
            }
        }
        String::new()
    }
}

#[cfg(windows)]
fn main() {
    use win::*;

    let args: Vec<String> = std::env::args().skip(1).collect();
    let command = args.first().map(|s| s.as_str()).unwrap_or("find-windows");

    let mut min_width = 600i32;
    let mut focus_pid: u32 = 0;
    let mut filter_name = String::from("StarCraft");
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--min-width" if i + 1 < args.len() => {
                min_width = args[i + 1].parse().unwrap_or(600);
                i += 2;
            }
            "--pid" if i + 1 < args.len() => {
                focus_pid = args[i + 1].parse().unwrap_or(0);
                i += 2;
            }
            "--name" if i + 1 < args.len() => {
                filter_name = args[i + 1].clone();
                i += 2;
            }
            _ => i += 1,
        }
    }

    match command {
        "tile" => {
            // Раскладывает окна игры в сетку. Для 5-6 окон — 3 колонки с лёгким нахлёстом,
            // чтобы все влезли в экран 1920x1080.
            let mut cols_arg = 0usize;
            let mut i = 1;
            while i < args.len() {
                if args[i] == "--cols" && i + 1 < args.len() {
                    cols_arg = args[i + 1].parse().unwrap_or(0);
                    i += 2;
                } else {
                    i += 1;
                }
            }
            let mut windows: Vec<(isize, u32)> = Vec::new();
            enum_windows(|w| {
                let width = w.rect.right - w.rect.left;
                let height = w.rect.bottom - w.rect.top;
                if width < 400 || height < 400 {
                    return;
                }
                let name = process_name(w.pid);
                if !same_process(&name, "StarCraft") {
                    return;
                }
                windows.push((w.hwnd, w.pid));
            });
            windows.sort();
            let count = windows.len().max(1) as i32;
            let cols = if cols_arg > 0 {
                cols_arg as i32
            } else if count <= 2 {
                count
            } else if count <= 4 {
                2
            } else {
                3
            };
            let cell_w = 650i32;
            let cell_h = 520i32;
            for (index, (hwnd, pid)) in windows.iter().enumerate() {
                let index = index as i32;
                let col = index % cols;
                let row = index / cols;
                let (x, y) = if cols >= 3 {
                    (col * 635, row * 540)
                } else {
                    (10 + col * cell_w, 10 + row * (cell_h + 8))
                };
                unsafe { MoveWindow(*hwnd, x, y, cell_w, cell_h, 0) };
                unsafe { SetForegroundWindow(*hwnd) };
                println!("окно {index}: pid={pid} hwnd={hwnd} -> x={x} y={y} {cell_w}x{cell_h}");
            }
            if windows.is_empty() {
                eprintln!("окон игры не найдено");
                std::process::exit(1);
            }
        }
        "title" => {
            // Переименовывает окна игры: "Brood War #1", "#2"... — чтобы ffmpeg знал, где кто
            let mut prefix = String::from("Brood War #");
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "--prefix" if i + 1 < args.len() => {
                        prefix = args[i + 1].clone();
                        i += 2;
                    }
                    _ => i += 1,
                }
            }
            let mut windows: Vec<(i32, i32, isize)> = Vec::new();
            enum_windows(|w| {
                let width = w.rect.right - w.rect.left;
                let height = w.rect.bottom - w.rect.top;
                if width < 400 || height < 400 {
                    return;
                }
                let name = process_name(w.pid);
                if !same_process(&name, "StarCraft") {
                    return;
                }
                windows.push((w.rect.left, w.rect.top, w.hwnd));
            });
            windows.sort();
            let mut n = 1;
            for (_, _, hwnd) in &windows {
                let title: Vec<u16> = format!("{prefix}{n}").encode_utf16().chain(std::iter::once(0)).collect();
                unsafe { SetWindowTextW(*hwnd, title.as_ptr()) };
                println!("окно {n}: hwnd={hwnd} -> {prefix}{n}");
                n += 1;
            }
            if windows.is_empty() {
                eprintln!("окон игры не найдено");
                std::process::exit(1);
            }
        }
        "find-windows" => {
            let mut found = 0;
            enum_windows(|w| {
                let width = w.rect.right - w.rect.left;
                let height = w.rect.bottom - w.rect.top;
                if width < min_width || height < 400 {
                    return;
                }
                let name = process_name(w.pid);
                if !filter_name.is_empty() && !same_process(&name, &filter_name) {
                    return;
                }
                found += 1;
                println!(
                    "hwnd={} pid={} size={}x{} at={},{} visible={} class={} title={}",
                    w.hwnd,
                    w.pid,
                    width,
                    height,
                    w.rect.left,
                    w.rect.top,
                    w.visible,
                    w.class,
                    w.title
                );
            });
            if found == 0 {
                std::process::exit(1);
            }
        }
        "click" => {
            let mut x = 0i32;
            let mut y = 0i32;
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "--x" if i + 1 < args.len() => { x = args[i + 1].parse().unwrap_or(0); i += 2; }
                    "--y" if i + 1 < args.len() => { y = args[i + 1].parse().unwrap_or(0); i += 2; }
                    _ => i += 1,
                }
            }
            let Some(w) = find_game_window("StarCraft", 600) else {
                eprintln!("окно игры не найдено");
                std::process::exit(1);
            };
            let mut client = Rect::default();
            unsafe { GetClientRect(w.hwnd, &mut client) };
            let width = client.right - client.left;
            let height = client.bottom - client.top;
            if x < 0 || y < 0 || x >= width || y >= height {
                eprintln!("точка {}x{} вне окна клиента ({}x{})", x, y, width, height);
                std::process::exit(1);
            }
            unsafe { SetForegroundWindow(w.hwnd) };
            std::thread::sleep(std::time::Duration::from_millis(250));
            let mut point = Point { x, y };
            unsafe { ClientToScreen(w.hwnd, &mut point) };
            click_at(point.x, point.y);
            println!("клик {}x{} в окне pid={}", x, y, w.pid);
        }
        "launcher-start" => {
            let Some(w) = find_launcher_window() else {
                eprintln!("окно лаунчера не найдено");
                std::process::exit(1);
            };
            unsafe { SetForegroundWindow(w.hwnd) };
            std::thread::sleep(std::time::Duration::from_millis(300));
            // BM_CLICK кнопке Start: работает даже если лаунчер не на переднем плане
            if !press_launcher_start(w.hwnd) {
                click_at(w.rect.left + 60, w.rect.bottom - 22);
            }
            println!("нажал Start в окне лаунчера");
        }
        "type" => {
            let mut text = String::new();
            let mut i = 1;
            while i < args.len() {
                if args[i] == "--text" && i + 1 < args.len() {
                    text = args[i + 1].clone();
                    i += 2;
                } else {
                    i += 1;
                }
            }
            let Some(w) = find_game_window("StarCraft", 400) else {
                eprintln!("окно игры не найдено");
                std::process::exit(1);
            };
            type_text(w.hwnd, &text);
            println!("ввёл {} символов", text.chars().count());
        }
        "input" => {
            let mut x = 0i32;
            let mut y = 0i32;
            let mut text = String::new();
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "--x" if i + 1 < args.len() => { x = args[i + 1].parse().unwrap_or(0); i += 2; }
                    "--y" if i + 1 < args.len() => { y = args[i + 1].parse().unwrap_or(0); i += 2; }
                    "--text" if i + 1 < args.len() => { text = args[i + 1].clone(); i += 2; }
                    _ => i += 1,
                }
            }
            let Some(w) = find_game_window("StarCraft", 400) else {
                eprintln!("окно игры не найдено");
                std::process::exit(1);
            };
            unsafe { SetForegroundWindow(w.hwnd) };
            std::thread::sleep(std::time::Duration::from_millis(200));
            let mut point = Point { x, y };
            unsafe { ClientToScreen(w.hwnd, &mut point) };
            click_at(point.x, point.y);
            std::thread::sleep(std::time::Duration::from_millis(250));
            type_text(w.hwnd, &text);
            println!("клик+ввод: {} ({} символов)", text, text.chars().count());
        }
        "focus" => {
            let mut done = false;
            enum_windows(|w| {
                if done || w.pid != focus_pid {
                    return;
                }
                if w.rect.right - w.rect.left < 600 {
                    return;
                }
                unsafe { SetForegroundWindow(w.hwnd) };
                done = true;
            });
            if !done {
                std::process::exit(1);
            }
        }
        other => {
            eprintln!("неизвестная команда: {other}");
            eprintln!("  find-windows [--min-width N] [--name StarCraft]");
            eprintln!("  focus --pid N");
            std::process::exit(2);
        }
    }
}

#[cfg(not(windows))]
fn main() {
    eprintln!("arena-win работает только на Windows (на Linux запускай его через WSL interop)");
    std::process::exit(2);
}












