"""Hide maintenance config rows from the settings forms (script-author tuning knobs).

User requests (2026-08-24): the daily-use expand views should show
action-relevant rows only.  Recognition thresholds, wait/retry budgets,
pixel ratios, keyword hit counts, scroll counts and test-harness toggles are
tuning the user prefers to change in the source rather than in the UI.
This marks them ``config_type[key]['hidden']``, which the shell's
``config_form`` skips, and strips the key from every ``sub_configs`` rule.

Nothing is deleted: config values keep their saved or default state and the
tasks keep reading them.  Removing a token from ``HIDDEN_CONFIG_TOKENS``
restores the rows on the next start.
"""

from __future__ import annotations

from ok import Logger

logger = Logger.get_logger(__name__)

# "秒数" covers 等待秒数/确认秒数/间隔秒数/宽限秒数; "次数" covers 重试次数/
# 滚轮次数/最多点击次数.
HIDDEN_CONFIG_TOKENS = ("阈值", "秒数", "分钟", "像素", "命中", "次数", "测试")
# A player's own choice whose name holds one of the tokens (Leo 2026-12-28
# 「介面也要說用家具幣補充次數」).
SHOWN_KEYS = frozenset({"用装饰币补充次数"})


def _matches(key) -> bool:
    text = str(key)
    if text in SHOWN_KEYS:
        return False
    return not text.startswith("_") and any(token in text for token in HIDDEN_CONFIG_TOKENS)


def mark_hidden_config_keys(task) -> int:
    """Inject ``hidden`` into the task's config_type for token-matching keys.

    Returns how many keys were hidden (0 — and the task untouched — when
    nothing matches).
    """
    config_type = getattr(task, "config_type", None)
    if not isinstance(config_type, dict):
        config_type = {}

    keys = set(config_type)
    config = getattr(task, "config", None)
    if hasattr(config, "keys"):
        keys |= set(config.keys())
    description = getattr(task, "config_description", None)
    if isinstance(description, dict):
        keys |= set(description)
    hidden = {key for key in keys if _matches(key)}
    if not hidden:
        return 0
    task.config_type = config_type

    for key in hidden:
        the_type = config_type.get(key)
        if isinstance(the_type, dict):
            merged = dict(the_type)
        else:
            merged = {"type": the_type} if the_type is not None else {}
        merged["hidden"] = True
        config_type[key] = merged

    for the_type in config_type.values():
        if not isinstance(the_type, dict):
            continue
        rules = the_type.get("sub_configs")
        if not isinstance(rules, dict):
            continue
        for value, rule_keys in list(rules.items()):
            if isinstance(rule_keys, str):
                rule_keys = [rule_keys]
            if not isinstance(rule_keys, list):
                continue
            filtered = [key for key in rule_keys if key not in hidden]
            if len(filtered) != len(rule_keys):
                rules[value] = filtered
    return len(hidden)
