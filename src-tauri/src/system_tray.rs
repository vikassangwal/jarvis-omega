use tauri::{Manager, SystemTray, SystemTrayEvent, SystemTrayMenu, CustomMenuItem};

pub fn setup_tray(app: &tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let quit = CustomMenuItem::new("quit".to_string(), "Quit JARVIS");
    let show = CustomMenuItem::new("show".to_string(), "Show JARVIS");
    let hide = CustomMenuItem::new("hide".to_string(), "Hide Window");
    let settings = CustomMenuItem::new("settings".to_string(), "Settings");
    let voice_toggle = CustomMenuItem::new("voice_toggle".to_string(), "Toggle Voice");
    let separator = tauri::SystemTrayMenuItem::Separator;

    let tray_menu = SystemTrayMenu::new()
        .add_item(show)
        .add_item(hide)
        .add_item(separator)
        .add_item(voice_toggle)
        .add_item(separator)
        .add_item(settings)
        .add_item(separator)
        .add_item(quit);

    let system_tray = SystemTray::new().with_menu(tray_menu);

    tauri::Builder::default()
        .system_tray(system_tray)
        .on_system_tray_event(|app, event| match event {
            SystemTrayEvent::LeftClick { .. } => {
                let window = app.get_window("main").unwrap();
                if window.is_visible().unwrap_or(false) {
                    window.hide().unwrap();
                } else {
                    window.show().unwrap();
                    window.set_focus().unwrap();
                }
            }
            SystemTrayEvent::RightClick { .. } => {
                // Right click shows menu automatically
            }
            SystemTrayEvent::MenuItemClick { id, .. } => {
                let app_handle = event.window().unwrap().app_handle();
                match id.as_str() {
                    "quit" => {
                        std::process::exit(0);
                    }
                    "show" => {
                        let window = app_handle.get_window("main").unwrap();
                        window.show().unwrap();
                        window.set_focus().unwrap();
                    }
                    "hide" => {
                        let window = app_handle.get_window("main").unwrap();
                        window.hide().unwrap();
                    }
                    "settings" => {
                        let window = app_handle.get_window("main").unwrap();
                        window.emit("open-settings", {}).unwrap();
                        let window = app_handle.get_window("main").unwrap();
                        window.show().unwrap();
                        window.set_focus().unwrap();
                    }
                    "voice_toggle" => {
                        let window = app_handle.get_window("main").unwrap();
                        window.emit("toggle-voice", {}).unwrap();
                    }
                    _ => {}
                }
            }
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|_app_handle, event| match event {
            tauri::RunEvent::ExitRequested { api, .. } => {
                api.prevent_exit();
            }
            _ => {}
        });

    Ok(())
}

pub fn setup_tray_for_app(app: &mut tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let quit = CustomMenuItem::new("quit".to_string(), "Quit JARVIS");
    let show = CustomMenuItem::new("show".to_string(), "Show JARVIS");
    let hide = CustomMenuItem::new("hide".to_string(), "Hide Window");
    let settings = CustomMenuItem::new("settings".to_string(), "Settings");
    let voice_toggle = CustomMenuItem::new("voice_toggle".to_string(), "Toggle Voice");
    let separator = tauri::SystemTrayMenuItem::Separator;

    let tray_menu = SystemTrayMenu::new()
        .add_item(show)
        .add_item(hide)
        .add_item(separator)
        .add_item(voice_toggle)
        .add_item(separator)
        .add_item(settings)
        .add_item(separator)
        .add_item(quit);

    let system_tray = SystemTray::new().with_menu(tray_menu);

    app.set_system_tray(system_tray);

    Ok(())
}