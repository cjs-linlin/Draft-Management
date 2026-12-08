from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

import pytest

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "src"))
from native.migration import make_export_html, make_retired_html, export_filename

spec = importlib.util.spec_from_file_location("migration_controller", PROJECT / "build/migrate-native.py")
controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)
TOKEN = "fixture-token-20261208"
HTML = (PROJECT / "src/index.html").read_text(encoding="utf-8")


@pytest.fixture
def work():
    # All test writes stay in this project's isolated native test directory.
    root = PROJECT / "tests/native/test_legacy_export_work"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="case-", dir=root) as directory:
        yield Path(directory)


def fixture():
    sizes = [0, 3, 55, 56, 63, 64, 65, 2 * 1024 * 1024, 2 * 1024 * 1024 + 55]
    assets = {f"media-{i}": bytes((j * 31 + i) % 256 for j in range(size)) for i, size in enumerate(sizes)}
    cards = [{"id": identity, "kind": ["image", "video", "document"][i % 3],
              "name": f"原始素材{i}.bin", "title": f"合成素材{i}", "ext": "bin",
              "type": "application/octet-stream", "size": len(data), "created": 1234567890000 + i}
             for i, (identity, data) in enumerate(assets.items())]
    state = {"version": 1, "activeCategory": "category-2", "categories": [
        {"id": "category-1", "name": "合成分类", "activePage": "page-2", "pages": [
            {"id": "page-1", "text": [{"id": "text-1", "text": "第一卡\n\n保留卡片内空行", "created": 1234567890000},
                                     {"id": "text-2", "text": "第二卡", "created": 1234567890001}], "media": cards},
            {"id": "page-2", "text": [], "media": []}]},
        {"id": "category-2", "name": "空分类", "activePage": "page-3", "pages": [{"id": "page-3", "text": [], "media": []}]}]}
    return state, assets


def synthetic_package(work, token=TOKEN, binding=None):
    state = {"version": 1, "activeCategory": "small-cat", "categories": [{"id": "small-cat", "name": "合成",
        "activePage": "small-page", "pages": [{"id": "small-page", "text": [{"id": "small-text", "text": "隔离正文", "created": 1}], "media": []}]}]}
    path = work / (token + ".zip")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"format": "draftbox-migration-v1", "state": state,
            "media": [], "binding": binding, "export": {"token": token}}))
    return path


def mark_export_success(source, package):
    source.update(export_succeeded=True, package_path=str(package.resolve()), package_sha256=controller.sha256_file(package))


def run_js(work, state, assets, mode="export", **extra):
    request = {"source": str(PROJECT / "src/index.html"), "script": str(PROJECT / "src/native/legacy_export.js"),
               "config": {"mode": mode, "token": TOKEN}, "state": state, "binding": {"name": "合成绑定"},
               "media": [{"id": identity, "base64": base64.b64encode(data).decode()} for identity, data in assets.items()],
               "output": str(work / "package.zip")}
    request.update(extra)
    request_path = work / "request.json"
    request_path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
    result = subprocess.run(["node", str(PROJECT / "tests/native/test_legacy_export_harness.cjs"), str(request_path)],
                            check=True, capture_output=True, encoding="utf-8", timeout=30)
    return json.loads(result.stdout), work / "package.zip"


def test_transform_only_replaces_boot_and_rejects_unknown_baseline():
    exported = make_export_html(HTML, TOKEN)
    retired = make_retired_html(HTML)
    assert "boot().finally(" not in exported
    assert '"mode": "export"' in exported and '"mode": "retired"' in retired
    assert exported[:100] == HTML[:100]
    with pytest.raises(ValueError):
        make_export_html(HTML, "</script>malicious")
    with pytest.raises(ValueError):
        make_export_html(HTML.replace("async function createZip(entries)", "async function replacedZip(entries)"), TOKEN)
    with pytest.raises(ValueError):
        make_retired_html(retired)


def test_full_export_original_zip_and_streaming_sha256(work):
    state, assets = fixture()
    observed, package = run_js(work, state, assets)
    assert observed["status"] == "exported", observed
    assert observed["transactions"] == ["readonly"]
    assert observed["permissionCalls"] == observed["writes"] == 0
    assert observed["downloads"] == 1 and observed["filename"] == export_filename(TOKEN)
    with zipfile.ZipFile(package) as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["state"] == state
        assert manifest["binding"] == {"name": "合成绑定", "status": "unverified", "reason": "permission-not-granted"}
        assert set(archive.namelist()) == {"manifest.json", *(entry["path"] for entry in manifest["media"])}
        for entry in manifest["media"]:
            original = assets[entry["id"]]
            assert archive.read(entry["path"]) == original
            assert entry["size"] == len(original)
            assert entry["sha256"] == hashlib.sha256(original).hexdigest()


