import json


BASE_REQUIRED_KEYS = {"UPSCALE", "SECONDS_BETWEEN_CHECKING_UPDATES"}
DEFAULT_CONFIG = {
    "SECONDS_BETWEEN_POPUPS": 10,
    "PLUGIN_CACHE_DIR": ".plugin_cache",
}


def load_config(path="config.json"):
    with open(path, "r", encoding="utf-8") as config_file:
        loaded_config = json.load(config_file)

    return validate_config(loaded_config)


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

    cache_dir = config.get("PLUGIN_CACHE_DIR")
    if not isinstance(cache_dir, str) or not cache_dir.strip():
        raise ValueError("PLUGIN_CACHE_DIR must be a non-empty string")


def _require_positive_int(config, key):
    value = config.get(key)
    if not isinstance(value, int) or value <= 0:
        raise ValueError("{} must be a positive integer".format(key))


def _require_positive_number(config, key):
    value = config.get(key)
    if not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("{} must be a positive number".format(key))
