import json


BASE_REQUIRED_KEYS = {"UPSCALE", "SECONDS_BETWEEN_CHECKING_UPDATES"}
DEFAULT_CONFIG = {
    "ENABLED_PLUGINS": ["calendar", "timestamp", "memused"],
    "SECONDS_BETWEEN_POPUPS": 10,
}


def load_config(path="config.json"):
    with open(path, "r", encoding="utf-8") as config_file:
        return json.load(config_file)


def validate_config(config):
    normalized_config = dict(DEFAULT_CONFIG)
    normalized_config.update(config)

    missing_keys = sorted(BASE_REQUIRED_KEYS - set(normalized_config.keys()))
    if missing_keys:
        raise ValueError(
            "config.json is missing required keys: {}".format(", ".join(missing_keys))
        )

    _validate_base_config(normalized_config)

    return normalized_config


def _validate_base_config(config):
    _require_positive_int(config, "UPSCALE")
    _require_positive_number(config, "SECONDS_BETWEEN_CHECKING_UPDATES")
    _require_positive_number(config, "SECONDS_BETWEEN_POPUPS")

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


def _require_positive_int(config, key):
    value = config.get(key)
    if not isinstance(value, int) or value <= 0:
        raise ValueError("{} must be a positive integer".format(key))


def _require_positive_number(config, key):
    value = config.get(key)
    if not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("{} must be a positive number".format(key))
