#!/usr/bin/env python3
import json
import subprocess
import time
import io
import os
import sys
import re

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
GAMES_CACHE_PATH = os.path.join(SCRIPT_DIR, "games.py")
OUTPUT_STATE_PATH = "/tmp/gamedeck_state.json"
SESSION_TRACK_PATH = "/tmp/gamedeck_session.json"

cached_games = []
last_games_load = 0

def load_games():
    global cached_games, last_games_load
    now = time.time()
    if now - last_games_load < 120 and cached_games:
        return cached_games
    try:
        p = subprocess.run(["python3", GAMES_CACHE_PATH], capture_output=True, text=True, timeout=5)
        cached_games = json.loads(p.stdout)
        last_games_load = now
    except Exception:
        pass
    return cached_games

IGNORED_CLASSES = {
    "opera", "google-chrome", "firefox", "chromium", "brave-browser", "zen-browser",
    "foot", "kitty", "alacritty", "konsole", "xterm",
    "org.kde.dolphin", "dolphin", "thunar", "nemo", "nautilus",
    "code", "vscodium", "sublime_text", "org.kde.kate", "gedit",
    "discord", "vesktop", "spotify", "slack", "telegram-desktop",
    "youtube-music-desktop-app", "com.github.th-ch.youtube-music", "feishin", "supersonic", "plexamp"
}

EDITION_SUFFIX_RE = re.compile(
    r"\s*(?:[-:]\s*)?\b(?:remake|remastered|hd|definitive edition|complete edition|enhanced edition|director'?s cut|goty|game of the year(?: edition)?)\b\s*$",
    re.IGNORECASE,
)

def get_lutris_game_hints(pid):
    """Walk up parent PIDs via /proc to detect Lutris slug or wrapper game name."""
    slugs = set()
    names = set()
    if not pid or pid <= 1:
        return slugs, names
    cur = int(pid)
    for _ in range(10):
        try:
            with open(f"/proc/{cur}/cmdline", "rb") as f:
                args = [a.decode("utf-8", errors="ignore") for a in f.read().split(b"\x00") if a]
            for i, arg in enumerate(args):
                if "lutris:rungame/" in arg:
                    slug = arg.split("lutris:rungame/", 1)[1].strip().lower()
                    if slug:
                        slugs.add(slug)
                elif arg.endswith("/lutris-wrapper") or arg == "lutris-wrapper":
                    if i + 1 < len(args) and args[i + 1].strip():
                        names.add(args[i + 1].strip().lower())
            with open(f"/proc/{cur}/stat", "r") as f:
                stat = f.read()
            ppid = int(stat[stat.rfind(")") + 2:].split()[1])
            if ppid <= 1 or ppid == cur:
                break
            cur = ppid
        except Exception:
            break
    return slugs, names

def find_active_game():
    try:
        p = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=2)
        clients = json.loads(p.stdout)
    except Exception:
        return None, None

    games = load_games()
    
    for c in clients:
        c_title = c.get("title", "").strip().lower()
        c_class = c.get("class", "").strip().lower()
        
        if not c_title and not c_class:
            continue

        if c_class in IGNORED_CLASSES:
            continue

        # 0. Exact Lutris process-tree match (handles emulators, mods, and custom window titles)
        lutris_slugs, lutris_names = get_lutris_game_hints(c.get("pid"))
        if lutris_slugs or lutris_names:
            for g in games:
                g_id = str(g.get("id", "")).strip().lower()
                g_name = g.get("name", "").strip().lower()
                if any(g_id == f"lutris-{slug}" for slug in lutris_slugs) or g_name in lutris_names:
                    return g, c
            
        for g in games:
            g_name = g.get("name", "").strip().lower()
            if not g_name or len(g_name) < 3:
                continue
            
            # 1. Match Steam App ID
            if "steam_app_" in c_class and str(g.get("id", "")).endswith(c_class.replace("steam_app_", "")):
                return g, c
                
            # 2. Exact match on title or class
            if g_name == c_title or g_name == c_class:
                return g, c

            # 3. Whole game title found inside window title (also try without edition suffixes like Remake/HD)
            pattern = r'\b' + re.escape(g_name) + r'\b'
            if re.search(pattern, c_title):
                return g, c

            base_name = EDITION_SUFFIX_RE.sub("", g_name).strip()
            if len(base_name) >= 4 and base_name != g_name:
                if re.search(r'\b' + re.escape(base_name) + r'\b', c_title):
                    return g, c
                
            # 4. If class contains the full game name (e.g. custom launcher classes)
            if len(g_name) >= 4 and g_name in c_class:
                return g, c

    return None, None

