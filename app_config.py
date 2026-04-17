import json


BASE_REQUIRED_KEYS = {"UPSCALE", "SECONDS_BETWEEN_CHECKING_UPDATES"}
DEFAULT_CONFIG = {
    "ENABLED_PLUGINS": ["calendar", "timestamp", "memused"],
    "SECONDS_BETWEEN_POPUPS": 10,
    "PLUGIN_CACHE_DIR": ".plugin_cache",
    "REMOTE_CONFIG_INTERVAL": 300,
    "REMOTE_CONFIG_MIN_UPTIME": 30,
    "REMOTE_CONFIG_GIST_FILE": "config.json",
    "REMOTE_CONFIG_GITHUB_TOKEN_ENV": "PI_CAL_GITHUB_TOKEN",
}


def load_config(path="config.json"):
    with open(path, "r", encoding="utf-8") as config_file:
        return json.load(config_file)


def validate_config(config, plugin_classes=()):
    normalized_config = dict(DEFAULT_CONFIG)
    normalized_config.update(config)

    required_keys = set(BASE_REQUIRED_KEYS)
    for plugin_class in plugin_classes:
        required_keys.update(getattr(plugin_class, "required_config_keys", ()))

    missing_keys = sorted(required_keys - set(normalized_config.keys()))
    if missing_keys:
        raise ValueError(
            "config.json is missing required keys: {}".format(", ".join(missing_keys))
        )

    _validate_base_config(normalized_config)

    for plugin_class in plugin_classes:
        validator = getattr(plugin_class, "validate_config", None)
        if callable(validator):
            validator(normalized_config)

    return normalized_config


def _validate_base_config(config):
    _require_positive_int(config, "UPSCALE")
    _require_positive_number(config, "SECONDS_BETWEEN_CHECKING_UPDATES")
    _require_positive_number(config, "SECONDS_BETWEEN_POPUPS")
    _require_positive_number(config, "REMOTE_CONFIG_INTERVAL")
    _require_non_negative_number(config, "REMOTE_CONFIG_MIN_UPTIME")

    cache_dir = config.get("PLUGIN_CACHE_DIR")
    if not isinstance(cache_dir, str) or not cache_dir.strip():
        raise ValueError("PLUGIN_CACHE_DIR must be a non-empty string")

    enabled_plugins = config.get("ENABLED_PLUGINS")
    if not isinstance(enabled_plugins, (list, tuple)):
        raise ValueError("ENABLED_PLUGINS must be a list of plugin aliases")
    if not all(isinstance(alias, str) and alias.strip() for alias in enabled_plugins):
        raise ValueError("ENABLED_PLUGINS entries must be non-empty strings")

    plugin_layout = config.get("PLUGIN_LAYOUT")
    if plugin_layout is not None and not isinstance(plugin_layout, dict):
        raise ValueError("PLUGIN_LAYOUT must be a mapping of plugin aliases to layout specs")
    if isinstance(plugin_layout, dict):
        for alias, layout in plugin_layout.items():
            if not isinstance(alias, str) or not alias.strip():
                raise ValueError("PLUGIN_LAYOUT keys must be non-empty plugin aliases")
            if not isinstance(layout, dict):
                raise ValueError("PLUGIN_LAYOUT entries must be mappings")
            required_layout_keys = {"x", "y"}
            missing_layout_keys = required_layout_keys - set(layout.keys())
            if missing_layout_keys:
                raise ValueError(
                    "PLUGIN_LAYOUT for {} is missing keys: {}".format(
                        alias,
                        ", ".join(sorted(missing_layout_keys)),
                    )
                )
            for key in ("x", "y"):
                value = layout.get(key)
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(
                        "PLUGIN_LAYOUT {}.{} must be a non-empty string".format(alias, key)
                    )

    remote_url = config.get("REMOTE_CONFIG_URL")
    if remote_url is not None and (not isinstance(remote_url, str) or not remote_url.strip()):
        raise ValueError("REMOTE_CONFIG_URL must be a non-empty string when provided")

    gist_file = config.get("REMOTE_CONFIG_GIST_FILE")
    if not isinstance(gist_file, str) or not gist_file.strip():
        raise ValueError("REMOTE_CONFIG_GIST_FILE must be a non-empty string")

    token_env = config.get("REMOTE_CONFIG_GITHUB_TOKEN_ENV")
    if not isinstance(token_env, str) or not token_env.strip():
        raise ValueError("REMOTE_CONFIG_GITHUB_TOKEN_ENV must be a non-empty string")


def _require_positive_int(config, key):
    value = config.get(key)
    if not isinstance(value, int) or value <= 0:
        raise ValueError("{} must be a positive integer".format(key))


def _require_positive_number(config, key):
    value = config.get(key)
    if not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("{} must be a positive number".format(key))


def _require_non_negative_number(config, key):
    value = config.get(key)
    if not isinstance(value, (int, float)) or value < 0:
        raise ValueError("{} must be a non-negative number".format(key))
