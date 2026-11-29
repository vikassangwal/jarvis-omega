return {"success": True, "killed": killed, "message": f"Closed {app}"}

        except Exception as e:
            return {"success": False, "error": str(e)}


async def _tool_volume_control(self, params: dict) -> dict:
    action = params.get("action", "get")
    value = params.get("value", 50)
    step = params.get("step", 10)

    try:
        if IS_MACOS:
            return await _volume_macos(action, value, step)
        elif IS_WINDOWS:
            return await _volume_windows(action, value, step)
        elif IS_LINUX:
            return await _volume_linux(action, value, step)
        else:
            return {"success": False, "error": f"Unsupported platform: {SYSTEM}"}

    except Exception as e:
        return {"success": False, "error": str(e)}


async def _volume_macos(action: str, value: int, step: int) -> dict:
    import subprocess

    if action == "get":
        result = subprocess.run(
            ["osascript", "-e", "output volume of (get volume settings)"],
            capture_output=True, text=True
        )
        return {"success": True, "volume": int(result.stdout.strip()), "muted": False}

    elif action == "set":
        subprocess.run(["osascript", "-e", f"set volume output volume {max(0, min(100, value))}"])
        return {"success": True, "volume": value}

    elif action in ["up", "down"]:
        delta = step if action == "up" else -step
        subprocess.run(["osascript", "-e", f"set volume output volume (output volume of (get volume settings) + {delta})"])
        # Get new volume
        result = subprocess.run(
            ["osascript", "-e", "output volume of (get volume settings)"],
            capture_output=True, text=True
        )
        return {"success": True, "volume": int(result.stdout.strip())}

    elif action == "mute":
        subprocess.run(["osascript", "-e", "set volume output muted true"])
        return {"success": True, "muted": True}

    elif action == "unmute":
        subprocess.run(["osascript", "-e", "set volume output muted false"])
        return {"success": True, "muted": False}

    elif action == "toggle_mute":
        subprocess.run(["osascript", "-e", "set volume output muted not (output muted of (get volume settings))"])
        return {"success": True, "message": "Toggled mute"}

    return {"success": False, "error": f"Unknown action: {action}"}


async def _volume_windows(action: str, value: int, step: int) -> dict:
    # Windows volume control via nircmd or pycaw
    # Simplified - would need pycaw for full implementation
    return {"success": False, "error": "Windows volume control requires pycaw/nircmd"}


