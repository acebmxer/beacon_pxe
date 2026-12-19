"""Regression tests for image processing: same-name uploads, Reprocess on an
image that is still processing, images left on "processing" by an
unexpected error, Delete on an image whose run is still going, and Fedora/RHEL
installer ISOs served over NFS."""
import threading

import pytest

import app.config as app_config
from app.models import Image
from app.services import images as image_svc
from app.services import netboot
from tests.test_routes import _login, _seed_image, _session


@pytest.fixture
def image_dir(tmp_path, monkeypatch):
    d = tmp_path / "images"
    d.mkdir()
    monkeypatch.setattr(app_config, "IMAGE_DIR", d)
    return d


@pytest.fixture
def no_processing(monkeypatch):
    """Record the background runs instead of extracting anything."""
    runs = []
    monkeypatch.setattr(image_svc, "process_image", runs.append)
    return runs


def _upload(client, filename, body):
    return client.post("/images/upload", follow_redirects=False,
                       files={"file": (filename, body, "application/octet-stream")})


def _image(image_id):
    db = _session()
    try:
        return db.get(Image, image_id)
    finally:
        db.close()


def _all_images():
    db = _session()
    try:
        return db.query(Image).order_by(Image.id).all()
    finally:
        db.close()


def test_same_name_upload_does_not_overwrite_the_first(client, image_dir, no_processing):
    _login(client)
    assert _upload(client, "a.iso", b"first").status_code == 303
    assert _upload(client, "a.iso", b"second").status_code == 303
    assert _upload(client, "a.iso", b"third").status_code == 303

    first, second, third = _all_images()
    assert (first.filename, second.filename, third.filename) == (
        "a.iso", "a-2.iso", "a-3.iso")
    assert (image_dir / "a.iso").read_bytes() == b"first"
    assert (image_dir / "a-2.iso").read_bytes() == b"second"
    assert (image_dir / "a-3.iso").read_bytes() == b"third"


def test_deleting_one_same_name_upload_keeps_the_others_iso(client, image_dir,
                                                             no_processing):
    _login(client)
    _upload(client, "a.iso", b"first")
    _upload(client, "a.iso", b"second")
    first, second = _all_images()

    client.post(f"/images/{second.id}/delete", follow_redirects=False)
    assert (image_dir / "a.iso").read_bytes() == b"first"
    assert _image(first.id) is not None


def test_name_owned_by_an_image_without_its_iso_is_not_reused(client, image_dir,
                                                               no_processing):
    # Live catalog images delete their ISO once unpacked; the name stays theirs.
    _login(client)
    _seed_image(name="Old", filename="a.iso")
    _upload(client, "a.iso", b"new")
    assert _all_images()[-1].filename == "a-2.iso"


def test_reprocess_leaves_an_image_that_is_still_processing_alone(client,
                                                                   no_processing):
    _login(client)
    img = _seed_image(status="processing")
    r = client.post(f"/images/{img.id}/retry", follow_redirects=False)
    assert r.status_code == 303
    assert no_processing == []
    assert _image(img.id).status == "processing"
    assert "still processing" in client.get("/images").text


def test_reprocess_clicked_twice_queues_one_run(client, no_processing):
    # The first click leaves the image "pending" until its background run
    # starts; a second click in that gap queued a second run.
    _login(client)
    img = _seed_image(status="ready")
    client.post(f"/images/{img.id}/retry", follow_redirects=False)
    client.post(f"/images/{img.id}/retry", follow_redirects=False)
    assert no_processing == [img.id]
    assert "still processing" in client.get("/images").text


def test_reprocess_selected_skips_a_queued_image(client, no_processing):
    _login(client)
    queued = _seed_image(name="Queued", status="pending")
    done = _seed_image(name="Done", status="ready")
    client.post("/images/bulk", follow_redirects=False,
                data={"action": "reprocess", "ids": [queued.id, done.id]})
    assert no_processing == [done.id]


def test_restart_clears_an_image_left_queued(client):
    from app.db import SessionLocal
    img = _seed_image(status="pending")
    db = SessionLocal()
    try:
        assert image_svc.reconcile_statuses(db) == 1
    finally:
        db.close()
    assert _image(img.id).status == image_svc.NEEDS_REPROCESS


def test_reprocess_still_runs_for_a_finished_image(client, no_processing):
    _login(client)
    img = _seed_image(status="error")
    client.post(f"/images/{img.id}/retry", follow_redirects=False)
    assert no_processing == [img.id]
    assert _image(img.id).status == "pending"


def test_unexpected_error_marks_the_image_failed(client, monkeypatch):
    # process_image opens its own session; point it at the test database.
    import app.db as app_db
    monkeypatch.setattr(image_svc, "SessionLocal", app_db.SessionLocal)
    img = _seed_image(status="pending", source="netboot", catalog_id="debian",
                      variant="installer")

    def truncated_archive(db, image):
        raise EOFError("Compressed file ended before the end-of-stream marker")

    monkeypatch.setattr(image_svc, "_process_netboot", truncated_archive)
    image_svc.process_image(img.id)

    after = _image(img.id)
    assert after.status == "error"
    assert "end-of-stream" in after.message


# --- Delete while an image is processing -----------------------------------

class _SlowRun:
    """Stands in for the netboot build: writes a boot file, then waits until
    the test lets it go, as a long download or unpack would."""

    def __init__(self, monkeypatch, image_id, check_stop=True):
        import app.db as app_db
        monkeypatch.setattr(image_svc, "SessionLocal", app_db.SessionLocal)
        monkeypatch.setattr(image_svc, "_process_netboot", self._step)
        self.out = app_config.BOOTROOT_DIR / "os" / str(image_id)
        self.check_stop = check_stop
        self.started, self.release = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=image_svc.process_image,
                                       args=(image_id,))

    def _step(self, db, image):
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "vmlinuz").write_bytes(b"K")
        self.started.set()
        self.release.wait(5)
        (self.out / "initrd").write_bytes(b"I")  # written after the Delete
        if self.check_stop:
            netboot.check_stop()
        image.status = "ready"
        db.commit()

    def __enter__(self):
        self.thread.start()
        assert self.started.wait(5)
        return self

    def __exit__(self, *exc):
        self.release.set()
        self.thread.join(5)
        assert not self.thread.is_alive()


def _netboot_seed(**fields):
    return _seed_image(status="pending", source="netboot", catalog_id="debian",
                       variant="installer", filename="n.tar.gz", **fields)


def test_delete_while_processing_waits_for_the_run_then_removes_it(client,
                                                                   monkeypatch):
    # Removing the files under a running job left it writing new ones (and a
    # re-downloaded ISO) that no image owned.
    _login(client)
    img = _netboot_seed()
    with _SlowRun(monkeypatch, img.id) as run:
        client.post(f"/images/{img.id}/delete", follow_redirects=False)
        assert _image(img.id).status == image_svc.DELETING
        assert "deleted as soon as the current step stops" in client.get("/images").text
    assert _image(img.id) is None
    assert not run.out.exists()


def test_delete_still_wins_when_the_run_finishes_its_last_step(client, monkeypatch):
    # The run can mark the image ready after the Delete; it is removed anyway.
    _login(client)
    img = _netboot_seed()
    with _SlowRun(monkeypatch, img.id, check_stop=False) as run:
        client.post(f"/images/{img.id}/delete", follow_redirects=False)
    assert _image(img.id) is None
    assert not run.out.exists()


def test_second_delete_removes_a_stuck_image_at_once(client, monkeypatch):
    _login(client)
    img = _netboot_seed()
    with _SlowRun(monkeypatch, img.id) as run:
        client.post(f"/images/{img.id}/delete", follow_redirects=False)
        client.post(f"/images/{img.id}/delete", follow_redirects=False)
        assert _image(img.id) is None
    # What the run wrote after that is cleared when it stops.
    assert not run.out.exists()


def test_reprocess_leaves_an_image_being_deleted_alone(client, no_processing):
    _login(client)
    img = _seed_image(status=image_svc.DELETING)
    client.post(f"/images/{img.id}/retry", follow_redirects=False)
    client.post("/images/bulk", follow_redirects=False,
                data={"action": "reprocess", "ids": [img.id]})
    assert no_processing == []
    assert _image(img.id).status == image_svc.DELETING


