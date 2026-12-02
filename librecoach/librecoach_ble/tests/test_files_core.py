"""Download, cleanup, import-code, and import-page rules."""
import json
import os
import re

import pytest

from librecoach_ble import import_page
from librecoach_ble.files_core import (
    ImportCodes,
    is_valid_filename,
    resolve_export,
    stale_exports,
)


@pytest.mark.parametrize(
    "name",
    ["librecoach_config.json", "Newmar_Dutch-Star_2021.json", "a", "x" * 128],
)
def test_export_names_node_red_writes_are_valid(name):
    assert is_valid_filename(name)


@pytest.mark.parametrize(
    "name",
    ["", ".", "..", "../secrets.yaml", "a/b.json", "a\\b.json", "x" * 129,
     "name with space.json", "%2e%2e", None, 7],
)
def test_names_that_could_leave_the_folder_are_refused(name):
    assert not is_valid_filename(name)


def test_resolve_export_stays_inside_the_export_folder(tmp_path):
    assert resolve_export(tmp_path, "a.json") == (tmp_path / "a.json").resolve()
    assert resolve_export(tmp_path, "../a.json") is None
    assert resolve_export(tmp_path, "..") is None


def test_resolve_export_refuses_a_symlink_pointing_outside(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    exports = tmp_path / "exports"
    exports.mkdir()
    (exports / "link.json").symlink_to(outside)
    assert resolve_export(exports, "link.json") is None


def test_stale_exports_selects_only_old_regular_files(tmp_path):
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    old.write_text("{}")
    new.write_text("{}")
    os.utime(old, (1000, 1000))
    os.utime(new, (9000, 9000))
    (tmp_path / "sub").mkdir()

    assert stale_exports(tmp_path, now=10000, max_age=5000) == [old]


def test_stale_exports_tolerates_a_missing_folder(tmp_path):
    assert stale_exports(tmp_path / "missing", now=0, max_age=1) == []


def test_import_code_is_single_use():
    codes = ImportCodes(ttl=60)
    code = codes.mint(now=0)
    assert codes.take(code, now=1) == 60
    assert codes.take(code, now=2) is None


def test_import_code_expires():
    codes = ImportCodes(ttl=60)
    code = codes.mint(now=0)
    assert codes.take(code, now=60) is None


def test_failed_upload_restores_the_code_until_it_expires():
    codes = ImportCodes(ttl=60)
    code = codes.mint(now=0)
    expiry = codes.take(code, now=1)
    codes.restore(code, expiry, now=2)
    assert codes.take(code, now=3) == expiry

    codes.restore(code, expiry, now=61)
    assert codes.take(code, now=61) is None


@pytest.mark.parametrize("code", [None, "", "guess", 42])
def test_unknown_codes_are_refused(code):
    codes = ImportCodes(ttl=60)
    codes.mint(now=0)
    assert codes.take(code, now=1) is None


def test_codes_are_unguessable_and_distinct():
    codes = ImportCodes(ttl=60)
    issued = {codes.mint(now=0) for _ in range(50)}
    assert len(issued) == 50
    assert all(len(c) >= 40 for c in issued)


def test_import_page_embeds_the_code_and_nonce_without_breaking_out():
    hostile = '</script><script>alert(1)</script>&"'
    page = import_page.render(hostile, "n0nce")

    assert "</script><script>alert(1)" not in page
    match = re.search(r"const importCode = (.*);", page)
    assert json.loads(match.group(1)) == hostile
    assert page.count('nonce="n0nce"') == 2


def test_import_page_never_writes_values_through_innerhtml():
    page = import_page.render("code", "n")
    assert "innerHTML" not in page
    assert "outerHTML" not in page
    assert "insertAdjacentHTML" not in page
    # Inline style attributes and handlers would be blocked by the CSP.
    assert not re.search(r"\sstyle=", page)
    assert not re.search(r"\son[a-z]+=", page)


def test_import_page_policy_allows_only_its_own_nonce():
    policy = import_page.content_security_policy("abc")
    assert "default-src 'none'" in policy
    assert "script-src 'nonce-abc'" in policy
    assert "style-src 'nonce-abc'" in policy
    assert "connect-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy
