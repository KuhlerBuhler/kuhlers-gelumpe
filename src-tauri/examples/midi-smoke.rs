#[cfg(any(target_os = "macos", target_os = "linux"))]
mod smoke {
    use kuhlers_gelumpe::midi::{self, Config, MidiService, NativeDriver};
    use midir::{
        os::unix::{VirtualInput, VirtualOutput},
        Ignore, MidiInput, MidiOutput,
    };
    use std::sync::atomic::{AtomicU8, Ordering};
    use std::sync::{Arc, Mutex};
    use std::time::{Duration, Instant};
    use tauri::{webview::PageLoadEvent, AppHandle, WebviewUrl, WebviewWindowBuilder};

    /// The macOS runner takes about 12 s for the whole smoke even when it passes, and some runs take twice that.
    /// The smoke checks that the bridge works, not how fast a shared runner is, so it gets its own generous limits;
    /// the app's real limits stay in Config::default and createMidiTransport.
    const LIMIT: Duration = Duration::from_secs(90);

    /// A healthy run has the page script running a few seconds after the process starts. Two runs on the macOS
    /// runner printed nothing after "Running" until LIMIT, so the page script never reported. A webview that has not
    /// started its script by now is hung, and a new process (exit code 76, see the workflow) usually gets a good one.
    const READY_LIMIT: Duration = Duration::from_secs(30);

    const STAGES: [&str; 6] = [
        "creating virtual MIDI ports",
        "starting the Tauri app",
        "webview built",
        "page load started",
        "page load finished",
        "page script running",
    ];
    const READY: u8 = 5;
    static STAGE: AtomicU8 = AtomicU8::new(0);
    static START: Mutex<Option<Instant>> = Mutex::new(None);

    /// Records how far the smoke got, so a hang names the step it stopped at.
    fn stage(index: u8) {
        STAGE.fetch_max(index, Ordering::SeqCst);
        let since = START
            .lock()
            .unwrap()
            .map_or(0, |start| start.elapsed().as_millis());
        println!(
            "WebKit MIDI smoke stage {index} at {since} ms: {}",
            STAGES[index as usize]
        );
    }