def test_original_download_anchor_default_is_allowed_once_while_ui_stays_frozen(work):
    state, assets = fixture()
    observed, package = run_js(work, state, assets, originalDownload=True, clickProbes=True)
    assert observed["status"] == "exported", observed
    assert observed["originalAnchorClickPrevented"] is False
    assert observed["originalDefaultActions"] == observed["downloads"] == 1
    assert observed["filename"] == export_filename(TOKEN)
    assert all(probe["prevented"] for probe in observed["clickProbes"])
    assert observed["secondClickPrevented"] is True and observed["lateClickPrevented"] is True
    assert observed["writes"] == 0
    with zipfile.ZipFile(package) as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("manifest.json"))["state"] == state


@pytest.mark.parametrize("variant", ["missing", "orphan", "active_category", "active_page", "duplicate_id", "bad_metadata", "missing_time", "no_database", "oversized"])
def test_incomplete_export_refused_without_download(work, variant):
    state, assets = fixture()
    extra = {}
    if variant == "missing": assets.pop("media-0")
    elif variant == "orphan": assets["orphan"] = b"unreferenced"
    elif variant == "active_category": state["activeCategory"] = "missing"
    elif variant == "active_page": state["categories"][0]["activePage"] = "page-3"
    elif variant == "duplicate_id": state["categories"][0]["pages"][0]["text"][1]["id"] = "text-1"
    elif variant == "bad_metadata": del state["categories"][0]["pages"][0]["media"][0]["title"]
    elif variant == "missing_time": del state["categories"][0]["pages"][0]["text"][0]["created"]
    elif variant == "no_database": extra["noDatabase"] = True
    elif variant == "oversized":
        cards = state["categories"][0]["pages"][0]["media"]
        cards[:] = [cards[0]]
        cards[0]["size"] = 0x100000000
        assets = {}
        extra["media"] = [{"id": cards[0]["id"], "oversized": True}]
    observed, package = run_js(work, state, assets, **extra)
    assert observed["status"] == "failed", observed
    assert observed["downloads"] == 0 and not package.exists()
    assert observed["writes"] == observed["permissionCalls"] == 0


def test_retirement_is_readonly(work):
    state, assets = fixture()
    observed, package = run_js(work, state, assets, mode="retired")
    assert observed["status"] == "retired" and observed["rendered"]
    assert observed["transactions"] == ["readonly"]
    assert observed["writes"] == observed["permissionCalls"] == observed["downloads"] == 0
    assert not package.exists()


@pytest.mark.parametrize("permission", ["prompt", "denied"])
def test_binding_permission_not_granted_exports_safely_without_reads_or_requests(work, permission):
    state, assets = fixture()
    observed, package = run_js(work, state, assets, folderFixture={"permission": permission, "rootId": "fixture-root-20261208"})
    assert observed["status"] == "exported"
    assert observed["permissionQueries"] == 1 and observed["permissionCalls"] == 0
    assert observed["folderReads"] == observed["proofWrites"] == 0
    with zipfile.ZipFile(package) as archive:
        binding = json.loads(archive.read("manifest.json"))["binding"]
        assert binding["status"] == "unverified" and "rootId" not in binding


def test_binding_granted_places_fresh_proof_only_through_selected_handle(work):
    state, assets = fixture()
    identity = "fixture-root-20261208"
    observed, package = run_js(work, state, assets, folderFixture={"permission": "granted", "rootId": identity})
    assert observed["status"] == "exported", observed
    assert observed["permissionCalls"] == 0 and observed["proofWrites"] == 1
    assert observed["writes"] == 0 and observed["transactions"] == ["readonly"]
    assert observed["bindingProof"] == {"format": controller.BINDING_PROOF, "rootId": identity, "token": TOKEN}
    with zipfile.ZipFile(package) as archive:
        binding = json.loads(archive.read("manifest.json"))["binding"]
        assert binding == {"name": "合成绑定", "status": "proven", "rootId": identity,
                            "proof": {"format": controller.BINDING_PROOF, "token": TOKEN}}


