import json
import math
from datetime import datetime
from pathlib import Path

import tomlkit

DEFAULTS = {
    "sound": "",
    "interval": 7200,
    "messages": {
        "restart": {"count": 10, "delay": 1, "text": "Restart!"},
        "kick": "Kick!",
    },
    "vote": {
        "voted": "Voted for {type}", "start": "Starting restart",
        "delay": "Restart was delayed", "notification": "Restart notification",
    },
    "night": {"start": "23:00", "end": "05:00"},
    "toast": {"title": "Restart", "message": "Restart in {minutes}"},
    "hub": {"ip": "127.0.0.1", "port": 25565},
}


def _merge(default, given):
    if not isinstance(given, dict):
        raise ValueError("configuration root and nested sections must be tables")  # noqa: TRY004 - invalid config value
    result = dict(default)
    for key, value in given.items():
        if key in default and isinstance(default[key], dict):
            result[key] = _merge(default[key], value)
        else:
            result[key] = value
    return result


def validate_config(config):
    config = _merge(DEFAULTS, config)

    def text(path):
        value = config
        for part in path.split("."):
            value = value[part]
        if not isinstance(value, str):
            raise ValueError(f"{path} must be a string")  # noqa: TRY004 - invalid config value
    text("sound")
    text("messages.restart.text")
    text("messages.kick")
    text("vote.voted")
    text("vote.start")
    text("vote.delay")
    text("vote.notification")
    text("toast.title")
    text("toast.message")
    text("hub.ip")
    for key in ("night.start", "night.end"):
        text(key)
        try:
            section, name = key.split(".")
            value = config[section][name]
            if datetime.strptime(value, "%H:%M").strftime("%H:%M") != value:
                raise ValueError("time must use HH:MM")
        except ValueError as exc:
            raise ValueError(f"{key} must be a valid HH:MM time") from exc
    interval = config["interval"]
    delay = config["messages"]["restart"]["delay"]
    count = config["messages"]["restart"]["count"]
    if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not math.isfinite(interval) or interval <= 0:
        raise ValueError("interval must be a positive finite number of seconds")
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise ValueError("messages.restart.count must be a positive integer")
    if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < 0:
        raise ValueError("messages.restart.delay must be a nonnegative finite number of seconds")
    port = config["hub"]["port"]
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("hub.port must be an integer from 1 to 65535")
    return config


def load_configuration(plugin):
    data_folder = Path(plugin.data_folder)
    target = data_folder / "config.toml"
    if not target.exists():
        legacy = data_folder / "conf.json"
        if not legacy.exists():
            legacy = Path.cwd() / "plugins/configuration/restart/conf.json"
        if legacy.is_file():
            with legacy.open(encoding="utf-8") as stream:
                previous = json.load(stream)
            if isinstance(previous, dict) and previous.get("sound", "") is None:
                previous["sound"] = ""  # TOML has no null; both values disable the sound.
            migrated = validate_config(previous)
            data_folder.mkdir(parents=True, exist_ok=True)
            target.write_text(tomlkit.dumps(migrated), encoding="utf-8")
        else:
            plugin.save_default_config()
    if not target.is_file():
        raise ValueError(f"Missing plugin configuration: {target}")
    with target.open("r", encoding="utf-8") as stream:
        loaded = tomlkit.parse(stream.read()).unwrap()
    config = validate_config(loaded)
    plugin.logger.info(f"Loaded restart configuration from {target}")
    return config
