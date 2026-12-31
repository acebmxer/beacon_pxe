"""First-start bootstrap: seed settings and create the default admin account."""

import logging
import os
import secrets
import shutil
import string
from pathlib import Path

from sqlalchemy import select

from .. import config
from ..auth import hash_password, verify_password
from ..db import SessionLocal
from ..models import Setting, User
from . import dnsmasq, images, ipxe

log = logging.getLogger("beacon.bootstrap")

# wimboot is baked into the web image (see web/Dockerfile) and copied into the
# bootroot so nginx serves it at /wimboot for the Windows boot chain.
_WIMBOOT_SRC = Path("/usr/local/share/wimboot")


def _stage_wimboot() -> None:
    """Copy wimboot into the bootroot if it isn't already there (or is stale)."""
    dest = config.BOOTROOT_DIR / "wimboot"
    if not _WIMBOOT_SRC.exists():
        log.warning("wimboot not bundled in image; Windows boot will not work")
        return
    if dest.exists() and dest.stat().st_size == _WIMBOOT_SRC.stat().st_size:
        return
    shutil.copy2(_WIMBOOT_SRC, dest)
    log.info("Staged wimboot into bootroot")


def _gen_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def initial_password_path() -> Path:
    """Where a generated first admin password is left for the operator.

    It is never written to the log, which outlives it and may be shipped
    elsewhere. The file is removed once that account's password changes.
    """
    # Absolute, so the command printed in the log works from any directory.
    return (config.DATA_DIR / "initial-admin-password").absolute()


def _save_initial_password(username: str, password: str) -> bool:
    path = initial_password_path()
    try:
        path.unlink(missing_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(f"username: {username}\npassword: {password}\n")
    except OSError:
        log.exception("Could not write %s", path)
        return False
    return True


def clear_initial_password(username: str) -> None:
    """Remove the saved first password once the account it belongs to changes
    its password or is deleted. Other accounts leave it alone."""
    if username != config.ADMIN_USER:
        return
    try:
        initial_password_path().unlink(missing_ok=True)
    except OSError:
        log.exception("Could not remove %s", initial_password_path())


def _drop_stale_initial_password(db) -> None:
    """A restored backup or a change made while the file was unreadable can
    leave it naming a password that no longer works; remove it then."""
    path = initial_password_path()
    try:
        text = path.read_text()
    except FileNotFoundError:
        return
    except OSError:
        log.exception("Could not read %s", path)
        return
    saved = next(
        (
            line.split(":", 1)[1].strip()
            for line in text.splitlines()
            if line.startswith("password:")
        ),
        "",
    )
    user = db.execute(select(User).where(User.username == config.ADMIN_USER)).scalar()
    if user is None or not saved or not verify_password(saved, user.password_hash):
        clear_initial_password(config.ADMIN_USER)


def _create_first_admin(db) -> None:
    banner = "=" * 60
    if config.ADMIN_PASSWORD:
        password = config.ADMIN_PASSWORD
        where = "the one set as ADMIN_PASSWORD in .env"
    else:
        password = _gen_password()
        # Saved before the account exists: if it can't be saved, no account is
        # made, so the next start tries again instead of locking everyone out.
        if not _save_initial_password(config.ADMIN_USER, password):
            log.error(
                "No admin account was created: the generated password could "
                "not be saved to %s. Fix the data folder or set ADMIN_PASSWORD "
                "in .env, then restart.",
                initial_password_path(),
            )
            return
        where = (
            f"saved in {initial_password_path()}, readable by root only; "
            f"show it with: docker compose exec web cat {initial_password_path()}"
        )
    db.add(User(username=config.ADMIN_USER, password_hash=hash_password(password), role="admin"))
    db.commit()
    log.warning(
        "\n%s\n Beacon — initial admin account created\n   username: %s\n   password: %s\n%s",
        banner,
        config.ADMIN_USER,
        where,
        banner,
    )


def run():
    """Idempotent. Safe to call on every startup."""
    db = SessionLocal()
    try:
        # Seed default settings that aren't present yet.
        existing = {s.key for s in db.query(Setting).all()}
        for key, value in config.DEFAULTS.items():
            if key not in existing:
                db.add(Setting(key=key, value=value))
        db.commit()

        # Create the default admin if there are no users at all.
        any_user = db.execute(select(User.id).limit(1)).first()
        if any_user is None:
            _create_first_admin(db)
        else:
            _drop_stale_initial_password(db)

        # Make wimboot available for Windows images.
        _stage_wimboot()

        # Drop images whose extracted files no longer exist out of "ready", so
        # the menu rendered below can't offer a boot that is guaranteed to fail.
        images.reconcile_statuses(db)

        # Render initial boot configs so the stack is bootable immediately.
        dnsmasq.render(db)
        ipxe.render(db)
    finally:
        db.close()