def test_binding_proof_never_overwrites_unknown_same_name_file(work):
    state, assets = fixture()
    observed, package = run_js(work, state, assets, folderFixture={"permission": "granted", "rootId": "fixture-root-20261208", "existingProof": {"format": "unrelated-file"}})
    assert observed["status"] == "exported" and observed["proofWrites"] == 0
    with zipfile.ZipFile(package) as archive:
        assert json.loads(archive.read("manifest.json"))["binding"]["status"] == "unverified"


def test_html_restored_byte_exact_after_failure(work):
    html = work / "installed.html"
    original = b"\xef\xbb\xbf" + HTML.replace("\n", "\r\n").encode("utf-8")
    html.write_bytes(original)
    html.chmod(0o444)
    output = work / "report"
    output.mkdir()
    before = html.stat()
    with pytest.raises(RuntimeError, match="synthetic interruption"):
        with controller.temporary_export_html(html, output, TOKEN):
            assert html.read_bytes() != original
            raise RuntimeError("synthetic interruption")
    assert html.read_bytes() == (output / "legacy-original.html").read_bytes() == original
    assert html.stat().st_mtime_ns == before.st_mtime_ns
    assert not html.with_name(html.name + ".migration.lock").exists()
    html.chmod(0o666)


def test_concurrent_html_transformation_is_refused(work):
    html = work / "installed.html"
    html.write_text(HTML, encoding="utf-8")
    first = work / "first"
    second = work / "second"
    first.mkdir()
    second.mkdir()
    with controller.temporary_export_html(html, first, TOKEN):
        with pytest.raises(controller.MigrationError, match="迁移锁"):
            with controller.temporary_export_html(html, second, TOKEN):
                pytest.fail("a second exporter must not acquire the same installed HTML")
    assert html.read_text(encoding="utf-8") == HTML


@pytest.mark.parametrize("late_failure", [False, True])
@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_successful_export_keeps_old_entry_retired_even_on_later_failure(work, late_failure, line_ending):
    html, output = work / "installed.html", work / "report"
    original = HTML.replace("\n", line_ending).encode("utf-8")
    html.write_bytes(original)
    output.mkdir()
    package = synthetic_package(work)
    def export():
        with controller.temporary_export_html(html, output, TOKEN) as source:
            mark_export_success(source, package)
            if late_failure:
                raise RuntimeError("synthetic failure after successful export")
    if late_failure:
        with pytest.raises(RuntimeError): export()
    else:
        export()
    retired = html.read_bytes()
    assert retired == make_retired_html(original.decode("utf-8"), TOKEN).encode("utf-8")
    assert (output / "legacy-original.html").read_bytes() == original
    receipt = output / "legacy-freeze.json"
    source = controller.verify_freeze_receipt(receipt, html, package, TOKEN)
    assert source["frozen"] and source["retired_html_sha256"] == hashlib.sha256(retired).hexdigest()
    assert not html.with_name(html.name + ".migration.lock").exists()
    # Opening the entry again executes retired mode; no ordinary boot survives.
    assert b'"mode": "retired"' in retired and b"boot().finally(" not in retired
    html.chmod(0o666)
    html.write_text(HTML, encoding="utf-8")
    with pytest.raises(controller.MigrationError, match="重新完整导出"):
        controller.verify_freeze_receipt(receipt, html, package, TOKEN)


def test_old_freeze_receipt_cannot_approve_a_later_export(work):
    html = work / "installed.html"
    html.write_text(HTML, encoding="utf-8")
    packages, receipts, hashes = [], [], []
    for token in (TOKEN, "fixture-token-20261208-second"):
        output = work / token
        output.mkdir()
        package = synthetic_package(work, token)
        with controller.temporary_export_html(html, output, token) as source:
            mark_export_success(source, package)
        packages.append(package)
        receipts.append(output / "legacy-freeze.json")
        hashes.append(controller.sha256_file(html))
        if token == TOKEN:
            html.chmod(0o666)
            html.write_text(HTML, encoding="utf-8")
    assert hashes[0] != hashes[1]
    with pytest.raises(controller.MigrationError):
        controller.verify_freeze_receipt(receipts[0], html, packages[0], TOKEN)
    html.chmod(0o666)


def test_binding_requires_current_selected_handle_proof(work):
    root = work / "合成绑定" / "草稿箱文件"
    root.mkdir(parents=True)
    identity = "fixture-root-20261208"
    manifest = root / "草稿箱目录.json"
    manifest.write_text(json.dumps({"format": "draftbox-files-v1", "rootId": identity, "files": []}), encoding="utf-8")
    cache = work / "folder-roots.json"
    cache.write_text(json.dumps({"format": "draftbox-local-folders-v1", "roots": {identity: str(root)}}), encoding="utf-8")
    metadata = {"binding": {"name": "合成绑定"}, "export": {"token": TOKEN}}
    # Regression: the sole same-name cached root MUST NOT be accepted.
    assert controller.resolve_binding(metadata, cache) is None
    metadata["binding"].update(rootId=identity)
    assert controller.resolve_binding(metadata, cache) is None
    metadata["binding"].update(status="proven", proof={"format": controller.BINDING_PROOF, "token": TOKEN})
    assert controller.resolve_binding(metadata, cache) is None
    receipt = root / "草稿箱迁移凭据.json"
    receipt.write_text(json.dumps({"format": controller.BINDING_PROOF, "rootId": identity, "token": "old-token-20261208"}), encoding="utf-8")
    assert controller.resolve_binding(metadata, cache) is None
    receipt.write_text(json.dumps({"format": controller.BINDING_PROOF, "rootId": identity, "token": TOKEN}), encoding="utf-8")
    assert controller.resolve_binding(metadata, cache) == {"path": str(root.parent.resolve()), "rootId": identity}
    metadata["binding"]["rootId"] = "wrong-root-20261208"
    assert controller.resolve_binding(metadata, cache) is None
    metadata["binding"].update(rootId=identity, name="其他目录")
    assert controller.resolve_binding(metadata, cache) is None
    metadata["binding"]["name"] = "合成绑定"
    manifest.write_text(json.dumps({"format": "draftbox-files-v1", "rootId": "copy-root-20261208"}), encoding="utf-8")
    assert controller.resolve_binding(metadata, cache) is None


def test_stale_cache_same_name_copy_cannot_restore_selected_binding(work):
    identity = "same-rootid-copy-20261208"
    stale = work / "old" / "合成绑定" / "草稿箱文件"
    selected = work / "current" / "合成绑定" / "草稿箱文件"
    for root in (stale, selected):
        root.mkdir(parents=True)
        (root / "草稿箱目录.json").write_text(json.dumps({"format": "draftbox-files-v1", "rootId": identity, "files": []}), encoding="utf-8")
    (selected / "草稿箱迁移凭据.json").write_text(json.dumps({"format": controller.BINDING_PROOF, "rootId": identity, "token": TOKEN}), encoding="utf-8")
    cache = work / "cache.json"
    cache.write_text(json.dumps({"format": "draftbox-local-folders-v1", "roots": {identity: str(stale)}}), encoding="utf-8")
    metadata = {"binding": {"name": "合成绑定", "rootId": identity, "status": "proven", "proof": {"format": controller.BINDING_PROOF, "token": TOKEN}}, "export": {"token": TOKEN}}
    assert controller.resolve_binding(metadata, cache) is None
    # Even an explicit path cannot substitute for a missing selected-handle proof.
    assert controller.resolve_binding(metadata, cache, stale.parent) is None


@pytest.mark.parametrize("reason", [None, "permission-not-granted"])
def test_name_only_binding_can_import_completely_but_remains_unbound(work, reason):
    root = work / "合成绑定" / "草稿箱文件"
    root.mkdir(parents=True)
    manifest = root / "草稿箱目录.json"
    manifest.write_text(json.dumps({"format": "draftbox-files-v1", "rootId": "cached-root-20261208", "files": []}), encoding="utf-8")
    before = manifest.read_bytes()
    cache = work / "cache.json"
    cache.write_text(json.dumps({"format": "draftbox-local-folders-v1", "roots": {"cached-root-20261208": str(root)}}), encoding="utf-8")
    binding = {"name": "合成绑定"}
    if reason:
        binding.update(status="unverified", reason=reason)
    package = synthetic_package(work, binding=binding)
    args = controller.parser().parse_args(["--package", str(package), "--data-dir", str(work / "native"), "--report-dir", str(work / "report"), "--cache", str(cache)])
    report = controller.migrate(args)
    assert report["status"] == "verified", report
    assert report["binding"] is None and report["binding_restored"] is False
    assert report["binding_status"] == "identity-not-proven" and report["description"]["binding"] is None
    assert report["binding_reason"] == (reason or "selected-handle-proof-missing")
    assert manifest.read_bytes() == before


