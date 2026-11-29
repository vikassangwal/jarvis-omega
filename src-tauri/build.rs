fn main() {
    // Generate icons from SVG
    generate_icons();

    // Build Tauri
    tauri_build::build()
}

fn generate_icons() {
    use std::process::Command;
    use std::path::Path;

    let svg_path = Path::new("icons/icon.svg");
    let icons_dir = Path::new("icons");

    if !svg_path.exists() {
        println!("cargo:warning=icon.svg not found, skipping icon generation");
        return;
    }

    // Try to use ImageMagick or rsvg-convert to generate PNGs
    let png_sizes = [
        (16, "16x16.png"),
        (32, "32x32.png"),
        (48, "48x48.png"),
        (64, "64x64.png"),
        (128, "128x128.png"),
        (256, "256x256.png"),
        (512, "512x512.png"),
        (1024, "1024x1024.png"),
    ];

    for (size, filename) in png_sizes {
        let output_path = icons_dir.join(filename);
        let status = Command::new("rsvg-convert")
            .args(["-w", &size.to_string(), "-h", &size.to_string(), "-o", output_path.to_str().unwrap(), svg_path.to_str().unwrap()])
            .status();

        if status.is_err() {
            // Try with ImageMagick
            let status = Command::new("magick")
                .args([svg_path.to_str().unwrap(), "-resize", &format!("{}x{}", size, size), output_path.to_str().unwrap()])
                .status();

            if status.is_err() {
                println!("cargo:warning=Could not generate {} (need rsvg-convert or ImageMagick)", filename);
            }
        }
    }

    // Generate .ico for Windows
    let ico_path = icons_dir.join("icon.ico");
    let status = Command::new("magick")
        .args([
            "icons/16x16.png", "icons/32x32.png", "icons/48x48.png",
            "icons/64x64.png", "icons/128x128.png", "icons/256x256.png",
            ico_path.to_str().unwrap()
        ])
        .status();

    if status.is_err() {
        println!("cargo:warning=Could not generate icon.ico (need ImageMagick)");
    }

    // Generate .icns for macOS
    let icns_path = icons_dir.join("icon.icns");
    let iconset_dir = icons_dir.join("icon.iconset");
    std::fs::create_dir_all(&iconset_dir).ok();

    let icns_sizes = [
        (16, "icon_16x16.png"),
        (32, "icon_16x16@2x.png"),
        (32, "icon_32x32.png"),
        (64, "icon_32x32@2x.png"),
        (128, "icon_128x128.png"),
        (256, "icon_128x128@2x.png"),
        (256, "icon_256x256.png"),
        (512, "icon_256x256@2x.png"),
        (512, "icon_512x512.png"),
        (1024, "icon_512x512@2x.png"),
    ];

    for (size, filename) in icns_sizes {
        let output_path = iconset_dir.join(filename);
        let status = Command::new("rsvg-convert")
            .args(["-w", &size.to_string(), "-h", &size.to_string(), "-o", output_path.to_str().unwrap(), svg_path.to_str().unwrap()])
            .status();

        if status.is_err() {
            let _ = Command::new("magick")
                .args([svg_path.to_str().unwrap(), "-resize", &format!("{}x{}", size, size), output_path.to_str().unwrap()])
                .status();
        }
    }

    // Create icns from iconset
    if iconset_dir.exists() {
        let status = Command::new("iconutil")
            .args(["-c", "icns", "-o", icns_path.to_str().unwrap(), iconset_dir.to_str().unwrap()])
            .status();

        if status.is_err() {
            println!("cargo:warning=Could not generate icon.icns (need iconutil on macOS)");
        }
    }

    // Clean up iconset directory
    let _ = std::fs::remove_dir_all(&iconset_dir);
}