def test_delete_selected_waits_for_a_running_image(client, monkeypatch):
    _login(client)
    running = _netboot_seed(name="Running")
    done = _seed_image(name="Done", filename="d.iso")
    with _SlowRun(monkeypatch, running.id):
        client.post("/images/bulk", follow_redirects=False,
                    data={"action": "delete", "ids": [running.id, done.id]})
        assert _image(done.id) is None
        assert _image(running.id).status == image_svc.DELETING
        assert ("Deleted 1 image; 1 still processing is deleted as soon as the "
                "current step stops.") in client.get("/images").text
    assert _image(running.id) is None


def test_queued_run_of_a_deleted_or_finished_image_does_nothing(client,
                                                               monkeypatch):
    import app.db as app_db
    monkeypatch.setattr(image_svc, "SessionLocal", app_db.SessionLocal)
    runs = []
    monkeypatch.setattr(image_svc, "_process_netboot", lambda db, i: runs.append(i.id))
    img = _netboot_seed()
    image_svc.process_image(img.id + 100)  # deleted while it waited its turn
    db = _session()
    db.get(Image, img.id).status = "ready"  # built by an earlier queued run
    db.commit()
    db.close()
    image_svc.process_image(img.id)
    assert runs == []
    assert _image(img.id).status == "ready"


def test_restart_finishes_a_delete_the_run_never_completed(client):
    from app.db import SessionLocal
    img = _seed_image(status=image_svc.DELETING)
    out = app_config.BOOTROOT_DIR / "os" / str(img.id)
    out.mkdir(parents=True)
    (out / "vmlinuz").write_bytes(b"K")
    db = SessionLocal()
    try:
        assert image_svc.reconcile_statuses(db) == 1
    finally:
        db.close()
    assert _image(img.id) is None
    assert not out.exists()


class _Download:
    status = 200
    headers = {}

    def __init__(self):
        self.chunks = [b"x" * 10] * 3

    def read(self, n):
        return self.chunks.pop() if self.chunks else b""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_download_stops_when_its_image_is_deleted(tmp_path, monkeypatch):
    monkeypatch.setattr(netboot.urllib.request, "urlopen", lambda *a, **k: _Download())
    dest = tmp_path / "live.iso"
    stop = threading.Event()
    netboot.watch_for_stop(stop)
    try:
        netboot.download("https://mirror/live.iso", dest)  # not stopped: completes
        assert dest.read_bytes() == b"x" * 30
        dest.unlink()
        stop.set()
        with pytest.raises(netboot.Cancelled):
            netboot.download("https://mirror/live.iso", dest)
    finally:
        netboot.watch_for_stop(None)
    assert not dest.exists()
    assert not dest.with_name("live.iso.part").exists()


# --- Fedora/RHEL installer ISOs over NFS -----------------------------------

# Fedora 44's layout: .discinfo but no .treeinfo.
_FEDORA_NETINSTALL = [
    "./.discinfo", "./EFI/BOOT/grubx64.efi", "./images/install.img",
    "./images/pxeboot/vmlinuz", "./images/pxeboot/initrd.img",
]
_FEDORA_DVD = _FEDORA_NETINSTALL + ["./repodata/repomd.xml", "./Packages/a/a.rpm"]