def test_fresh_selected_handle_proof_restores_verified_binding_without_sync(work):
    identity = "selected-root-20261208"
    root = work / "合成绑定" / "草稿箱文件"
    root.mkdir(parents=True)
    manifest = root / "草稿箱目录.json"
    manifest.write_text(json.dumps({"format": "draftbox-files-v1", "rootId": identity, "files": []}), encoding="utf-8")
    before = manifest.read_bytes()
    proof = {"format": controller.BINDING_PROOF, "rootId": identity, "token": TOKEN}
    (root / "草稿箱迁移凭据.json").write_text(json.dumps(proof), encoding="utf-8")
    cache = work / "cache.json"
    cache.write_text(json.dumps({"format": "draftbox-local-folders-v1", "roots": {identity: str(root)}}), encoding="utf-8")
    package = synthetic_package(work, binding={"name": root.parent.name, "rootId": identity, "status": "proven",
        "proof": {"format": controller.BINDING_PROOF, "token": TOKEN}})
    args = controller.parser().parse_args(["--package", str(package), "--data-dir", str(work / "native"), "--report-dir", str(work / "report"), "--cache", str(cache)])
    report = controller.migrate(args)
    assert report["status"] == "verified", report
    assert report["binding_restored"] and report["binding_reason"] is None
    assert report["binding"] == report["description"]["binding"] == {"path": str(root.parent.resolve()), "rootId": identity}
    assert manifest.read_bytes() == before
    assert sorted(path.name for path in root.iterdir()) == ["草稿箱目录.json", "草稿箱迁移凭据.json"]


@pytest.mark.parametrize("failure_phase", ["none", "download", "import"])
def test_full_controller_export_keeps_freeze_and_pre_export_failure_restores_original(work, monkeypatch, failure_phase):
    html = work / "installed.html"
    html.write_text(HTML, encoding="utf-8")
    package = synthetic_package(work)
    if failure_phase == "import":
        with zipfile.ZipFile(package) as archive:
            invalid = json.loads(archive.read("manifest.json"))
        invalid["state"]["activeCategory"] = "missing-category"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("manifest.json", json.dumps(invalid))
    args = controller.parser().parse_args(["--token", TOKEN, "--installed-html", str(html), "--downloads-dir", str(work / "downloads"),
        "--data-dir", str(work / "native"), "--report-dir", str(work / "report"), "--cache", str(work / "missing.json")])
    monkeypatch.setattr(controller, "profile_processes", lambda *args: [])
    monkeypatch.setattr(controller, "chrome_executable", lambda *args: work / "chrome.exe")
    def close(*args):
        assert b'"mode": "export"' in html.read_bytes()
        return False
    monkeypatch.setattr(controller, "close_legacy", close)
    monkeypatch.setattr(controller, "launch_legacy", lambda *args: None)
    def wait(*args):
        assert b'"mode": "export"' in html.read_bytes()
        if failure_phase == "download":
            raise controller.MigrationError("synthetic blocked download")
        return package
    monkeypatch.setattr(controller, "wait_for_package", wait)
    report = controller.migrate(args)
    if failure_phase == "download":
        assert report["status"] == "failed" and not report["cutover_ready"]
        assert html.read_text(encoding="utf-8") == HTML
    elif failure_phase == "import":
        assert report["status"] == "failed" and not report["cutover_ready"]
        assert report["source"]["frozen"] and b'"mode": "retired"' in html.read_bytes()
        assert Path(report["source"]["backup"]).read_text(encoding="utf-8") == HTML
    else:
        assert report["status"] == "verified" and report["cutover_ready"], report
        assert report["source"]["frozen"] and b'"mode": "retired"' in html.read_bytes()
        assert report["source"]["token"] == TOKEN
        controller.verify_freeze_receipt(Path(report["source"]["freeze_path"]), html, package, TOKEN)
    html.chmod(0o666)


