from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from make_identity_patch import (  # noqa: E402
    EN_EXCLUDED_KEYS, EN_FIXED_VALUES, EN_L10N, rebrand_arb, rebrand_l10n_dart,
)

L10N = REPO / "upstream" / "lib" / "l10n"
APP = "SOULFLIX"


@pytest.mark.parametrize("arb_name", [a for a, _ in EN_L10N])
def test_en_arb_values_have_no_moonfin_except_documented(arb_name):
    original = (L10N / arb_name).read_text()
    new_text, changed = rebrand_arb(original, APP)
    before, after = json.loads(original), json.loads(new_text)
    assert list(after) == list(before)  # keys and their order untouched
    leftovers = {k: v for k, v in after.items()
                 if not k.startswith("@") and isinstance(v, str) and "Moonfin" in v
                 and k not in EN_EXCLUDED_KEYS}
    assert leftovers == {}
    for k in EN_EXCLUDED_KEYS:
        assert after.get(k) == before.get(k)
    for k, v in EN_FIXED_VALUES.items():
        if k in before:
            assert after[k] == v
    # Only values change: every changed line still starts with its own key.
    assert len(changed) > 30


def test_en_dart_getters_follow_the_arb():
    dart = (L10N / "app_localizations_en.dart").read_text()
    all_changed = {}
    for arb_name, header in EN_L10N:
        _, changed = rebrand_arb((L10N / arb_name).read_text(), APP)
        dart = rebrand_l10n_dart(dart, header, changed, APP)
        all_changed.update(changed)
    # Every remaining 'Moonfin' inside a string literal belongs to an excluded key
    # (or is the untouched appTitle of another class, which there is none of here).
    members = re.split(r"\n  @override\n", dart)
    for m in members:
        name = re.match(r"\s*String (?:get )?(\w+)", m)
        if not name:
            continue
        text = m.replace(name.group(1), "")
        if "Moonfin" in text:
            assert name.group(1) in EN_EXCLUDED_KEYS, m[:200]
    assert "String get themeMoonfin => 'Classic';" in dart


def test_committed_patch_has_the_en_pass():
    patch = (REPO / "branding" / "patches" / "01-identity.patch").read_text()
    assert '+  "themeMoonfin": "Classic",' in patch
    assert '+  "loadingAnimationImageMoonfinLogo": "SOULFLIX Logo",' in patch
    assert '+  "loadingAnimationImageMoonfinPhases": "SOULFLIX Phases",' in patch
    assert "+  if (PlatformDetection.isIOS) return 'SOULFLIX for iOS';" in patch
    assert "'SOULFLIX User'" in patch
    # Exclusions are really kept.
    assert '"settingsSupportMoonfin": "Support SOULFLIX"' not in patch
    assert "Moonbase" not in "".join(l for l in patch.splitlines() if l.startswith("+") and "SOULFLIX" in l)


def test_live_remote_search_still_works_between_soulflix_devices():
    """remote_control_dialog keys live search off the client name, which is now SOULFLIX."""
    patch = (REPO / "branding" / "patches" / "01-identity.patch").read_text()
    block = patch.split("diff --git a/lib/ui/widgets/remote_control_dialog.dart")[1].split("diff --git")[0]
    assert "+          liveUpdates: _isCoreClient(session['Client']?.toString())," in block
    assert "+  return c.contains('moonfin') || c.contains('soulflix');" in block


def test_leftover_user_visible_literals_rebranded():
    patch = (REPO / "branding" / "patches" / "01-identity.patch").read_text()
    for line in ("+                        const AhKicker('SOULFLIX'),",
                 "+      title: nowPlaying['Name'] as String? ?? 'SOULFLIX',",
                 "+        return const DBusString('SOULFLIX');"):
        assert line in patch, line


def test_silo_refusal_source_text_matches_the_en_string():
    """silo_strings_test.dart: en.siloPlaybackUpdateRequired == siloUpgradeRequiredMessage."""
    patch = (REPO / "branding" / "patches" / "01-identity.patch").read_text()
    new = "This Silo server needs a newer version of SOULFLIX to play."
    assert f"+    '{new}';" in patch
    assert f'+  "siloPlaybackUpdateRequired": "{new}",' in patch


@pytest.mark.parametrize("old", ["3.1.1+30000165", "3.1.0+30000163"])
def test_version_edit_matches_any_upstream_version(tmp_path, old):
    import make_identity_patch as m
    (tmp_path / "pubspec.yaml").write_text(f"name: x\nversion: {old}\ndependencies:\n")
    m.edit_re(tmp_path, "pubspec.yaml", m.VERSION_LINE, f"version: {m.VERSION}")
    assert (tmp_path / "pubspec.yaml").read_text() == f"name: x\nversion: {m.VERSION}\ndependencies:\n"


@pytest.mark.parametrize("text", ["name: x\n", "version: 1.0.0+1\nversion: 2.0.0+2\n"])
def test_version_edit_still_fails_loudly(tmp_path, text):
    import make_identity_patch as m
    (tmp_path / "pubspec.yaml").write_text(text)
    with pytest.raises(m.PatchError):
        m.edit_re(tmp_path, "pubspec.yaml", m.VERSION_LINE, "version: 9.9.9+9")