    fn last_stage() -> &'static str {
        STAGES[STAGE.load(Ordering::SeqCst) as usize]
    }

    #[tauri::command]
    fn smoke_ready() {
        stage(READY);
    }

    #[tauri::command]
    fn smoke_result(app: AppHandle, window: tauri::WebviewWindow, ok: bool, detail: String) {
        println!(
            "WebKit MIDI smoke: {ok}: {detail}; native URL: {:?}",
            window.url()
        );
        app.exit(if ok { 0 } else { 1 });
    }

    /// On the macOS runner a new CoreMIDI client now and then fails with InitError right after the virtual port test,
    /// and keeps failing within the same process. Exit code 75 tells the workflow to start the smoke again.
    fn client<T, E: std::fmt::Debug>(what: &str, make: impl Fn() -> Result<T, E>) -> T {
        make().unwrap_or_else(|error| {
            eprintln!("{what} client unavailable: {error:?}");
            std::process::exit(75);
        })
    }

    pub fn run() {
        *START.lock().unwrap() = Some(Instant::now());
        // Started before anything that can block, and ends the process itself: a hung event loop cannot be asked to exit.
        std::thread::spawn(|| {
            std::thread::sleep(READY_LIMIT);
            if STAGE.load(Ordering::SeqCst) < READY {
                eprintln!(
                    "WebKit MIDI smoke: page script not running after {} seconds, last stage: {}",
                    READY_LIMIT.as_secs(),
                    last_stage()
                );
                std::process::exit(76);
            }
            std::thread::sleep(LIMIT - READY_LIMIT);
            eprintln!(
                "WebKit MIDI smoke exceeded {} seconds, last stage: {}",
                LIMIT.as_secs(),
                last_stage()
            );
            std::process::exit(1);
        });
        stage(0);
        let name = format!("Electribe GELUMPE smoke {}", std::process::id());
        let source = client("MIDI output", || MidiOutput::new("GELUMPE own smoke"))
            .create_virtual(&name)
            .expect("Own virtual MIDI source unavailable");
        let source = Arc::new(Mutex::new(source));
        let echo = source.clone();
        let mut input = client("MIDI input", || MidiInput::new("GELUMPE own smoke"));
        input.ignore(Ignore::None);
        let sink = input
            .create_virtual(
                &name,
                move |_, bytes, _| {
                    if bytes == [0xf0, 0x7d, 1, 0xf7] {
                        echo.lock().unwrap().send(&[0xf0, 0x7d, 2, 0xf7]).unwrap();
                    }
                },
                (),
            )
            .expect("Own virtual MIDI sink unavailable");
        stage(1);
        let script = format!(
            r#"
            window.__GELUMPE_APP = {{ version: "smoke", nativeMidi: true }};
            addEventListener("DOMContentLoaded", async () => {{
                window.__TAURI__.core.invoke("smoke_ready").catch(() => {{}});
                const report = (ok, detail) => window.__TAURI__.core.invoke("smoke_result", {{ ok, detail }});
                const start = performance.now();
                let step = "load";
                const times = [];
                const at = next => {{ times.push(`${{step}} ${{Math.round(performance.now() - start)}} ms`); step = next; }};
                try {{
                    const {{ createMidiTransport }} = await import(new URL("./app/midi.mjs", location.href).href);
                    const midi = createMidiTransport(globalThis, {{ sendTimeout: () => 20000 }});
                    at("list");
                    const access = await midi.requestAccess();
                    const name = {name};
                    const out = [...access.outputs.values()].find(p => p.name.includes(name));
                    const input = [...access.inputs.values()].find(p => p.name === out?.name);
                    if (!out || !input) throw new Error("Own virtual pair missing");
                    const port = {{ out, in: input, name: out.name }};
                    at("open");
                    await midi.openPort(port);
                    at("send");
                    const reply = new Promise((resolve, reject) => {{
                        const timer = setTimeout(() => reject(new Error("Channel reply timeout")), 20000);
                        input.onmidimessage = event => {{ clearTimeout(timer); resolve([...event.data]); }};
                    }});
                    await out.send([0xf0, 0x7d, 1, 0xf7]);
                    at("reply");
                    if ((await reply).join() !== "240,125,2,247") throw new Error("Reply bytes differ");
                    at("close");
                    const closed = await midi.closePort(port);
                    if (closed.state !== "closed") throw new Error("Port not released");
                    at("done");
                    await report(true, `Actual WebKit adapter, invoke, OS virtual ports and Channel passed (${{times.join(", ")}})`);
                }} catch (error) {{
                    const elapsed = Math.round(performance.now() - start);
                    await report(false, `${{location.href}}: step ${{step}} after ${{elapsed}} ms (${{times.join(", ")}}): ${{error.message ?? String(error)}}`);
                }}
            }});
        "#,
            name = serde_json::to_string(&name).unwrap()
        );
        tauri::Builder::default()
            .manage(MidiService::new(
                Arc::new(NativeDriver),
                Config {
                    open_timeout: LIMIT / 4,
                    list_timeout: LIMIT / 4,
                    close_timeout: LIMIT / 4,
                    send_base: LIMIT / 6,
                    ..Config::default()
                },
            ))
            .manage(Mutex::new(sink))
            .manage(source)
            .on_page_load(|_, payload| match payload.event() {
                PageLoadEvent::Started => stage(3),
                PageLoadEvent::Finished => stage(4),
            })
            .invoke_handler(tauri::generate_handler![
                midi::midi_list,
                midi::midi_open,
                midi::midi_send,
                midi::midi_ack,
                midi::midi_read,
                midi::midi_close,
                smoke_result,
                smoke_ready
            ])
            .setup(move |app| {
                WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                    .visible(false)
                    .initialization_script(script)
                    .build()?;
                stage(2);
                Ok(())
            })
            .run(tauri::generate_context!())
            .expect("WebKit MIDI smoke failed to start");
    }
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
fn main() {
    smoke::run();
}

#[cfg(not(any(target_os = "macos", target_os = "linux")))]
fn main() {
    eprintln!("Native MIDI smoke requires macOS or Linux");
    std::process::exit(1);
}