@pytest.fixture
def fake_iso(client, image_dir, tmp_path, monkeypatch):
    """Run process_image on an ISO with the given member list, with bsdtar
    stubbed: single members become small files and the whole-ISO unpack
    writes the tree's .discinfo and install.img."""
    import app.db as app_db
    monkeypatch.setattr(image_svc, "SessionLocal", app_db.SessionLocal)
    monkeypatch.setattr(app_config, "NFS_DIR", tmp_path / "nfs")
    monkeypatch.setattr(app_config, "SMB_DIR", tmp_path / "smb")

    def unpack(iso, dest):
        dest.mkdir(parents=True, exist_ok=True)
        (dest / ".discinfo").write_text("44\n")
        (dest / "images").mkdir()
        (dest / "images" / "install.img").write_bytes(b"stage2")

    def extract_one(iso, member, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x")

    monkeypatch.setattr(image_svc, "_extract_tree", unpack)
    monkeypatch.setattr(image_svc, "_extract_one", extract_one)

    def run(entries):
        (image_dir / "fedora.iso").write_bytes(b"iso")
        monkeypatch.setattr(image_svc, "_list_iso", lambda iso: entries)
        img = _seed_image(status="pending", filename="fedora.iso",
                          kernel_path=None, initrd_path=None)
        image_svc.process_image(img.id)
        return _image(img.id)
    return run


def test_fedora_netinstall_iso_reads_its_installer_over_nfs(fake_iso, tmp_path):
    """Over HTTP the installer copies install.img into RAM; a 3.8 GB one needed
    10 GB of client RAM. Over NFS it reads the file from the share."""
    img = fake_iso(_FEDORA_NETINSTALL)
    assert img.status == "ready", img.message
    assert img.boot_args == f"inst.stage2=nfs:${{server-ip}}:/nfs/{img.id} ip=dhcp"
    assert (tmp_path / "nfs" / str(img.id) / "images" / "install.img").is_file()
    os_dir = app_config.BOOTROOT_DIR / image_svc.EXTRACT_SUBDIR / str(img.id)
    assert (os_dir / "vmlinuz").is_file() and (os_dir / "initrd").is_file()
    assert not (os_dir / "tree").exists()  # no second copy over HTTP
    menu = (app_config.BOOTROOT_DIR / "boot.ipxe").read_text()
    assert f"inst.stage2=nfs:${{server-ip}}:/nfs/{img.id}" in menu


def test_fedora_dvd_iso_is_its_own_repo_over_nfs(fake_iso):
    img = fake_iso(_FEDORA_DVD)
    assert img.status == "ready", img.message
    assert img.boot_args == f"inst.repo=nfs:${{server-ip}}:/nfs/{img.id} ip=dhcp"


def test_restart_keeps_an_nfs_installer_ready_while_its_tree_is_there(fake_iso,
                                                                      tmp_path):
    from app.db import SessionLocal
    img = fake_iso(_FEDORA_NETINSTALL)
    db = SessionLocal()
    try:
        assert image_svc.reconcile_statuses(db) == 0
        assert _image(img.id).status == "ready"
        # A destroyed nfsroot volume leaves the row pointing at nothing.
        (tmp_path / "nfs" / str(img.id) / "images" / "install.img").unlink()
        assert image_svc.reconcile_statuses(db) == 1
    finally:
        db.close()
    assert _image(img.id).status == image_svc.NEEDS_REPROCESS


def test_restart_keeps_an_installer_made_before_nfs_ready(client, tmp_path,
                                                         monkeypatch):
    """An installer unpacked for HTTP by an older Beacon still boots as it
    is until it is reprocessed."""
    from app.db import SessionLocal
    monkeypatch.setattr(app_config, "NFS_DIR", tmp_path / "nfs")
    img = _seed_image(boot_args="inst.stage2=${boot-url}/os/1/tree ip=dhcp")
    os_dir = app_config.BOOTROOT_DIR / image_svc.EXTRACT_SUBDIR / str(img.id)
    (os_dir / "tree" / "images").mkdir(parents=True)
    for name in ("vmlinuz", "initrd"):
        (os_dir / name).write_bytes(b"x")
    (os_dir / "tree" / "images" / "install.img").write_bytes(b"stage2")
    db = SessionLocal()
    try:
        assert image_svc.reconcile_statuses(db) == 0
    finally:
        db.close()
    assert _image(img.id).status == "ready"


# ReactOS-family ISOs (#66): members as bsdtar lists them on LiberNT10.0-045.iso,
# and its freeldr.ini, whose default entry runs from a RAM disk.
_LIBERNT = [
    "./freeldr.ini", "./loader/", "./loader/freeldr.sys", "./loader/isoboot.bin",
    "./efi/boot/bootx64.efi", "./Windows/system32/ntoskrnl.exe", "./setup.exe",
]
_LIBERNT_INI = """[FREELOADER]
DefaultOS=LiveImg_RamDisk_Normal
TimeOut=5

[Operating Systems]
LiveImg_RamDisk_Normal="LiberNT"

[LiveImg_RamDisk_Normal]
BootType=Windows2003
SystemPath=ramdisk(0)\\Windows
Options=/FASTDETECT /MININT /RDPATH= /RDRAMSIZE=64M
"""
_FROM_CD_INI = """[FREELOADER]
DefaultOS=LiveCD

[LiveCD]
BootType=Windows2003
SystemPath=multi(0)disk(0)cdrom(0)\\reactos ; the disc itself
"""


@pytest.fixture
def reactos_iso(fake_iso, monkeypatch):
    def run(entries, ini=_LIBERNT_INI):
        monkeypatch.setattr(image_svc, "_read_text", lambda iso, member: ini)
        return fake_iso(entries)
    return run


def test_libernt_iso_boots_whole_with_sanboot(reactos_iso):
    img = reactos_iso(_LIBERNT)
    assert img.status == "ready", img.message
    assert img.os_family == "reactos"
    assert (img.kernel_path, img.initrd_path, img.boot_args) == ("", "", "")
    assert "memory" in img.message
    menu = (app_config.BOOTROOT_DIR / "boot.ipxe").read_text()
    assert "sanboot ${boot-url}/images/fedora.iso || goto start" in menu
    # Nothing is extracted for it.
    assert not (app_config.BOOTROOT_DIR / image_svc.EXTRACT_SUBDIR
                / str(img.id)).exists()


def test_reactos_install_disc_is_recognised(reactos_iso):
    img = reactos_iso(["./loader/setupldr.sys", "./reactos/txtsetup.sif"],
                      ini=None)
    assert img.status == "ready", img.message
    assert img.os_family == "reactos"


def test_reactos_iso_running_from_the_cd_is_flagged(reactos_iso):
    img = reactos_iso(_LIBERNT, ini=_FROM_CD_INI)
    assert img.status == "ready", img.message
    assert "may stop" in img.message


def test_iso_with_nothing_bootable_says_beacon_cannot_boot_it(fake_iso):
    img = fake_iso(["./readme.txt", "./data/file.bin"])
    assert img.status == "error"
    assert img.os_family == "linux"
    assert "cannot boot it" in img.message
    # There is no page to set kernel paths by hand.
    assert "manually" not in img.message


def test_restart_keeps_a_reactos_iso_ready_while_the_iso_is_there(reactos_iso,
                                                                  image_dir):
    from app.db import SessionLocal
    img = reactos_iso(_LIBERNT)
    db = SessionLocal()
    try:
        assert image_svc.reconcile_statuses(db) == 0
        assert _image(img.id).status == "ready"
        (image_dir / "fedora.iso").unlink()
        assert image_svc.reconcile_statuses(db) == 1
    finally:
        db.close()
    img = _image(img.id)
    assert img.status == image_svc.NEEDS_REPROCESS
    assert "upload the ISO again" in img.message


# --- XCP-ng full ISO installs from its own packages (#79) -------------------

# Members as bsdtar lists the XCP-ng 9.0 alpha ISO (no "./" prefix).
_XCPNG_NETINSTALL = [
    ".", "boot", "boot/xen.gz", "boot/vmlinuz", "install.img", ".treeinfo",
    "EFI", "EFI/xenserver",
]
_XCPNG_FULL = _XCPNG_NETINSTALL + [
    "repodata", "repodata/repomd.xml", "Packages", "Packages/bash-5.2.rpm",
    "RPM-GPG-KEY-xcpng",
]


@pytest.fixture
def xcpng_iso(fake_iso, monkeypatch):
    """Process an XCP-ng ISO with the Xen extraction and GRUB build stubbed;
    returns (image, repo members unpacked or None, GRUB dom0 arguments)."""
    def run(entries, boot_args=None):
        unpacked, grub = [], []
        monkeypatch.setattr(image_svc, "_extract_gunzip",
                            lambda iso, member, dest: None)
        monkeypatch.setattr(
            image_svc, "_extract_xcpng_repo",
            lambda iso, members, dest: unpacked.append((members, dest)))
        monkeypatch.setattr(
            image_svc, "_build_xcpng_grub",
            lambda img, dest_dir, dom0_args, server_ip: grub.append(dom0_args))
        monkeypatch.setattr(image_svc, "all_settings",
                            lambda db: {"server_ip": "192.0.2.10"})
        (app_config.IMAGE_DIR / "fedora.iso").write_bytes(b"iso")
        monkeypatch.setattr(image_svc, "_list_iso", lambda iso: entries)
        img = _seed_image(status="pending", filename="fedora.iso",
                          kernel_path=None, initrd_path=None, boot_args=boot_args)
        image_svc.process_image(img.id)
        return _image(img.id), unpacked, grub
    return run


def test_xcpng_full_iso_boots_without_netinstall_and_serves_its_packages(xcpng_iso):
    img, unpacked, grub = xcpng_iso(_XCPNG_FULL)
    assert img.status == "ready", img.message
    assert img.os_family == "xcpng"
    assert img.boot_args == image_svc.XCPNG_DOM0_ARGS_REPO == grub[0]
    assert "netinstall" not in img.boot_args
    (members, dest), = unpacked
    assert set(members) == {".treeinfo", "repodata", "Packages", "RPM-GPG-KEY-xcpng"}
    assert dest.name == "repo" and dest.parent.name == str(img.id)
    assert f"http://192.0.2.10/os/{img.id}/repo" in img.message


def test_xcpng_netinstall_iso_keeps_netinstall_and_unpacks_nothing(xcpng_iso):
    img, unpacked, grub = xcpng_iso(_XCPNG_NETINSTALL)
    assert img.status == "ready", img.message
    assert img.boot_args == image_svc.XCPNG_DOM0_ARGS == grub[0]
    assert unpacked == []


def test_reprocessing_a_full_xcpng_iso_drops_the_old_default_netinstall(xcpng_iso):
    """An image made before full ISOs used their own packages stored the old
    default; that is not an edit, so Reprocess moves it to the new one."""
    img, _, _ = xcpng_iso(_XCPNG_FULL, boot_args=image_svc.XCPNG_DOM0_ARGS)
    assert img.boot_args == image_svc.XCPNG_DOM0_ARGS_REPO


def test_reprocessing_keeps_edited_xcpng_boot_args(xcpng_iso):
    args = "netinstall console=tty0 answerfile=http://192.0.2.10/a.xml install"
    img, _, grub = xcpng_iso(_XCPNG_FULL, boot_args=args)
    assert img.boot_args == args == grub[0]


def test_xcpng_repo_members_follow_the_isos_own_spelling():
    prefixed = ["./" + e for e in _XCPNG_FULL[1:]]
    assert set(image_svc._xcpng_repo_members(prefixed)) == {
        "./.treeinfo", "./repodata", "./Packages", "./RPM-GPG-KEY-xcpng"}
    # An ISO with packages but no repository metadata is not usable as one.
    assert image_svc._xcpng_repo_members(
        _XCPNG_NETINSTALL + ["Packages", "Packages/a.rpm"]) == []


def test_xcpng_repo_unpack_keeps_the_repo_and_leaves_the_rest(tmp_path):
    import io
    import tarfile
    iso = tmp_path / "x.tar"
    with tarfile.open(iso, "w") as tar:
        def add(name, data=b"x"):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        add("./.treeinfo")
        add("./repodata/repomd.xml")
        add("./Packages/a.rpm")
        add("./install.img")
        link = tarfile.TarInfo("./Packages/evil")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    dest = tmp_path / "repo"
    image_svc._extract_xcpng_repo(
        iso, ["./.treeinfo", "./repodata", "./Packages"], dest)
    assert (dest / ".treeinfo").is_file()
    assert (dest / "repodata" / "repomd.xml").is_file()
    assert (dest / "Packages" / "a.rpm").is_file()
    assert not (dest / "install.img").exists()
    assert not (dest / "Packages" / "evil").is_symlink()