async def _volume_linux(action: str, value: int, step: int) -> dict:
    import subprocess

    if action == "get":
        result = subprocess.run(
            ["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
            capture_output=True, text=True
        )
        return {"success": True, "raw": result.stdout.strip()}

    elif action == "set":
        subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{max(0, min(100, value))}%"])
        return {"success": True, "volume": value}

    elif action in ["up", "down"]:
        delta = f"+{step}%" if action == "up" else f"-{step}%"
        subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", delta])
        return {"success": True, "message": f"Volume {action}"}

    elif action == "mute":
        subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"])
        return {"success": True, "muted": True}

    elif action == "unmute":
        subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"])
        return {"success": True, "muted": False}

    return {"success": False, "error": f"Unknown action: {action}"}


async def screen_capture(params: dict) -> dict:
    output = params.get("output", "screenshot.png")
    region = params.get("region")
    format = params.get("format", "png")

    output_path = _workspace.resolve_path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        import mss

        with mss.mss() as sct:
            if region:
                monitor = {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
            else:
                monitor = sct.monitors[0]

            screenshot = sct.grab(monitor)

            import cv2
            import numpy as np
            img = np.array(screenshot)
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

            if format == "jpg":
                cv2.imwrite(str(output_path), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
            else:
                cv2.imwrite(str(output_path), img)

        return {
            "success": True,
            "path": str(output_path),
            "size": output_path.stat().st_size,
        }

    except ImportError:
        return {"success": False, "error": "mss not installed"}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def power_control(params: dict) -> dict:
    action = params.get("action", "")
    delay = params.get("delay", 0)

    if delay > 0:
        await asyncio.sleep(delay)

    try:
        if action == "sleep":
            if IS_MACOS:
                subprocess.run(["pmset", "sleepnow"])
            elif IS_WINDOWS:
                subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
            elif IS_LINUX:
                subprocess.run(["systemctl", "suspend"])
            return {"success": True, "action": "sleep"}

        elif action == "hibernate":
            if IS_MACOS:
                subprocess.run(["pmset", "hibernatemode", "25"])
                subprocess.run(["pmset", "sleepnow"])
            elif IS_WINDOWS:
                subprocess.run(["shutdown", "/h"])
            elif IS_LINUX:
                subprocess.run(["systemctl", "hibernate"])
            return {"success": True, "action": "hibernate"}

        elif action == "shutdown":
            if IS_MACOS:
                subprocess.run(["osascript", "-e", 'tell app "System Events" to shut down'])
            elif IS_WINDOWS:
                subprocess.run(["shutdown", "/s", "/t", "0"])
            elif IS_LINUX:
                subprocess.run(["systemctl", "poweroff"])
            return {"success": True, "action": "shutdown"}

        elif action == "restart":
            if IS_MACOS:
                subprocess.run(["osascript", "-e", 'tell app "System Events" to restart'])
            elif IS_WINDOWS:
                subprocess.run(["shutdown", "/r", "/t", "0"])
            elif IS_LINUX:
                subprocess.run(["systemctl", "reboot"])
            return {"success": True, "action": "restart"}

        elif action == "lock":
            if IS_MACOS:
                subprocess.run(["pmset", "displaysleepnow"])
            elif IS_WINDOWS:
                subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])
            elif IS_LINUX:
                subprocess.run(["loginctl", "lock-session"])
            return {"success": True, "action": "lock"}

        return {"success": False, "error": f"Unknown action: {action}"}

    except Exception as e:
        return {"success": False, "error": str(e)}


async def service_control(params: dict) -> dict:
    service = params.get("service", "")
    action = params.get("action", "status")

    if not service:
        return {"success": False, "error": "Service name required"}

    if IS_WINDOWS:
        return {"success": False, "error": "Use Windows Services manager"}

    try:
        actions = {
            "start": ["systemctl", "start", service],
            "stop": ["systemctl", "stop", service],
            "restart": ["systemctl", "restart", service],
            "status": ["systemctl", "status", service],
            "enable": ["systemctl", "enable", service],
            "disable": ["systemctl", "disable", service],
        }

        if action not in actions:
            return {"success": False, "error": f"Unknown action: {action}"}

        result = subprocess.run(actions[action], capture_output=True, text=True, timeout=30)

        return {
            "success": result.returncode == 0,
            "service": service,
            "action": action,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

    except Exception as e:
        return {"success": False, "error": str(e)}


async def network_info(params: dict) -> dict:
    detailed = params.get("detailed", True)

    try:
        info = {}

        # Interfaces
        interfaces = {}
        for name, addrs in psutil.net_if_addrs().items():
            interfaces[name] = [
                {"family": str(addr.family), "address": addr.address, "netmask": addr.netmask, "broadcast": addr.broadcast}
                for addr in addrs
            ]
        info["interfaces"] = interfaces

        # Stats
        net_io = psutil.net_io_counters()
        info["io"] = {
            "bytes_sent": net_io.bytes_sent,
            "bytes_recv": net_io.bytes_recv,
            "packets_sent": net_io.packets_sent,
            "packets_recv": net_io.packets_recv,
            "errin": net_io.errin,
            "errout": net_io.errout,
            "dropin": net_io.dropin,
            "dropout": net_io.dropout,
        }

        if detailed:
            # Per-interface stats
            per_nic = psutil.net_io_counters(pernic=True)
            info["per_interface"] = {
                name: stat._asdict() for name, stat in per_nic.items()
            }

            # Connections
            connections = psutil.net_connections(kind="inet")
            info["connections"] = [
                {
                    "fd": c.fd,
                    "family": str(c.family),
                    "type": str(c.type),
                    "laddr": f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else None,
                    "raddr": f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else None,
                    "status": c.status,
                    "pid": c.pid,
                }
                for c in connections[:50]
            ]

        return {"success": True, "info": info}

    except Exception as e:
        return {"success": False, "error": str(e)}


async def disk_usage(params: dict) -> dict:
    path = params.get("path", "/")

    try:
        usage = psutil.disk_usage(path)
        return {
            "success": True,
            "path": path,
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
            "percent": usage.percent,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def register_system_tools(registry: ToolRegistry) -> None:
    tools = [
        ("system_info", system_info, "Get comprehensive system information", [
            ToolParameter("detailed", "boolean", "Include detailed metrics", default=True),
        ], {"requires_approval": False, "sandboxed": False}),

        ("process_list", process_list, "List running processes", [
            ToolParameter("sort_by", "string", "Sort by: cpu, memory, name, pid", default="cpu"),
            ToolParameter("limit", "integer", "Maximum results", default=50),
            ToolParameter("filter", "string", "Filter by name substring"),
        ], {"requires_approval": False, "sandboxed": False}),

        ("process_kill", process_kill, "Kill process by PID", [
            ToolParameter("pid", "integer", "Process ID", required=True),
            ToolParameter("force", "boolean", "Force kill (SIGKILL)", default=False),
        ], {"requires_approval": True, "sandboxed": False}),

        ("app_open", app_open, "Open application", [
            ToolParameter("app", "string", "Application name or path", required=True),
            ToolParameter("args", "array", "Command line arguments"),
        ], {"requires_approval": False, "sandboxed": False}),

        ("app_close", app_close, "Close application by name", [
            ToolParameter("app", "string", "Application name", required=True),
        ], {"requires_approval": False, "sandboxed": False}),

        ("volume_control", volume_control, "Control system volume", [
            ToolParameter("action", "string", "Action: get, set, up, down, mute, unmute, toggle_mute", required=True),
            ToolParameter("value", "integer", "Volume level 0-100", default=50),
            ToolParameter("step", "integer", "Step for up/down", default=10),
        ], {"requires_approval": False, "sandboxed": False}),

        ("screen_capture", screen_capture, "Capture screenshot", [
            ToolParameter("output", "string", "Output path", default="screenshot.png"),
            ToolParameter("region", "array", "Region: [x, y, width, height]"),
            ToolParameter("format", "string", "Image format: png, jpg", default="png"),
        ], {"requires_approval": False, "sandboxed": False}),

        ("power_control", power_control, "Power management", [
            ToolParameter("action", "string", "Action: sleep, hibernate, shutdown, restart, lock", required=True),
            ToolParameter("delay", "integer", "Delay in seconds", default=0),
        ], {"requires_approval": True, "sandboxed": False}),

        ("service_control", service_control, "System service control", [
            ToolParameter("service", "string", "Service name", required=True),
            ToolParameter("action", "string", "Action: start, stop, restart, status, enable, disable", default="status"),
        ], {"requires_approval": True, "sandboxed": False}),

        ("network_info", network_info, "Get network information", [
            ToolParameter("detailed", "boolean", "Include detailed stats", default=True),
        ], {"requires_approval": False, "sandboxed": False}),

        ("disk_usage", disk_usage, "Get disk usage", [
            ToolParameter("path", "string", "Path to check", default="/"),
        ], {"requires_approval": False, "sandboxed": False}),
    ]

    for name, func, desc, params, extra in tools:
        metadata = ToolMetadata(
            name=name,
            description=desc,
            category="system",
            parameters=params,
            returns={"type": "object"},
            sandboxed=extra.get("sandboxed", False),
            requires_approval=extra.get("requires_approval", False),
            tags=["system", "os", "monitoring"],
        )
        registry.register(name, func, metadata)

    logger.info("Registered system tools")


__all__ = [
    "register_system_tools",
]