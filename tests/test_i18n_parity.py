"""CI parity checks for bilingual EN / zh-CN catalogs and placeholder consistency (L1-L3)."""

from pathlib import Path
import re

from packages.contracts.i18n import (
    SUPPORTED_LOCALES,
    SYSTEM_MESSAGES,
    render_localized_alert,
    translate_key,
)

ROOT = Path(__file__).resolve().parents[1]
WEB_MESSAGES_TS = ROOT / "apps" / "web" / "src" / "core" / "i18n" / "messages.ts"
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def test_python_system_messages_en_and_zh_keys_and_placeholders_match() -> None:
    assert set(SYSTEM_MESSAGES.keys()) == set(SUPPORTED_LOCALES)
    en_map = SYSTEM_MESSAGES["en"]
    zh_map = SYSTEM_MESSAGES["zh-CN"]

    assert set(en_map.keys()) == set(zh_map.keys()), (
        f"Key mismatch: only_en={set(en_map) - set(zh_map)}, only_zh={set(zh_map) - set(en_map)}"
    )

    for key, en_tpl in en_map.items():
        zh_tpl = zh_map[key]
        assert en_tpl.strip(), f"Empty en translation for {key}"
        assert zh_tpl.strip(), f"Empty zh-CN translation for {key}"
        en_vars = set(PLACEHOLDER_RE.findall(en_tpl))
        zh_vars = set(PLACEHOLDER_RE.findall(zh_tpl))
        assert en_vars == zh_vars, f"Placeholder mismatch for '{key}': en={en_vars}, zh-CN={zh_vars}"


def test_web_messages_ts_en_and_zh_keys_match() -> None:
    source = WEB_MESSAGES_TS.read_text(encoding="utf-8")
    en_match = re.search(r"  en:\s*\{(.*?)\n  \},\n  \"zh-CN\":\s*\{(.*?)\n  \},", source, re.S)
    assert en_match is not None, "Could not locate en and zh-CN blocks in apps/web/src/core/i18n/messages.ts"

    en_block, zh_block = en_match.group(1), en_match.group(2)
    key_re = re.compile(r"^\s*([a-zA-Z0-9_]+):", re.M)
    en_keys = key_re.findall(en_block)
    zh_keys = key_re.findall(zh_block)
    assert en_keys == zh_keys, f"Web i18n key mismatch: en={en_keys}, zh-CN={zh_keys}"

    # Verify placeholder sets match for every string value in Web messages
    pair_re = re.compile(r'^\s*([a-zA-Z0-9_]+):\s*"([^"]*)"', re.M)
    en_vals = dict(pair_re.findall(en_block))
    zh_vals = dict(pair_re.findall(zh_block))
    assert set(en_vals.keys()) == set(zh_vals.keys())
    for k, en_str in en_vals.items():
        assert set(PLACEHOLDER_RE.findall(en_str)) == set(PLACEHOLDER_RE.findall(zh_vals[k]))


def test_unknown_alert_code_falls_back_gracefully_with_diagnostic_code() -> None:
    alert = {"code": "vendor.custom_42", "sample_key": "s-99", "params": {"detail": "boom"}}
    en_rendered = render_localized_alert(alert, "en")
    zh_rendered = render_localized_alert(alert, "zh-CN")

    assert "vendor.custom_42" in en_rendered["localized_message"]
    assert "vendor.custom_42" in zh_rendered["localized_message"]
    assert en_rendered["localized_message"] != zh_rendered["localized_message"]
    assert translate_key("en", "eval.alert.missing_prediction", {"sample_key": "utt-7"}) == (
        "Missing prediction for sample utt-7."
    )
    assert translate_key("zh-CN", "eval.alert.missing_prediction", {"sample_key": "utt-7"}) == (
        "测试样本 utt-7 缺少预测结果。"
    )
