# GameDeck

Overlay for secondary or portrait monitors on Linux (Wayland / Hyprland) built with [Quickshell](https://outfoxxed.me/quickshell/).

Detects active games and displays high-res cover art, ambient backlighting sampled from the artwork perimeter, live CPU/GPU telemetry (usage and temperatures), session and total playtime, and a built-in universal media player.

![GameDeck in action](assets/battlestation_setup.jpg)

## Features

- **Automatic game detection:** Identifies games on Hyprland (Steam, Lutris, Heroic) without manual configuration.
- **Perimeter ambient backlighting:** 360° concentric bulb glow dynamically sampled from the cover palette, ignoring title text highlights. Static by default to avoid continuous GPU/compositor redraws while gaming (optional `enableAnimations: true`).
- **Live FPS & Frametime:** Real-time in-game framerate and frametime pacing powered by MangoHud RAM logging.
- **System Power Consumption (Wattage):** Real-time combined GPU and CPU power draw (W) via NVIDIA SMI and Intel/AMD RAPL, with MangoHud fallback.
- **Hardware telemetry:** Real-time CPU & GPU load, both GPU and CPU temperatures, and VRAM utilization.
- **Performance status summary:** Clean, minimalist inline telemetry diagnostics evaluating hardware load, thermals, and bottlenecks.
- **Session & playtime counter:** Drift-safe QML chronometer tracking current run time alongside total accumulated launcher playtime.
- **Haptic media dock:** Universal MPRIS media player (YouTube Music, Spotify, browsers) with real-time push events and vector playback controls.
- **Non-intrusive overlay:** Wayland layer-shell overlay without grabbing mouse focus from the active game.
- **Controls:** Minimizes to an unobtrusive status pill or closes on demand.

## Preview Gallery

<p align="center">
  <img src="assets/gamedeck_ui.jpg" width="23%" alt="Control Resonant" />
  <img src="assets/preview_spiderman2.jpg" width="23%" alt="Spider-Man 2" />
  <img src="assets/preview_cyberpunk.jpg" width="23%" alt="Cyberpunk 2077" />
  <img src="assets/preview_wukong.jpg" width="23%" alt="Black Myth Wukong" />
</p>

## Requirements

- Wayland compositor (tested on Hyprland)
- [Quickshell](https://outfoxxed.me/quickshell/) (`qs`)
- Python 3 with `Pillow`
- `playerctl` (for universal media controls)
- `lm_sensors` (for CPU temp) and `nvidia-smi` or DRM drivers for GPU

## Usage

### Standalone mode

```bash
git clone https://github.com/zekkencito/gamedeck.git
cd gamedeck
qs -p shell.qml
```

### Integrated into an existing Quickshell setup (e.g. Caelestia)

Copy files to your configuration directory:

```bash
cp -r modules/* ~/.config/quickshell/caelestia/modules/background/
cp -r scripts/* ~/.config/quickshell/caelestia/scripts/
```

Add the window to your `shell.qml`:

```qml
import "modules/background"

ShellRoot {
    GameDeckWindow {}
}
```

## Configuration

### Monitor Selection & Performance

By default, GameDeck auto-detects any portrait monitor (or falls back to your secondary display) and keeps ambient animations static (`enableAnimations: false`) so Wayland/Hyprland does not waste GPU frames redrawing the overlay at high refresh rates during gameplay.

You can customize `screenFilter` in `modules/GameDeckWindow.qml` (e.g. `["DP-3"]`) or enable ambient pulse animations via `enableAnimations: true` on `GameDeck`.

### Live FPS via MangoHud (Optional)

To stream live FPS and frametime metrics to GameDeck with zero disk wear, add the following lines to `~/.config/MangoHud/MangoHud.conf`:

```ini
log_duration=0
autostart_log=1
log_interval=500
output_folder=/dev/shm/mangologs
```

To ensure `/dev/shm/mangologs` exists automatically after every reboot, create `~/.config/user-tmpfiles.d/mangologs.conf`:

```text
d /dev/shm/mangologs 0755 - - -
```

GameDeck automatically cleans up temporary CSV files in RAM when you exit a game.

## License

MIT
