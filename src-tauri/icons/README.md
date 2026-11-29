# JARVIS OMEGA Icons

## Required Icon Files

Place the following icon files in this directory:

### Required for Windows (.ico)
- `icon.ico` - 256x256, 128x128, 64x64, 48x48, 32x32, 16x16 (multi-resolution ICO)

### Required for macOS (.icns)
- `icon.icns` - 1024x1024 down to 16x16

### Required for Linux/AppImage (.png)
- `icon.png` - 512x512 (main icon)
- `128x128.png` - 128x128
- `64x64.png` - 64x64
- `32x32.png` - 32x32
- `16x16.png` - 16x16

## Generating Icons from SVG

### Using ImageMagick (recommended):
```bash
# Generate PNG sizes
convert icon.svg -resize 512x512 icon.png
convert icon.svg -resize 128x128 128x128.png
convert icon.svg -resize 64x64 64x64.png
convert icon.svg -resize 32x32 32x32.png
convert icon.svg -resize 16x16 16x16.png

# Generate ICO (Windows)
convert icon.svg -resize 256x256 -resize 128x128 -resize 64x64 -resize 48x48 -resize 32x32 -resize 16x16 icon.ico

# Generate ICNS (macOS) - requires iconutil on macOS
mkdir icon.iconset
cp icon.png icon.iconset/icon_512x512.png
cp 128x128.png icon.iconset/icon_128x128.png
cp 64x64.png icon.iconset/icon_64x64.png
cp 32x32.png icon.iconset/icon_32x32.png
cp 16x16.png icon.iconset/icon_16x16.png
iconutil -c icns icon.iconset
```

### Using Online Tools:
- https://cloudconvert.com/svg-to-ico
- https://cloudconvert.com/svg-to-icns
- https://realfavicongenerator.net/

## Tray Icon (16x16, 32x32)
- `tray-icon.png` - 32x32 for system tray
- `tray-icon@2x.png` - 64x64 for retina displays

## Icon Design Guidelines
- **Primary Color**: #00d4ff (Cyan)
- **Secondary**: #ffd700 (Gold)
- **Background**: #0a0a0f (Dark)
- **Glow Effects**: Cyan glow for active states
- **Style**: Holographic, cyberpunk aesthetic

## Quick Test
After generating icons, verify:
```bash
ls -la icons/
# Should see: icon.ico, icon.icns, icon.png, 128x128.png, etc.
```