ambient_cache = {}

def get_cover_ambient_colors(cover_path):
    if not cover_path or not os.path.exists(cover_path):
        return {"left": "#c07050", "center": "#c05050", "right": "#c04060"}
    
    if cover_path in ambient_cache:
        return ambient_cache[cover_path]

    try:
        from PIL import Image
        img = Image.open(cover_path).convert("RGB")
        w, h = img.size

        # Extract saturated perimeter colors, ignoring text / white highlights
        def extract_edge_color(crop_box):
            crop = img.crop(crop_box)
            # Use small thumbnail for fast analysis
            crop.thumbnail((48, 48), Image.Resampling.BOX)
            try:
                pixels = list(crop.get_flattened_data())
            except AttributeError:
                pixels = list(crop.getdata())
            
            scored = []
            for pixel in pixels:
                r, g, b = pixel[:3]
                max_c = max(r, g, b)
                min_c = min(r, g, b)
                sat = (max_c - min_c) / max(max_c, 1)
                # Filter out pure whites (text), grey washed pixels and pitch darks
                if min_c > 200 or max_c < 30:
                    continue
                # Weight by saturation and luminance
                score = sat * (max_c / 255.0)
                scored.append((score, (r, g, b)))
            
            if scored:
                scored.sort(reverse=True)
                top = [c for s, c in scored[:max(1, len(scored) // 6)]]
                avg_r = sum(c[0] for c in top) // len(top)
                avg_g = sum(c[1] for c in top) // len(top)
                avg_b = sum(c[2] for c in top) // len(top)
                # Boost brightness for clean backlight glow
                m = max(avg_r, avg_g, avg_b, 1)
                scale = max(1.0, 205 / m)
                return f"#{min(255, int(avg_r * scale)):02x}{min(255, int(avg_g * scale)):02x}{min(255, int(avg_b * scale)):02x}"
            return "#c05050"

        # 15% edge strips for perimeter matching
        left_color = extract_edge_color((0, 0, max(1, int(w * 0.18)), h))
        center_color = extract_edge_color((max(0, int(w * 0.25)), 0, min(w, int(w * 0.75)), h))
        right_color = extract_edge_color((max(0, int(w * 0.82)), 0, w, h))

        cols = {
            "left": left_color,
            "center": center_color,
            "right": right_color
        }
        ambient_cache[cover_path] = cols
        return cols
    except Exception:
        return {"left": "#c07050", "center": "#c05050", "right": "#c04060"}

def format_time(seconds):
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"

def get_process_uptime(pid):
    if not pid:
        return None
    try:
        p = subprocess.run(["ps", "-o", "etimes=", "-p", str(pid)], capture_output=True, text=True, timeout=1)
        val = p.stdout.strip()
        if val and val.isdigit():
            return int(val)
    except Exception:
        pass
    return None

def read_cpu_stat():
    try:
        with open("/proc/stat", "r") as f:
            fields = [float(x) for x in f.readline().strip().split()[1:]]
        return fields[3], sum(fields)
    except Exception:
        return 0, 0

last_rapl_energy = 0
last_rapl_time = 0

def get_cpu_watts():
    global last_rapl_energy, last_rapl_time
    now = time.time()
    try:
        with open("/sys/class/powercap/intel-rapl:0/energy_uj") as f:
            e = int(f.read().strip())
        if last_rapl_energy > 0 and now > last_rapl_time:
            dt = now - last_rapl_time
            if dt > 0.15:
                w = (e - last_rapl_energy) / (dt * 1e6)
                last_rapl_energy, last_rapl_time = e, now
                return round(w, 1)
        else:
            last_rapl_energy, last_rapl_time = e, now
    except Exception:
        pass
    return 0.0

def get_mangohud_stats():
    log_dir = "/dev/shm/mangologs"
    try:
        os.makedirs(log_dir, exist_ok=True)
    except Exception:
        pass
    if not os.path.exists(log_dir):
        return None
    try:
        files = [os.path.join(log_dir, f) for f in os.listdir(log_dir) if f.endswith(".csv") and not f.endswith("_summary.csv")]
        if not files:
            return None
        newest = max(files, key=os.path.getmtime)
        if time.time() - os.path.getmtime(newest) > 5.0:
            return None
        with open(newest, "r") as f:
            lines = [l.strip() for l in f if l.strip()]
        header_idx = -1
        for i, l in enumerate(lines):
            if l.startswith("fps,"):
                header_idx = i
                break
        if header_idx != -1 and len(lines) > header_idx + 1:
            headers = [h.strip() for h in lines[header_idx].split(",")]
            vals = [v.strip() for v in lines[-1].split(",")]
            if len(headers) == len(vals):
                d = dict(zip(headers, vals))
                fps_val = float(d.get("fps", 0))
                ft_val = float(d.get("frametime", 0))
                gp_val = float(d.get("gpu_power", 0))
                cp_val = float(d.get("cpu_power", 0))
                vram_val = float(d.get("gpu_vram_used", 0))
                return {
                    "fps": int(round(fps_val)),
                    "frametime": round(ft_val, 1),
                    "gpuWatts": round(gp_val, 1),
                    "cpuWatts": round(cp_val, 1),
                    "vramUsed": round(vram_val, 1)
                }
    except Exception:
        pass
    return None

def cleanup_mangohud_logs():
    log_dir = "/dev/shm/mangologs"
    if os.path.exists(log_dir):
        try:
            for f in os.listdir(log_dir):
                if f.endswith(".csv"):
                    try:
                        os.remove(os.path.join(log_dir, f))
                    except Exception:
                        pass
        except Exception:
            pass

def evaluate_performance(fps, frametime, gpu_load, gpu_temp, gpu_watts, cpu_load, cpu_temp, cpu_watts, vram_used, vram_total):
    total_watts = int(round((gpu_watts or 0) + (cpu_watts or 0)))
    
    if gpu_temp >= 85 or cpu_temp >= 90:
        return {
            "pacing": "REDUCIDO",
            "headroom": "LÍMITE TÉRMICO",
            "diag": f"TEMPERATURA ELEVADA (GPU {gpu_temp}°C / CPU {cpu_temp}°C)",
            "level": "warn"
        }

    if vram_total > 0 and vram_used > 0 and (vram_used / vram_total) >= 0.92:
        return {
            "pacing": "VRAM AL MÁXIMO",
            "headroom": f"{vram_used:.1f}G / {vram_total:.1f}G",
            "diag": "VRAM CASI LLENA — BAJA RESOLUCIÓN DE TEXTURAS",
            "level": "warn"
        }

    if fps is not None and fps > 0:
        if frametime is not None and frametime > 0:
            if frametime <= 12.0:
                pacing = f"FLUIDO • {frametime:.1f}MS"
            elif frametime <= 18.0:
                pacing = f"ESTABLE • {frametime:.1f}MS"
            elif frametime <= 25.0:
                pacing = f"JUGABLE • {frametime:.1f}MS"
            else:
                pacing = f"INESTABLE • {frametime:.1f}MS"
        else:
            pacing = f"{fps} FPS"

        if gpu_load >= 92:
            headroom = f"LÍMITE GPU ({gpu_load}%)"
            if fps < 50:
                diag = "GPU SATURADA — REDUCE SOMBRAS O ACTIVA DLSS"
                level = "warn"
            else:
                diag = f"GPU AL MÁXIMO • {total_watts}W CONSUMO TOTAL"
                level = "normal"
        elif cpu_load >= 85:
            headroom = f"LÍMITE CPU ({cpu_load}%)"
            diag = "CUELLO DE BOTELLA CPU — CIERRA APPS DE FONDO"
            level = "warn"
        else:
            headroom = f"EQUILIBRADO ({gpu_load}% GPU)"
            diag = f"{fps} FPS ACTIVOS • {total_watts}W CONSUMO TOTAL"
            level = "normal"
    else:
        if gpu_load >= 90:
            headroom = f"GPU ACTIVA ({gpu_load}%)"
            diag = f"ALTA CARGA GPU • {gpu_temp}°C • {total_watts}W"
        else:
            headroom = f"ESTABLE ({gpu_load}%)"
            diag = f"HARDWARE NOMINAL • {total_watts}W CONSUMO"
        pacing = "ACTIVO"
        level = "normal"

    return {
        "pacing": pacing,
        "headroom": headroom,
        "diag": diag,
        "level": level
    }

cached_telemetry = {
    "cpuUsage": 0, "cpuTemp": 0, "cpuWatts": 0.0,
    "gpuUsage": 0, "gpuTemp": 0, "gpuWatts": 0.0, "totalWatts": 0.0,
    "vramUsed": 0.0, "vramTotal": 8.0,
    "fps": None, "frametime": None, "hasMangoHud": False,
    "insight": {
        "pacing": "ESPERA",
        "headroom": "ESTABLE",
        "diag": "INICIANDO TELEMETRÍA",
        "level": "normal"
    }
}
cached_media = None
last_media_check = 0

def update_media():
    global cached_media
    try:
        p = subprocess.run([
            "playerctl", "metadata", "--format",
            json.dumps({
                "status": "{{status}}",
                "title": "{{title}}",
                "artist": "{{artist}}",
                "album": "{{album}}",
                "artUrl": "{{mpris:artUrl}}"
            })
        ], capture_output=True, text=True, timeout=0.8)
        
        if p.returncode == 0 and p.stdout.strip():
            raw = json.loads(p.stdout.strip())
            if raw.get("status") in ("Playing", "Paused") and raw.get("title"):
                cached_media = {
                    "active": True,
                    "status": raw.get("status"),
                    "title": raw.get("title", ""),
                    "artist": raw.get("artist", "") or raw.get("album", ""),
                    "artUrl": raw.get("artUrl", "")
                }
                return cached_media
    except Exception:
        pass
    cached_media = {"active": False}
    return cached_media
last_cpu_idle, last_cpu_total = read_cpu_stat()

def update_telemetry():
    global cached_telemetry, last_cpu_idle, last_cpu_total
    cpu_usage = cached_telemetry.get("cpuUsage", 0)
    
    # 1. CPU usage
    idle, total = read_cpu_stat()
    if last_cpu_total > 0 and total > last_cpu_total:
        d_idle = idle - last_cpu_idle
        d_total = total - last_cpu_total
        if d_total > 0:
            cpu_usage = int(max(0, min(100, 100.0 * (1.0 - d_idle / d_total))))
    last_cpu_idle, last_cpu_total = idle, total

    # 2. CPU Temp
    cpu_temp = cached_telemetry.get("cpuTemp", 0)
    try:
        p = subprocess.run(["sensors"], capture_output=True, text=True, timeout=0.6)
        m = re.search(r"Tctl:\s+\+([0-9\.]+)°C", p.stdout)
        if m:
            cpu_temp = int(float(m.group(1)))
        else:
            m = re.search(r"temp1:\s+\+([0-9\.]+)°C", p.stdout)
            if m:
                cpu_temp = int(float(m.group(1)))
    except Exception:
        pass

    # 3. CPU Power (Watts via RAPL)
    cpu_watts = get_cpu_watts()
    if cpu_watts == 0.0 and "cpuWatts" in cached_telemetry:
        cpu_watts = cached_telemetry.get("cpuWatts", 0.0)

    # 4. GPU Stats via nvidia-smi
    gpu_usage = cached_telemetry.get("gpuUsage", 0)
    gpu_temp = cached_telemetry.get("gpuTemp", 0)
    gpu_watts = cached_telemetry.get("gpuWatts", 0.0)
    vram_used = cached_telemetry.get("vramUsed", 0.0)
    vram_total = cached_telemetry.get("vramTotal", 8.0)
    try:
        p = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,power.draw,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=0.6)
        parts = [x.strip() for x in p.stdout.strip().split(",")]
        if len(parts) >= 5:
            gpu_usage = int(float(parts[0]))
            gpu_temp = int(float(parts[1]))
            gpu_watts = round(float(parts[2]), 1)
            vram_used = round(float(parts[3]) / 1024.0, 1)
            vram_total = round(float(parts[4]) / 1024.0, 1)
    except Exception:
        pass

    # 5. MangoHud live metrics (FPS, Frametime, Overrides)
    mhud = get_mangohud_stats()
    fps = None
    frametime = None
    has_mangohud = False
    if mhud:
        fps = mhud.get("fps")
        frametime = mhud.get("frametime")
        has_mangohud = True
        if gpu_watts <= 0 and mhud.get("gpuWatts", 0) > 0:
            gpu_watts = mhud["gpuWatts"]
        if mhud.get("cpuWatts", 0) > 0:
            cpu_watts = mhud["cpuWatts"]
        if vram_used <= 0 and mhud.get("vramUsed", 0) > 0:
            vram_used = mhud["vramUsed"]

    total_watts = round(gpu_watts + cpu_watts, 1)
    insight = evaluate_performance(fps, frametime, gpu_usage, gpu_temp, gpu_watts, cpu_usage, cpu_temp, cpu_watts, vram_used, vram_total)

    cached_telemetry = {
        "cpuUsage": cpu_usage,
        "cpuTemp": cpu_temp,
        "cpuWatts": cpu_watts,
        "gpuUsage": gpu_usage,
        "gpuTemp": gpu_temp,
        "gpuWatts": gpu_watts,
        "totalWatts": total_watts,
        "vramUsed": vram_used,
        "vramTotal": vram_total,
        "fps": fps,
        "frametime": frametime,
        "hasMangoHud": has_mangohud,
        "insight": insight
    }
    return cached_telemetry

def stream_loop():
    last_game_check = 0
    last_telem_check = 0
    last_media_check = 0
    game = None
    client = None
    
    while True:
        now = time.time()
        
        if os.path.exists("/tmp/caelestia_gamedeck_force_test.json"):
            try:
                with open("/tmp/caelestia_gamedeck_force_test.json") as f:
                    t_data = json.load(f)
                print(json.dumps(t_data), flush=True)
                time.sleep(0.5)
                continue
            except Exception:
                pass

        if now - last_game_check >= 2.0:
            game, client = find_active_game()
            last_game_check = now
            
        if not game:
            cleanup_mangohud_logs()
            print(json.dumps({"active": False}), flush=True)
            time.sleep(1.0)
            continue
            
        if now - last_telem_check >= 1.2:
            update_telemetry()
            last_telem_check = now

        if now - last_media_check >= 1.5:
            update_media()
            last_media_check = now

        client_pid = client.get("pid") if client else None
        proc_uptime = get_process_uptime(client_pid)
        session_dur = proc_uptime if (proc_uptime is not None and proc_uptime > 0) else 0
        
        ambient = get_cover_ambient_colors(game.get("cover", ""))
        
        total_play = game.get("playtime", 0.0)
        total_str = f"{total_play:.1f} hrs" if total_play > 0 else "Primera vez"

        msg = {
            "active": True,
            "name": game.get("name", "Juego"),
            "cover": game.get("cover", ""),
            "banner": game.get("coverRemote", ""),
            "sessionSeconds": int(session_dur),
            "sessionFormatted": format_time(session_dur),
            "totalPlaytime": total_str,
            "ambient": ambient,
            "telemetry": cached_telemetry,
            "media": cached_media or {"active": False}
        }
        try:
            print(json.dumps(msg), flush=True)
        except (BrokenPipeError, IOError):
            sys.exit(0)
        time.sleep(0.40)

def update_tick():
    game, client = find_active_game()
    now = time.time()
    
    sessions = {}
    if os.path.exists(SESSION_TRACK_PATH):
        try:
            with open(SESSION_TRACK_PATH, "r") as f:
                sessions = json.load(f)
        except Exception:
            sessions = {}

    if not game:
        cleaned = {k: v for k, v in sessions.items() if isinstance(v, dict) and (now - v.get("last_seen", 0) < 300)}
        try:
            with open(SESSION_TRACK_PATH, "w") as f:
                json.dump(cleaned, f)
        except Exception:
            pass

        state = {"active": False}
        with open(OUTPUT_STATE_PATH + ".tmp", "w") as f:
            json.dump(state, f)
        os.replace(OUTPUT_STATE_PATH + ".tmp", OUTPUT_STATE_PATH)
        return state

    game_id = str(game.get("id") or game.get("name"))
    client_pid = client.get("pid") if client else None
    proc_uptime = get_process_uptime(client_pid)
    
    sess = sessions.get(game_id) if isinstance(sessions.get(game_id), dict) else None
    
    if sess and (now - sess.get("last_seen", now) < 180):
        start_time = sess.get("start", now)
    else:
        start_time = now - (proc_uptime if proc_uptime else 0)
        
    sessions[game_id] = {
        "start": start_time,
        "last_seen": now
    }
    try:
        with open(SESSION_TRACK_PATH, "w") as f:
            json.dump(sessions, f)
    except Exception:
        pass
        
    if proc_uptime is not None and proc_uptime > 0:
        session_dur = proc_uptime
    else:
        session_dur = max(0, now - start_time)
        
    ambient = get_cover_ambient_colors(game.get("cover", ""))
    telem = update_telemetry()
    media = update_media()
    
    total_play = game.get("playtime", 0.0)
    total_str = f"{total_play:.1f} hrs" if total_play > 0 else "Primera vez"

    state = {
        "active": True,
        "name": game.get("name", "Juego"),
        "cover": game.get("cover", ""),
        "banner": game.get("coverRemote", ""),
        "sessionSeconds": int(session_dur),
        "sessionFormatted": format_time(session_dur),
        "totalPlaytime": total_str,
        "ambient": ambient,
        "telemetry": telem,
        "media": media
    }
    
    with open(OUTPUT_STATE_PATH + ".tmp", "w") as f:
        json.dump(state, f)
    os.replace(OUTPUT_STATE_PATH + ".tmp", OUTPUT_STATE_PATH)
    return state

if __name__ == "__main__":
    if "--stream" in sys.argv:
        stream_loop()
    else:
        res = update_tick()
        print(json.dumps(res, indent=2))