def test_export_package_imported_and_controller_report_contains_no_text(work):
    state, assets = fixture()
    observed, package = run_js(work, state, assets, binding=None)
    assert observed["status"] == "exported"
    args = controller.parser().parse_args(["--package", str(package), "--data-dir", str(work / "native"),
        "--report-dir", str(work / "report"), "--cache", str(work / "missing-cache.json")])
    report = controller.migrate(args)
    assert report["status"] == "verified", report
    assert report["binding_restored"] is False and report["cutover_ready"] is False
    assert report["description"]["state_sha256"]
    assert report["statistics"] == {"categories": 2, "pages": 3, "text": 2, "media": len(assets), "media_bytes": sum(map(len, assets.values()))}
    serialized = (work / "report/report.json").read_text(encoding="utf-8")
    assert "第一卡" not in serialized and "第二卡" not in serialized


def test_export_only_checks_package_without_target_database(work):
    state, assets = fixture()
    _, package = run_js(work, state, assets, binding=None)
    data_dir = work / "target-native"
    args = controller.parser().parse_args(["--package", str(package), "--export-only", "--data-dir", str(data_dir),
                                           "--report-dir", str(work / "report"), "--cache", str(work / "missing.json")])
    report = controller.migrate(args)
    assert report["status"] == "exported", report
    assert not data_dir.exists()


def test_cli_held_native_instance_lock_refuses_import_then_release_allows_it(work):
    """Use another real process, not a mocked busy-check or Storage wrapper."""
    from PySide6 import QtCore
    data_dir = work / "native"
    data_dir.mkdir()
    lock_path = data_dir.resolve() / "instance.lock"
    running_app_lock = QtCore.QLockFile(str(lock_path))
    running_app_lock.setStaleLockTime(0)
    assert running_app_lock.tryLock(0)
    package = synthetic_package(work)
    args = [sys.executable, "-X", "utf8", str(PROJECT / "build/migrate-native.py"),
            "--package", str(package), "--data-dir", str(data_dir / "."), "--cache", str(work / "missing.json")]
    try:
        before = lock_path.read_bytes()
        failed = subprocess.run([*args, "--report-dir", str(work / "held-report")], capture_output=True,
            encoding="utf-8", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert failed.returncode == 1, failed.stdout + failed.stderr
        result = json.loads(failed.stdout)
        assert result["status"] == "failed" and "仍在运行" in result["error"]
        report = json.loads((work / "held-report/report.json").read_text(encoding="utf-8"))
        assert report["status"] == "failed" and not report["source"]["frozen"] and not report["cutover_ready"]
        assert lock_path.read_bytes() == before
        assert sorted(path.name for path in data_dir.iterdir()) == ["instance.lock"]
    finally:
        running_app_lock.unlock()
    imported = subprocess.run([*args, "--report-dir", str(work / "released-report")], capture_output=True,
        encoding="utf-8", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert imported.returncode == 0, imported.stdout + imported.stderr
    assert json.loads(imported.stdout)["status"] == "verified"
    assert (data_dir / "draftbox.sqlite3").is_file() and not lock_path.exists()


@pytest.mark.parametrize("export_only", [False, True])
def test_held_native_lock_prevents_legacy_freeze_before_any_browser_action(work, monkeypatch, export_only):
    from PySide6 import QtCore
    data_dir, html = work / "native", work / "installed.html"
    data_dir.mkdir()
    original = HTML.encode("utf-8")
    html.write_bytes(original)
    lock = QtCore.QLockFile(str(data_dir.resolve() / "instance.lock"))
    lock.setStaleLockTime(0)
    assert lock.tryLock(0)
    def forbidden(*args, **kwargs):
        pytest.fail("an occupied native data lock must stop before browser actions or HTML freezing")
    monkeypatch.setattr(controller, "profile_processes", forbidden)
    monkeypatch.setattr(controller, "temporary_export_html", forbidden)
    args = controller.parser().parse_args(["--installed-html", str(html), "--data-dir", str(data_dir),
        "--downloads-dir", str(work / "downloads"), "--report-dir", str(work / "report")]
        + (["--export-only"] if export_only else []))
    try:
        report = controller.migrate(args)
        assert report["status"] == "failed" and "仍在运行" in report["error"]
        assert not report["source"]["frozen"] and not report["cutover_ready"]
        assert html.read_bytes() == original
        assert sorted(path.name for path in data_dir.iterdir()) == ["instance.lock"]
        assert not (work / "report/legacy-original.html").exists()
    finally:
        lock.unlock()
