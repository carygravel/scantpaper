"""Threading model for the Document class."""

from __future__ import annotations

import datetime as dt
import json
import logging
import pathlib
import re
import sqlite3
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import gi
import tesserocr
from PIL import ImageChops, ImageEnhance, ImageFilter, ImageOps, ImageStat
from typing_extensions import override

from scantpaper.bboxtree import Bboxtree
from scantpaper.const import (
    _LOCAL_TZ,
    APPLICATION_ID,
    HOCR_PAGE_BOX_TOLERANCE,
    THUMBNAIL,
    USER_VERSION,
)
from scantpaper.helpers import exec_command_run
from scantpaper.i18n import _
from scantpaper.importthread import CancelledError, _note_callbacks
from scantpaper.page import Page, _has_alpha, quantize_image
from scantpaper.savethread import SaveThread
from scantpaper.tesseract import (
    ENGINE_MODE_COMBINED,
    ENGINE_MODE_DEFAULT,
    ENGINE_MODE_LEGACY,
    ENGINE_MODE_LSTM,
    detect_orientation,
    engine_mode_name,
    orientation_correction,
    orientation_detector,
    osd_available,
    page_segmentation_modes,
    parse_variables,
    resolve_file_variables,
    resolve_tessdata_dir,
)

if TYPE_CHECKING:
    import uuid
    from collections.abc import Iterable, Sequence

    from PIL import Image

    from scantpaper.basethread import Request, Response

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    GdkPixbuf,
    GLib,
)

logger = logging.getLogger(__name__)


# tesserocr engine mode for each stored OCR engine mode.
_engine_mode_oem: dict[str, tesserocr.OEM] = {
    ENGINE_MODE_DEFAULT: tesserocr.OEM.DEFAULT,
    ENGINE_MODE_LSTM: tesserocr.OEM.LSTM_ONLY,
    ENGINE_MODE_LEGACY: tesserocr.OEM.TESSERACT_ONLY,
    ENGINE_MODE_COMBINED: tesserocr.OEM.TESSERACT_LSTM_COMBINED,
}

_PSM_AUTO: tesserocr.PSM = cast("tesserocr.PSM", tesserocr.PSM.AUTO)

# Numeric page segmentation modes that the UI offers.
_offered_page_segmentation_modes = {
    int(cast("str", stored))
    for stored, *_rest in page_segmentation_modes
    if cast("str", stored) != ""
}


def _page_segmentation_mode(value: object) -> tesserocr.PSM:
    """Return the page segmentation mode for a stored value."""
    try:
        numeric = int(cast("str", value))
    except (TypeError, ValueError):
        return _PSM_AUTO
    if numeric not in _offered_page_segmentation_modes:
        return _PSM_AUTO
    return cast("tesserocr.PSM", numeric)


def _engine_mode(value: object) -> tesserocr.OEM:
    """Return the tesserocr engine mode for a stored value."""
    return _engine_mode_oem.get(
        cast("str", value), cast("tesserocr.OEM", tesserocr.OEM.DEFAULT)
    )


# Sentinel used as the insert-after target to place a page at the very start of
# the document (before position 1), where no existing page precedes it.
INSERT_AT_START = "<start>"

# Sentinel distinguishing "keep the source row's value" from a genuine None
# in _version_page's keyword overrides.
_UNSET = object()

# Schema version at which page_order gained its initial_page_id column. Used by
# the stepwise open() migration; the current version is USER_VERSION.
_SCHEMA_VERSION_PAGE_ORDER = 2


def _loggerise(variables: object) -> object:
    logger_vars = None
    if variables:
        tuple_flag = False
        if isinstance(variables, tuple):
            tuple_flag = True
        logger_vars = list(cast("Iterable[object]", variables))
        for i, item in enumerate(logger_vars):
            if isinstance(item, (bytes, bytearray)):
                logger_vars[i] = "binary data"
            elif isinstance(item, (tuple, list)):
                logger_vars[i] = _loggerise(logger_vars[i])
        if tuple_flag:
            logger_vars = tuple(logger_vars)
    return logger_vars


class DocThread(SaveThread):
    """subclass basethread for document."""

    heightt = THUMBNAIL
    widtht = THUMBNAIL
    _action_id = 0
    _in_batch = False
    _batch_pending_snapshot = False
    _db = None
    _temp_db = None
    dir = None

    def __init__(self, **kwargs: object) -> None:
        """Initialise DocThread."""
        for key, attr in [("dir", "dir"), ("db", "_db")]:
            if key in kwargs:
                setattr(self, attr, kwargs.pop(key))
        super().__init__()
        self.dir, self._db = self._set_paths(
            cast("str | pathlib.Path | None", self.dir),
            cast("str | pathlib.Path | None", self._db),
        )
        self._temp_db = self._db
        self.db_files = [
            self._db,
            self.dir / pathlib.Path(self._db.name + "-wal"),
            self.dir / pathlib.Path(self._db.name + "-shm"),
        ]
        self._con = {}
        self._cur = {}
        self._write_tid = None
        self.start()
        if not self._wait_for_database_init():
            logger.error("Failed to initialize DocThread for %s", self._db)

    def _set_paths(
        self, directory: str | pathlib.Path | None, db: str | pathlib.Path | None
    ) -> tuple[pathlib.Path, pathlib.Path]:
        """Resolve the database and working directory paths."""
        if db is not None:
            db = pathlib.Path(db)
        if directory is not None:
            directory = pathlib.Path(directory)
        elif db is not None:
            directory = db.parent
        else:
            directory = pathlib.Path(tempfile.gettempdir())
        if not isinstance(db, pathlib.Path):
            db = directory / "document.sdb"
        return directory, db

    def _wait_for_database_init(self) -> bool:
        """Wait for the database to be created, unless a timeout occurs."""
        mlp = GLib.MainLoop()
        success = False
        timed_out = False

        def on_finished(_response: Response) -> None:
            nonlocal success
            success = True
            mlp.quit()

        def on_timeout() -> bool:
            nonlocal timed_out
            timed_out = True
            mlp.quit()
            return cast("bool", (GLib.SOURCE_REMOVE))

        timeout_id = GLib.timeout_add(10000, on_timeout)  # to prevent it hanging
        self.send(
            "create",
            self._db,
            finished_callback=on_finished,
            error_callback=lambda _x: mlp.quit(),
        )
        mlp.run()
        if not timed_out:
            GLib.source_remove(timeout_id)
        return success

    def _connect(self) -> None:
        tid = threading.get_native_id()
        if tid not in self._con:
            logger.debug("Connecting to database %s in thread %s", self._db, tid)
            self._con[tid] = sqlite3.connect(
                cast("str | pathlib.Path", self._db), check_same_thread=False
            )
            self._con[tid].isolation_level = "IMMEDIATE"
            self._cur[tid] = self._con[tid].cursor()

    def _execute(
        self, query: str, params: tuple[object, ...] | list[object] | None = None
    ) -> None:
        """Execute a query on the database."""
        self._connect()
        tid = threading.get_native_id()
        logger.debug("_execute(%s, %s) in tid %s", query, _loggerise(params), tid)
        if params is None:
            self._cur[tid].execute(query)
        else:
            self._cur[tid].execute(query, params)

    def _executemany(
        self,
        query: str,
        params: Iterable[Sequence[object]] | None = None,
    ) -> None:
        """Execute a query on the database."""
        self._connect()
        tid = threading.get_native_id()
        logger.debug("_executemany(%s, %s) in tid %s", query, _loggerise(params), tid)
        if params is None:
            self._cur[tid].executemany(query)
        else:
            self._cur[tid].executemany(query, params)

    def _fetchone(self) -> tuple[object, ...] | None:
        """Fetch one row from the database."""
        tid = threading.get_native_id()
        result = self._cur[tid].fetchone()
        logger.debug("_fetchone() in tid %s returned %s", tid, _loggerise(result))
        return cast("tuple[object, ...] | None", (result))

    def _fetchall(self) -> list[tuple[object, ...]]:
        """Fetch one row from the database."""
        tid = threading.get_native_id()
        result = self._cur[tid].fetchall()
        logger.debug("fetchall() in tid %s returned %s", tid, _loggerise(result))
        return cast("list[tuple[object, ...]]", (result))

    def _check_write_tid(self) -> None:
        tid = threading.get_native_id()
        if self._write_tid is not None:
            if self._write_tid != tid:
                msg = (
                    f"Attempted to write to database with tid {tid}, but the "
                    f"database was created with tid {self._write_tid}"
                )
                raise RuntimeError(msg)
        else:
            self._write_tid = tid

    def do_create(self, request: Request) -> None:
        """Open a saved database."""
        self._check_write_tid()
        self._db = request.args[0]
        if (
            pathlib.Path(cast("str", self._db)).exists()
            and Path(cast("str", self._db)).stat().st_size
        ):
            logger.warning(
                "Database %s already exists, not creating it again", self._db
            )
            self.open(cast("str | Path", self._db))
            return
        self._execute("PRAGMA journal_mode=WAL")
        self._execute(f"PRAGMA application_id={APPLICATION_ID}")
        self._execute(f"PRAGMA user_version={USER_VERSION}")
        self._execute("""CREATE TABLE image(
                id INTEGER PRIMARY KEY,
                image BLOB,
                thumb BLOB,
                original INTEGER NOT NULL DEFAULT 0)""")
        self._execute("""CREATE TABLE page(
                id INTEGER PRIMARY KEY,
                image_id INTEGER NOT NULL,
                x_res FLOAT,
                y_res FLOAT,
                std_dev TEXT,
                mean TEXT,
                saved BOOL,
                text TEXT,
                annotations TEXT,
                FOREIGN KEY (image_id) REFERENCES image(id))""")
        self._execute("""CREATE TABLE page_order(
                action_id INTEGER NOT NULL,
                row_id INTEGER NOT NULL,
                page_id INTEGER NOT NULL,
                initial_page_id INTEGER NOT NULL,
                FOREIGN KEY (page_id) REFERENCES page(id),
                PRIMARY KEY (action_id, row_id))""")
        self._execute("""CREATE TABLE selection(
                action_id INTEGER PRIMARY KEY,
                row_ids TEXT NOT NULL)""")

    def open(self, db: str | pathlib.Path) -> None:
        """Open a saved database."""
        self._db = db
        self._connect()
        self._execute("PRAGMA application_id")
        application_id = self._fetchone()
        if (
            application_id is not None
            and application_id[0] is not None
            and application_id[0] != APPLICATION_ID
        ):
            msg = (
                f"{self._db} is not a scantpaper session file "
                f"(application_id={application_id[0]})"
            )
            raise TypeError(msg)
        self._execute("PRAGMA user_version")
        user_version = self._fetchone()
        if user_version is not None:
            version = cast("int", user_version[0])
            if version > USER_VERSION:
                logger.warning(
                    "%s was created by a newer version of scantpaper.", self._db
                )
            else:
                migrated = version
                if version == 1:
                    # migration from 1 to 2
                    self._execute(
                        "ALTER TABLE page_order ADD COLUMN initial_page_id INTEGER"
                    )
                    self._execute("UPDATE page_order SET initial_page_id = page_id")
                    migrated = _SCHEMA_VERSION_PAGE_ORDER
                if migrated == _SCHEMA_VERSION_PAGE_ORDER:
                    # migration from 2 to 3: record whether the stored bytes
                    # are an unmodified imported original so PDF saves can
                    # embed them without re-encoding. Legacy rows default to
                    # 0 (generated).
                    self._execute(
                        "ALTER TABLE image ADD COLUMN original INTEGER NOT NULL"
                        " DEFAULT 0"
                    )
                    migrated = USER_VERSION
                if migrated != version:
                    self._execute(f"PRAGMA user_version = {USER_VERSION}")
                    self._con[threading.get_native_id()].commit()
        self._migrate_page_order_schema()
        self._delete_unreferenced_rows()
        self._con[threading.get_native_id()].commit()
        self._action_id = self._latest_action_id()

    def _migrate_page_order_schema(self) -> None:
        """Detect and rebuild a legacy page_order schema with a page_number column."""
        self._execute("PRAGMA table_info(page_order)")
        columns = [row[1] for row in self._fetchall()]
        if "page_number" not in columns:
            return
        logger.info("Migrating legacy page_order schema (dropping page_number)")
        self._execute("""CREATE TABLE page_order_new(
                action_id INTEGER NOT NULL,
                row_id INTEGER NOT NULL,
                page_id INTEGER NOT NULL,
                initial_page_id INTEGER NOT NULL,
                FOREIGN KEY (page_id) REFERENCES page(id),
                PRIMARY KEY (action_id, row_id))""")
        self._execute(
            """INSERT INTO page_order_new (action_id, row_id, page_id, initial_page_id)
               SELECT action_id, row_id, page_id, initial_page_id FROM page_order"""
        )
        self._execute("DROP TABLE page_order")
        self._execute("ALTER TABLE page_order_new RENAME TO page_order")
        self._con[threading.get_native_id()].commit()

    def do_open(self, request: Request) -> None:
        """Open a saved database on the worker thread."""
        self.open(cast("str | Path", request.args[0]))

    def do_restore_snapshot(self, request: Request) -> None:
        """Copy a crashed snapshot into the scratch database and open it.

        The copy is made beside the scratch database and only replaces it once
        SQLite has accepted the source. A failure therefore leaves both the
        current document and the snapshot untouched.
        """
        snapshot = Path(cast("str", request.args[0]))
        if self._temp_db is None:
            msg = "Temporary session database is not configured"
            raise RuntimeError(msg)
        dest = Path(cast("str | Path", self._temp_db))
        if not snapshot.is_file():
            msg = f"Error: Unable to read {snapshot}"
            raise FileNotFoundError(msg)
        if snapshot.resolve() == dest.resolve():
            msg = "Refusing to restore the current session database"
            raise ValueError(msg)

        restore = dest.with_name(f"{dest.name}.restore")
        for suffix in ("", "-wal", "-shm"):
            Path(f"{restore}{suffix}").unlink(missing_ok=True)

        source = sqlite3.connect(snapshot)
        try:
            row = source.execute("PRAGMA application_id").fetchone()
            application_id = None if row is None else cast("int | None", row[0])
            self._validate_snapshot_application_id(snapshot, application_id)

            self.close()
            target = sqlite3.connect(restore)
            try:
                source.backup(target)
            finally:
                target.close()

            # The current scratch database is only touched after the copy has
            # succeeded, so a failed copy leaves the open document intact.
            for suffix in ("-wal", "-shm"):
                Path(f"{dest}{suffix}").unlink(missing_ok=True)
            restore.replace(dest)
            for suffix in ("-wal", "-shm"):
                Path(f"{restore}{suffix}").unlink(missing_ok=True)
        except Exception:
            for suffix in ("", "-wal", "-shm"):
                Path(f"{restore}{suffix}").unlink(missing_ok=True)
            raise
        finally:
            source.close()

        previous_db = self._db
        try:
            self.open(dest)
        except Exception:
            self._db = previous_db
            raise

    @staticmethod
    def _validate_snapshot_application_id(
        snapshot: Path, application_id: int | None
    ) -> None:
        """Reject a database that does not belong to scantpaper."""
        if application_id is not None and application_id != APPLICATION_ID:
            msg = (
                f"{snapshot} is not a scantpaper session file "
                f"(application_id={application_id})"
            )
            raise TypeError(msg)

    def close(self) -> None:
        """Close all database connections."""
        for con in self._con.values():
            con.close()
        self._con.clear()
        self._cur.clear()

    @override
    def do_quit(self, _request: Request) -> None:
        """Close the database connections before stopping."""
        self.close()
        super().do_quit(_request)

    def save_as(self, db_name: str) -> None:
        """Save the current database to a new file, replacing it if present."""
        dest = Path(db_name)
        tmp = dest.with_name(f"{dest.name}.tmp")
        try:
            if tmp.is_file():
                tmp.unlink()
            self._execute("VACUUM INTO ?", (str(tmp),))
            tmp.replace(dest)
        finally:
            if tmp.is_file():
                tmp.unlink()

    def _insert_image(
        self, page: Page, if_different_from: int | None = None
    ) -> tuple[int, GdkPixbuf.Pixbuf]:
        """Insert an image to the database."""
        self._check_write_tid()
        bytes_image = page.to_stored_bytes()
        insert = True
        thumb = cast("GdkPixbuf.Pixbuf", None)
        if if_different_from is not None:
            self._execute(
                "SELECT image, thumb FROM image WHERE id = ?",
                (if_different_from,),
            )
            row = self._fetchone()
            if row is None:
                msg = f"Image id {if_different_from} not found"
                raise ValueError(msg)
            if row[0] == bytes_image:
                insert = False
                thumb = self._bytes_to_pixbuf(cast("bytes", row[1]))
        if insert:
            thumb = page.get_pixbuf_at_scale(self.heightt, self.widtht)
            self._execute(
                "INSERT INTO image (id, image, thumb, original) VALUES (NULL, ?, ?, ?)",
                (
                    bytes_image,
                    self._pixbuf_to_bytes(thumb),
                    1 if page.original else 0,
                ),
            )
            return self._cur[threading.get_native_id()].lastrowid, thumb
        return cast("int", if_different_from), thumb

    def _reuse_image_thumb(self, image_id: int) -> GdkPixbuf.Pixbuf:
        """Return the thumbnail pixbuf of the stored image with the given id."""
        self._check_write_tid()
        self._execute("SELECT thumb FROM image WHERE id = ?", (image_id,))
        row = self._fetchone()
        if row is None:
            msg = f"Image id {image_id} not found"
            raise ValueError(msg)
        return self._bytes_to_pixbuf(cast("bytes", row[0]))

    def _insert_page(self, page: Page, image_id: int) -> int:
        """Insert a page to the database."""
        self._check_write_tid()
        x_res, y_res = None, None
        if page.resolution:
            x_res, y_res = page.resolution[0], page.resolution[1]
        self._execute(
            """INSERT INTO page (
                id, image_id, x_res, y_res, mean, std_dev, saved, text, annotations)
               VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                image_id,
                x_res,
                y_res,
                None if page.mean is None else json.dumps(page.mean),
                None if page.std_dev is None else json.dumps(page.std_dev),
                page.saved,
                page.text_layer,
                page.annotations,
            ),
        )
        tid = threading.get_native_id()
        self._con[tid].commit()
        return cast("int", (self._cur[tid].lastrowid))

    def _version_page(self, initial_page_id: int, **overrides: object) -> None:
        """Create a content version of a page for the current action.

        Clones the page row the current action's `page_order` points to,
        applies the given content overrides, marks the copy unsaved, and
        repoints the current action at the copy. Callers take a snapshot
        first, so undo resolves the previous action to the older row and
        restores its content; the copy shares the image blob. Overrides may
        hold any of `text`, `annotations`, `x_res`, `y_res`, `mean`, and
        `std_dev`; absent keys keep the current row's value.

        A missing source row (e.g. a stale page id) no-ops with a warning,
        matching the silent no-op of the old in-place UPDATE.
        """
        self._check_write_tid()
        self._execute(
            """SELECT image_id, x_res, y_res, mean, std_dev, text, annotations
                FROM page
                WHERE id = (
                    SELECT page_id FROM page_order
                    WHERE initial_page_id = ? AND action_id = ?
                )""",
            (initial_page_id, self._action_id),
        )
        source = self._fetchone()
        if source is None:
            logger.warning(
                "No page row to version for %s at action %s",
                initial_page_id,
                self._action_id,
            )
            return
        image_id, x_res_cur, y_res_cur, mean_cur, std_dev_cur, text_cur, ann_cur = (
            source
        )

        def pick(name: str, current: object) -> object:
            override = overrides.get(name, _UNSET)
            return current if override is _UNSET else override

        self._execute(
            """INSERT INTO page (
                id, image_id, x_res, y_res, mean, std_dev, saved, text, annotations)
               VALUES (NULL, ?, ?, ?, ?, ?, FALSE, ?, ?)""",
            (
                image_id,
                pick("x_res", x_res_cur),
                pick("y_res", y_res_cur),
                pick("mean", mean_cur),
                pick("std_dev", std_dev_cur),
                pick("text", text_cur),
                pick("annotations", ann_cur),
            ),
        )
        new_page_id = cast("int", self._cur[threading.get_native_id()].lastrowid)
        self._execute(
            """UPDATE page_order SET page_id = ?
               WHERE initial_page_id = ? AND action_id = ?""",
            (new_page_id, initial_page_id, self._action_id),
        )

    def _shift_row_ids(self, start_row_id: int, shift: int) -> None:
        """Shift the row_ids of all rows at or after start_row_id by the given amount."""
        self._execute(
            """SELECT row_id, initial_page_id FROM page_order
               WHERE action_id = ? AND row_id >= ? ORDER BY row_id DESC""",
            (self._action_id, start_row_id),
        )
        for row_id, initial_page_id in self._fetchall():
            self._execute(
                "UPDATE page_order SET row_id = ? WHERE initial_page_id = ? AND action_id = ?",
                (cast("int", row_id) + shift, initial_page_id, self._action_id),
            )

    def _insert_page_order_after(self, initial_page_id: int, page_id: int) -> int:
        """Insert a page_order row immediately after the row with the given initial_page_id."""
        self._execute(
            "SELECT row_id FROM page_order WHERE initial_page_id = ? AND action_id = ?",
            (initial_page_id, self._action_id),
        )
        row = self._fetchone()
        if row is None:
            msg = f"Page {initial_page_id} does not exist"
            raise ValueError(msg)
        position = cast("int", row[0]) + 1
        self._shift_row_ids(position, 1)
        self._execute(
            """INSERT INTO page_order (action_id, row_id, page_id, initial_page_id)
               VALUES (?, ?, ?, ?)""",
            (self._action_id, position, page_id, page_id),
        )
        return position

    def add_page(
        self, page: Page, insert_after: int | str | None = None
    ) -> tuple[int, GdkPixbuf.Pixbuf, int]:
        """Add a page to the database, appending it or inserting it after the given page."""
        self._check_write_tid()
        self._take_snapshot()

        image_id, thumb = self._insert_image(page)
        page_id = self._insert_page(page, image_id)
        if insert_after == INSERT_AT_START:
            position = 1
            self._shift_row_ids(1, 1)
            self._execute(
                """INSERT INTO page_order (action_id, row_id, page_id, initial_page_id)
                   VALUES (?, ?, ?, ?)""",
                (self._action_id, position, page_id, page_id),
            )
        elif insert_after is None:
            self._execute(
                "SELECT MAX(row_id) FROM page_order WHERE action_id = ?",
                (self._action_id,),
            )
            max_row_id = cast(
                "int | None", cast("tuple[object, ...]", self._fetchone())[0]
            )
            if max_row_id is None:
                max_row_id = -1
            position = max_row_id + 1
            self._execute(
                """INSERT INTO page_order (action_id, row_id, page_id, initial_page_id)
                   VALUES (?, ?, ?, ?)""",
                (self._action_id, position, page_id, page_id),
            )
        else:
            position = self._insert_page_order_after(cast("int", insert_after), page_id)
        self._con[threading.get_native_id()].commit()
        return position, thumb, page_id

    def replace_page(
        self, page: Page, initial_page_id: int, *, reuse_image: bool = False
    ) -> tuple[int, GdkPixbuf.Pixbuf, int]:
        """Replace a page in the database, keeping its position."""
        self._check_write_tid()
        self._take_snapshot()

        if reuse_image:
            image_id = page.image_id
            thumb = self._reuse_image_thumb(cast("int", image_id))
        else:
            image_id, thumb = self._insert_image(page, if_different_from=page.image_id)
        page_id = self._insert_page(page, cast("int", image_id))
        self._execute(
            """UPDATE page_order SET page_id = ?
               WHERE initial_page_id = ? AND action_id = ?""",
            (
                page_id,
                initial_page_id,
                self._action_id,
            ),
        )
        self._execute(
            "SELECT row_id FROM page_order WHERE initial_page_id = ? AND action_id = ?",
            (initial_page_id, self._action_id),
        )
        position = cast("tuple[object, ...]", self._fetchone())[0]
        self._con[threading.get_native_id()].commit()
        return int(cast("int", position)), thumb, initial_page_id

    def do_delete_pages(self, request: Request) -> None:
        """Delete a page from the database."""
        self._check_write_tid()
        self._take_snapshot()
        kwargs = cast("dict[str, Any]", request.args[0])

        page_ids = cast("list[int]", kwargs.get("page_ids", []))

        if not page_ids:
            msg = "Specify page_ids"
            raise ValueError(msg)

        self._execute(
            f"""DELETE FROM page_order
                WHERE initial_page_id IN ({", ".join(["?"] * len(page_ids))})
                    AND action_id = ?""",  # noqa: S608 - placeholder count only; values are bound below
            (*page_ids, self._action_id),
        )

        # renumber remaining rows
        self._execute(
            """SELECT row_id, initial_page_id, action_id FROM page_order
               WHERE action_id = ? ORDER BY row_id""",
            (self._action_id,),
        )
        page_order = self._fetchall()
        for i, page in enumerate(page_order):
            page_order[i] = (i, page[1], self._action_id)
        self._executemany(
            "UPDATE page_order SET row_id = ? WHERE initial_page_id = ? AND action_id = ?",
            page_order,
        )
        self._con[threading.get_native_id()].commit()

        request.data(
            {
                "type": "page",
                "remove": page_ids,
            }
        )

    def do_page_number_table(self, _request: Request) -> list[list[object]]:
        """Get data for page number/thumb table on the worker thread."""
        self._execute(
            """SELECT row_id, thumb, initial_page_id
               FROM page_order, page, image
               WHERE page_id = page.id AND image_id = image.id AND action_id = ?
               ORDER BY row_id""",
            (self._action_id,),
        )
        return [
            [row[0], self._bytes_to_pixbuf(cast("bytes", row[1])), row[2]]
            for row in self._fetchall()
        ]

    def page_number_table(self) -> list[list[object]] | None:
        """Wrap do_page_number_table via send() synchronously."""
        result: list[object] = [None]
        mlp = GLib.MainLoop()

        def on_finished(response: Response) -> None:
            result[0] = response.info
            mlp.quit()

        def on_error(_response: Response) -> None:
            result[0] = None
            mlp.quit()

        self.send(
            "page_number_table",
            finished_callback=on_finished,
            error_callback=on_error,
        )
        mlp.run()
        return cast("list[list[object]] | None", result[0])

    def get_page(self, **kwargs: object) -> Page:
        """Get a page from the database."""
        if "id" in kwargs:
            self._execute(
                """SELECT
                    image, x_res, y_res, mean, std_dev, text, annotations, initial_page_id, image.id, image.original
                   FROM page, page_order, image
                   WHERE page.id = page_id
                    AND image_id = image.id
                    AND initial_page_id = ?
                    AND action_id = ?""",
                (kwargs["id"], self._action_id),
            )
        else:
            msg = "Please specify the page id"
            raise ValueError(msg)
        row = self._fetchone()
        if row is None:
            msg = f"Page id {kwargs['id']} not found"
            raise ValueError(msg)
        return Page.from_bytes(
            cast("bytes", row[0]),
            id=kwargs["id"],
            resolution=(row[1], row[2], "PixelsPerInch"),
            mean=None
            if row[3] is None
            else json.loads(cast("str", row[3]), strict=False),
            std_dev=None
            if row[4] is None
            else json.loads(cast("str", row[4]), strict=False),
            text_layer=row[5],
            annotations=row[6],
            image_id=row[8],
            original=bool(row[9]),
        )

    def do_get_page(self, request: Request) -> Page:
        """Get a page from the database on the worker thread."""
        kwargs = cast("dict[str, Any]", request.args[0])
        return self.get_page(**kwargs)

    def do_clone_pages(self, request: Request) -> list[int]:
        """Clone pages in the database."""
        self._check_write_tid()
        self._take_snapshot()
        kwargs = cast("dict[str, Any]", request.args[0])
        page_ids = cast("list[int]", kwargs["page_ids"])
        dest = kwargs["dest"]
        self._execute(
            f"""SELECT po1.initial_page_id, page.image_id, page.x_res,
                       page.y_res, page.mean, page.std_dev, page.saved,
                       page.text, page.annotations
                FROM page_order po1
                JOIN page ON page.id = po1.page_id
                WHERE po1.initial_page_id IN ({", ".join(["?"] * len(page_ids))})
                  AND po1.action_id = (
                      SELECT MAX(action_id) FROM page_order po2
                      WHERE po2.initial_page_id = po1.initial_page_id
                      AND po2.action_id <= ?
                  )""",  # noqa: S608 - placeholder count only; values are bound below
            (*page_ids, self._action_id),
        )
        # Preserve the caller's page order rather than SQLite's row order.
        order = {page_id: index for index, page_id in enumerate(page_ids)}
        fetched = sorted(
            self._fetchall(),
            key=lambda row: order.get(cast("int", row[0]), len(order)),
        )
        pages = [row[1:] for row in fetched]
        image_ids = [page[0] for page in pages]
        self._execute(
            f"SELECT id, image, thumb FROM image WHERE id IN ({', '.join(['?'] * len(image_ids))})",  # noqa: S608 - placeholder count only; values are bound below
            (*image_ids,),
        )
        # Keep the image rows in the same order as the pages they belong to, so
        # the inserted rows below pair each copy with its own image.
        image_rows = {cast("int", row[0]): (row[1], row[2]) for row in self._fetchall()}
        images = [image_rows[cast("int", image_id)] for image_id in image_ids]
        self._executemany(
            "INSERT INTO image (id, image, thumb) VALUES (NULL, ?, ?)",
            images,
        )
        tid = threading.get_native_id()
        self._execute("SELECT last_insert_rowid()")
        first_image_id = (
            cast("int", cast("tuple[object, ...]", self._fetchone())[0])
            - len(pages)
            + 1
        )
        for i, page in enumerate(pages):
            pages[i] = (first_image_id + i, *page[1:])
        self._executemany(
            """INSERT INTO page (
                id, image_id, x_res, y_res, mean, std_dev, saved, text, annotations)
               VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)""",
            pages,
        )
        self._execute("SELECT last_insert_rowid()")
        first_page_id = (
            cast("int", cast("tuple[object, ...]", self._fetchone())[0])
            - len(pages)
            + 1
        )
        self._execute(
            "SELECT MAX(row_id) FROM page_order WHERE action_id = ?",
            (self._action_id,),
        )
        max_row_id = cast("tuple[object, ...]", self._fetchone())[0]

        # if we are not adding the cloned pages to the end, shift the rows after dest
        if dest <= max_row_id:
            self._shift_row_ids(dest, len(pages))

        new_pages = [
            (
                self._action_id,
                dest + i,
                first_page_id + i,
                first_page_id + i,
            )
            for i in range(len(pages))
        ]
        self._executemany(
            """INSERT INTO page_order (action_id, row_id, page_id, initial_page_id)
               VALUES (?, ?, ?, ?)""",
            new_pages,
        )
        self._con[tid].commit()

        self._execute(
            f"""SELECT row_id, thumb, initial_page_id
                          FROM page_order, page, image
                          WHERE action_id = ?
                           AND page_id = page.id
                           AND image_id = image.id
                           AND page_id IN ({", ".join(["?"] * len(new_pages))})
                          ORDER BY row_id""",  # noqa: S608 - placeholder count only; values are bound below
            (self._action_id, *[row[2] for row in new_pages]),
        )
        rows = []
        for record in self._fetchall():
            row = list(record)
            row[1] = self._bytes_to_pixbuf(cast("bytes", row[1]))
            rows.append(row)
        request.data({"type": "page", "new_pages": rows})
        return [dest + i for i in range(len(pages))]

    def do_reorder_pages(self, request: Request) -> list[int]:
        """Reorder pages in the database."""
        self._check_write_tid()
        kwargs = cast("dict[str, Any]", request.args[0])
        page_ids = kwargs["page_ids"]
        dest = kwargs["dest"]
        self._execute(
            """SELECT initial_page_id FROM page_order
               WHERE action_id = ? ORDER BY row_id""",
            (self._action_id,),
        )
        current = [row[0] for row in self._fetchall()]
        moved = [pid for pid in page_ids if pid in current]
        # The frontend may still hold an id that is already gone from the
        # database (e.g. a page deleted by an earlier interrupted drag). In
        # that case there is nothing to reorder: return the current order
        # unchanged instead of building an invalid "IN ()" query.
        if not moved:
            places = ", ".join(["?"] * len(current))
            self._execute(
                f"""SELECT row_id, thumb, initial_page_id
                    FROM page_order, page, image
                    WHERE action_id = ?
                     AND page_id = page.id AND image_id = image.id
                     AND initial_page_id IN ({places})
                    ORDER BY row_id""",  # noqa: S608 - placeholder count only; values are bound below
                (self._action_id, *current),
            )
            rows = []
            for record in self._fetchall():
                row = list(record)
                row[1] = self._bytes_to_pixbuf(cast("bytes", row[1]))
                rows.append(row)
            request.data({"type": "page", "new_pages": rows})
            return [int(cast("int", row[0])) for row in rows]
        self._take_snapshot()
        moved_set = set(moved)
        remaining = [pid for pid in current if pid not in moved_set]
        remaining[dest:dest] = moved
        # In-place row_id updates can transiently collide on the
        # (action_id, row_id) UNIQUE constraint. Shift all row ids beyond the
        # final range first, then write the final permutation.
        offset = len(remaining)
        self._execute(
            "UPDATE page_order SET row_id = row_id + ? WHERE action_id = ?",
            (offset, self._action_id),
        )
        self._executemany(
            """UPDATE page_order SET row_id = ?
               WHERE initial_page_id = ? AND action_id = ?""",
            [(i, pid, self._action_id) for i, pid in enumerate(remaining)],
        )
        self._con[threading.get_native_id()].commit()

        placeholders = ", ".join(["?"] * len(moved))
        self._execute(
            f"""SELECT row_id, thumb, initial_page_id
                FROM page_order, page, image
                WHERE action_id = ?
                 AND page_id = page.id AND image_id = image.id
                 AND initial_page_id IN ({placeholders})
                ORDER BY row_id""",  # noqa: S608 - placeholder count only; values are bound below
            (self._action_id, *moved),
        )
        rows = []
        for record in self._fetchall():
            row = list(record)
            row[1] = self._bytes_to_pixbuf(cast("bytes", row[1]))
            rows.append(row)
        request.data({"type": "page", "new_pages": rows})
        return [int(cast("int", row[0])) for row in rows]

    def _delete_unreferenced_rows(self) -> None:
        """Delete page and image rows that no retained state references."""
        self._execute(
            "DELETE FROM page WHERE id NOT IN (SELECT page_id FROM page_order)"
        )
        self._execute("DELETE FROM image WHERE id NOT IN (SELECT image_id FROM page)")

    def _take_snapshot(self) -> None:
        """Take a snapshot of the current state of the document."""
        self._check_write_tid()

        if self._in_batch:
            # Inside a batch only the first page operation records a
            # snapshot, so the whole batch shares one undo step.
            if not self._batch_pending_snapshot:
                return
            self._batch_pending_snapshot = False

        # in case the user has undone one or more actions, before taking a
        # snapshot, remove the redo steps
        self._execute("DELETE FROM page_order WHERE action_id > ?", (self._action_id,))
        redo_discarded = self._cur[threading.get_native_id()].rowcount
        self._execute("DELETE FROM selection WHERE action_id > ?", (self._action_id,))
        if redo_discarded:
            # Page and image rows reachable only from the discarded steps are
            # no longer referenced by any retained action.
            self._delete_unreferenced_rows()

        # copy page ids and order to buffer
        self._execute(
            """SELECT row_id, page_id, initial_page_id
                FROM page_order
                WHERE action_id = ?""",
            (self._action_id,),
        )
        snapshot = self._fetchall()

        # Copy selection to buffer
        self._execute(
            "SELECT row_ids FROM selection WHERE action_id = ?",
            (self._action_id,),
        )
        selection_row = self._fetchone()
        row_ids = selection_row[0] if selection_row is not None else "[]"

        self._action_id += 1
        snapshot = [(self._action_id, *row) for row in snapshot]
        self._executemany(
            """INSERT INTO page_order (action_id, row_id, page_id, initial_page_id)
               VALUES (?, ?, ?, ?)""",
            snapshot,
        )

        # Insert selection for new action_id
        self._execute(
            "INSERT INTO selection (action_id, row_ids) VALUES (?, ?)",
            (self._action_id, row_ids),
        )

        self._con[threading.get_native_id()].commit()

    def _get_snapshot(self) -> list[list[object]]:
        """Fetch the snapshot of the document with the given action id."""
        self._execute(
            """SELECT row_id, thumb, initial_page_id
                FROM page_order, page, image
                WHERE action_id = ? AND page_id = page.id AND image_id = image.id
                ORDER BY row_id""",
            (self._action_id,),
        )

        rows = []
        for record in self._fetchall():
            row = list(record)
            row[0] = (
                cast("int", row[0]) + 1
            )  # page numbers shown to the user are 1-based
            row[1] = self._bytes_to_pixbuf(cast("bytes", row[1]))
            rows.append(row)
        return rows

    def _pixbuf_to_bytes(self, pixbuf: GdkPixbuf.Pixbuf | None) -> bytes:
        """Given a pixbuf, return the equivalent bytes, in order to store them as a blob."""
        if pixbuf is None:
            return b""
        _success, buffer = pixbuf.save_to_bufferv("png", [], [])
        return cast("bytes", (buffer))

    def _bytes_to_pixbuf(self, blob: bytes) -> GdkPixbuf.Pixbuf:
        """Given a stream of bytes, return the equivalent pixbuf."""
        with tempfile.NamedTemporaryFile(dir=self.dir, suffix=".png") as temp:
            temp.write(blob)
            temp.flush()
            return GdkPixbuf.Pixbuf.new_from_file(temp.name)

    def _latest_action_id(self) -> int:
        """Return the newest action recorded in the session history, or 0."""
        self._execute(
            """SELECT MAX(action_id) FROM (
                   SELECT action_id FROM page_order
                   UNION ALL
                   SELECT action_id FROM selection
               )"""
        )
        row = self._fetchone()
        if row is None or not isinstance(row[0], int):
            return 0
        return row[0]

    def can_undo(self) -> bool:
        """Check whether undo is possible."""
        self._execute("SELECT min(action_id) FROM page_order")
        min_page = cast("tuple[object, ...]", self._fetchone())[0]
        self._execute("SELECT min(action_id) FROM selection")
        min_sel = cast("tuple[object, ...]", self._fetchone())[0]
        ids = [x for x in [min_page, min_sel] if isinstance(x, int)]
        min_action_id = min(ids) if ids else None
        return min_action_id is not None and min_action_id <= self._action_id

    def can_redo(self) -> bool:
        """Check whether redo is possible."""
        return self._latest_action_id() > self._action_id

    def do_undo(self, _request: Request) -> dict[str, object]:
        """Undo handler — decrements action_id, returns snapshot and selection."""
        if not self.can_undo():
            msg = "No more undo steps possible"
            raise StopIteration(msg)

        self._action_id -= 1
        return {
            "snapshot": self._get_snapshot(),
            "selection": self.get_selection(),
        }

    def do_redo(self, _request: Request) -> dict[str, object]:
        """Redo handler — increments action_id, returns snapshot and selection."""
        if not self.can_redo():
            msg = "No more redo steps possible"
            raise StopIteration(msg)

        self._action_id += 1
        return {
            "snapshot": self._get_snapshot(),
            "selection": self.get_selection(),
        }

    def get_selection(self) -> list[int]:
        """Get the selected row ids for the current action_id."""
        self._execute(
            "SELECT row_ids FROM selection WHERE action_id = ?",
            (self._action_id,),
        )
        row_ids = self._fetchone()
        return cast(
            "list[int]",
            (json.loads(cast("str", row_ids[0])) if row_ids is not None else []),
        )

    def do_set_selection(self, request: Request) -> None:
        """Set the selected row ids for the current action_id."""
        self._check_write_tid()
        row_ids = json.dumps(request.args[0])
        self._execute(
            """INSERT INTO selection (action_id, row_ids) VALUES (?, ?)
                ON CONFLICT(action_id) DO UPDATE SET row_ids = ?""",
            (self._action_id, row_ids, row_ids),
        )
        self._con[threading.get_native_id()].commit()

    def do_set_saved(self, request: Request) -> None:
        """Mark given page as saved."""
        self._check_write_tid()
        if len(request.args) > 1:
            page_id, saved = request.args
        else:
            page_id = request.args[0]
            saved = True
        if not isinstance(page_id, list):
            page_id = [page_id]
        self._execute(
            f"""UPDATE page SET saved = ? WHERE id IN (
                SELECT page_id FROM page_order
                WHERE initial_page_id IN ({", ".join(["?"] * len(page_id))})
                AND action_id = ?
            )""",  # noqa: S608 - placeholder count only; values are bound below
            (
                saved,
                *page_id,
                self._action_id,
            ),
        )
        self._con[threading.get_native_id()].commit()

    def mark_all_pages_saved(self) -> None:
        """Mark every page as saved."""
        self._execute("UPDATE page SET saved = 1")
        self._con[threading.get_native_id()].commit()

    def db_is_temporary(self) -> bool:
        """Return whether the working database is the temporary scratch file."""
        if self._db is None or self._temp_db is None:
            return False
        return str(self._db) == str(self._temp_db)

    def pages_saved(self) -> bool:
        """Check that all pages have been saved."""
        if not self.db_is_temporary():
            return True
        self._execute(
            """SELECT COUNT(id)
                FROM page_order, page
                WHERE saved = 0 and page_id = id AND action_id = ?""",
            (self._action_id,),
        )
        return cast("tuple[object, ...]", self._fetchone())[0] == 0

    def get_thumb(self, page_id: int) -> GdkPixbuf.Pixbuf:
        """Get the thumbnail for the given page_id."""
        self._execute(
            """SELECT thumb FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
            (page_id, self._action_id),
        )
        return self._bytes_to_pixbuf(
            cast("bytes", cast("tuple[object, ...]", self._fetchone())[0])
        )

    def get_text(self, page_id: int) -> str | None:
        """Get the text layer for the given page."""
        self._execute(
            """SELECT text FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
            (page_id, self._action_id),
        )
        return cast("str | None", cast("tuple[object, ...]", self._fetchone())[0])

    def do_get_text_layers(self, request: Request) -> list[str | None]:
        """Return the requested pages' text layers in the order requested."""
        kwargs = cast("dict[str, Any]", request.args[0])
        page_ids = cast("list[int]", kwargs["page_ids"])
        if not page_ids:
            return []
        placeholders = ", ".join(["?"] * len(page_ids))
        self._execute(
            f"""SELECT page_order.initial_page_id, page.text
                FROM page_order
                JOIN page ON page.id = page_order.page_id
                WHERE page_order.action_id = ?
                 AND page_order.initial_page_id IN ({placeholders})""",  # noqa: S608 - placeholder count only; values are bound below
            (self._action_id, *page_ids),
        )
        layers = {
            cast("int", row[0]): cast("str | None", row[1]) for row in self._fetchall()
        }
        return [layers.get(page_id) for page_id in page_ids]

    def parse_bboxtree(self, json_string: str, **kwargs: object) -> uuid.UUID:
        """Parse bboxtree in thread."""
        callbacks = _note_callbacks(kwargs)
        return self.send("parse_bboxtree", json_string, **callbacks)

    def do_parse_bboxtree(self, request: Request) -> dict[str, object]:
        """Parse bboxtree in thread."""
        json_string = request.args[0]
        tree = Bboxtree(cast("str | None", json_string))
        bboxes = list(tree.each_bbox())
        words = []
        for i, box in enumerate(bboxes):
            if box.get("type") == "word" and len(box.get("text", "")) > 0:
                words.append((i, box.get("confidence", 100)))

        # Sort by confidence
        words.sort(key=lambda x: x[1])

        return {
            "bboxes": bboxes,
            "sorted_word_indices": [x[0] for x in words],
        }

    def set_text(self, page_id: int, text: str, **kwargs: object) -> uuid.UUID:
        """Set the text layer for the given page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("set_text", page_id, text, **callbacks)

    def do_set_text(self, request: Request) -> None:
        """Set the text layer for the given page."""
        self._take_snapshot()
        self._check_write_tid()
        page_id, text = request.args
        self._version_page(cast("int", page_id), text=text)
        self._con[threading.get_native_id()].commit()

    def import_hocr(self, **kwargs: object) -> uuid.UUID:
        """Import text layers from an hOCR file into the given pages."""
        callbacks = _note_callbacks(kwargs)
        return self.send("import_hocr", kwargs, **callbacks)

    def _read_hocr_pages(self, path: str) -> list[Bboxtree]:
        """Read and parse an hOCR file into one tree per page."""
        try:
            hocr = pathlib.Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as err:
            msg = _("Error reading hOCR file %(path)s: %(error)s") % {
                "path": path,
                "error": err,
            }
            raise ValueError(msg) from err
        try:
            trees = Bboxtree.from_hocr_pages(hocr)
        except (TypeError, ValueError) as err:
            msg = _("Error parsing hOCR file %(path)s: %(error)s") % {
                "path": path,
                "error": err,
            }
            raise ValueError(msg) from err
        if not trees:
            msg = _("The file contains no hOCR pages.")
            raise ValueError(msg)
        return trees

    def _validate_hocr_pages(
        self,
        request: Request,
        page_ids: list[int],
        trees: list[Bboxtree],
    ) -> list[str | None]:
        """Validate page count and geometry and return the text to import."""
        if len(trees) != len(page_ids):
            msg = _(
                "The hOCR file contains %(found)i pages, but "
                "%(expected)i pages are selected."
            ) % {"found": len(trees), "expected": len(page_ids)}
            raise ValueError(msg)

        texts: list[str | None] = []
        for position, (page_id, tree) in enumerate(
            zip(page_ids, trees, strict=True), start=1
        ):
            request.data(
                _("Checking hOCR page %(current)i of %(total)i")
                % {"current": position, "total": len(page_ids)}
            )
            page = self.get_page(id=page_id)
            width, height = page.get_size()
            root = tree.bbox_tree[0] if tree.bbox_tree else None
            bbox = root.get("bbox") if root is not None else None
            if bbox is None:
                msg = _("The hOCR page for page %(page)i has no page box.") % {
                    "page": position
                }
                raise ValueError(msg)
            found_width, found_height = bbox[2], bbox[3]
            if (
                bbox[0] != 0
                or bbox[1] != 0
                or abs(found_width - width) > HOCR_PAGE_BOX_TOLERANCE
                or abs(found_height - height) > HOCR_PAGE_BOX_TOLERANCE
            ):
                msg = _(
                    "The hOCR page for page %(page)i is "
                    "%(found_width)ix%(found_height)i, but the page is "
                    "%(width)ix%(height)i."
                ) % {
                    "page": position,
                    "found_width": found_width,
                    "found_height": found_height,
                    "width": width,
                    "height": height,
                }
                raise ValueError(msg)
            texts.append(
                tree.json()
                if any(box.get("text") for box in tree.each_bbox())
                else None
            )
        return texts

    def do_import_hocr(self, request: Request) -> None:
        """Import an hOCR file into the selected pages as one action."""
        options = cast("dict[str, object]", request.args[0])
        path = cast("str", options["path"])
        page_ids = cast("list[int]", options["list_of_pages"])
        if not page_ids:
            request.error(None, _("No pages selected for hOCR import."))
            return

        try:
            trees = self._read_hocr_pages(path)
            texts = self._validate_hocr_pages(request, page_ids, trees)
        except ValueError as err:
            request.error(None, str(err))
            return

        self.check_cancelled()
        previous_action_id = self._action_id
        self._take_snapshot()
        try:
            for position, (page_id, text) in enumerate(
                zip(page_ids, texts, strict=True), start=1
            ):
                self.check_cancelled()
                request.data(
                    _("Importing hOCR page %(current)i of %(total)i")
                    % {"current": position, "total": len(page_ids)}
                )
                self._version_page(page_id, text=text)
            self._con[threading.get_native_id()].commit()
        except Exception:
            self._con[threading.get_native_id()].rollback()
            if self._action_id != previous_action_id:
                self._execute(
                    "DELETE FROM page_order WHERE action_id = ?",
                    (self._action_id,),
                )
                self._execute(
                    "DELETE FROM selection WHERE action_id = ?",
                    (self._action_id,),
                )
                self._action_id = previous_action_id
                self._con[threading.get_native_id()].commit()
            raise

    def get_annotations(self, page_id: int) -> str | None:
        """Get the annotations layer for the given page."""
        self._execute(
            """SELECT annotations FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
            (page_id, self._action_id),
        )
        return cast("str | None", cast("tuple[object, ...]", self._fetchone())[0])

    def set_annotations(
        self, page_id: int, annotations: str, **kwargs: object
    ) -> uuid.UUID:
        """Set the annotations layer for the given page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("set_annotations", page_id, annotations, **callbacks)

    def do_set_annotations(self, request: Request) -> None:
        """Set the annotations layer for the given page."""
        self._take_snapshot()
        self._check_write_tid()
        page_id, annotations = request.args
        self._version_page(cast("int", page_id), annotations=annotations)
        self._con[threading.get_native_id()].commit()

    def get_resolution(self, page_id: int) -> tuple[float | None, float | None] | None:
        """Get the resolution for the given page."""
        self._execute(
            """SELECT x_res, y_res FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
            (page_id, self._action_id),
        )
        return cast("tuple[float | None, float | None] | None", self._fetchone())

    def do_set_resolution(self, request: Request) -> None:
        """Set the resolution for the given page."""
        self._take_snapshot()
        self._check_write_tid()
        page_id, x_res, y_res = request.args
        self._version_page(cast("int", page_id), x_res=x_res, y_res=y_res)
        self._con[threading.get_native_id()].commit()

    def get_mean_std_dev(self, page_id: int) -> tuple[list[float], list[float]]:
        """Get the mean and std_dev for the given page."""
        self._execute(
            """SELECT mean, std_dev FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
            (page_id, self._action_id),
        )
        mean, std_dev = cast("tuple[object, ...]", self._fetchone())
        mean = json.loads(cast("str", mean), strict=False)
        std_dev = json.loads(cast("str", std_dev), strict=False)
        return cast("tuple[list[float], list[float]]", (mean, std_dev))

    def do_set_mean_std_dev(self, request: Request) -> None:
        """Set the mean and std_dev for the given page."""
        self._take_snapshot()
        self._check_write_tid()
        page_id, mean, std_dev = request.args
        self._version_page(
            cast("int", page_id),
            mean=json.dumps(mean),
            std_dev=json.dumps(std_dev),
        )
        self._con[threading.get_native_id()].commit()

    def rotate(self, **kwargs: object) -> uuid.UUID:
        """Rotate page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("rotate", kwargs, **callbacks)

    def do_begin_batch(self, _request: Request) -> None:
        """Set the batch flag so page ops share a single undo step."""
        self._in_batch = True
        self._batch_pending_snapshot = True

    def do_end_batch(self, _request: Request) -> None:
        """Clear the batch flag."""
        self._in_batch = False
        self._batch_pending_snapshot = False

    def _rotate_page(self, page: Page, angle: int) -> None:
        """Rotate a page image, its geometry and any text layer."""
        logger.info("Rotating %s by %s degrees", page.id, angle)
        page.image_object = page.image_object.rotate(angle, expand=True)
        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        if angle in (-270, -90, 90, 270):
            page.width, page.height = page.height, page.width
            resolution = cast("tuple[float, float, str]", page.resolution)
            page.resolution = (
                resolution[1],
                resolution[0],
                resolution[2],
            )
        if isinstance(page.text_layer, str) and page.text_layer:
            page.text_layer = Bboxtree(page.text_layer).rotate(angle).json()

    def do_rotate(self, request: Request) -> None:
        """Rotate page in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        self._rotate_page(page, options["angle"])
        self.check_cancelled()
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def analyse(self, **kwargs: object) -> uuid.UUID:
        """Analyse page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("analyse", kwargs, **callbacks)

    def do_analyse(self, request: Request) -> None:
        """Analyse page in thread."""
        options = cast("dict[str, Any]", request.args[0])
        list_of_pages = options["list_of_pages"]

        i = 1
        total = len(list_of_pages)
        for page_id in list_of_pages:
            page = self.get_page(id=page_id)
            self.progress = (i - 1) / total
            self.message = _("Analysing page %(current)i of %(total)i") % {
                "current": i,
                "total": total,
            }
            i += 1
            self.check_cancelled()

            stat = ImageStat.Stat(cast("Image.Image", page.image_object))
            # ImageStat seems to have a bug here. Working around it.
            if stat.count == [0]:
                page.mean = [0.0]
                page.std_dev = [0.0]
            else:
                page.mean = stat.mean
                page.std_dev = stat.stddev
            logger.info("std dev: %s mean: %s", page.std_dev, page.mean)
            self.check_cancelled()

            page.analyse_time = dt.datetime.now(_LOCAL_TZ)
            request.data(
                {
                    "type": "page",
                    "row": self.replace_page(page, cast("int", page.id)),
                    "replace": page.id,
                }
            )

    def threshold(self, **kwargs: object) -> uuid.UUID:
        """Threshold page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("threshold", kwargs, **callbacks)

    def do_threshold(self, request: Request) -> None:
        """Threshold page in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        self.check_cancelled()

        threshold = options["threshold"]
        logger.info("Threshold %s with %s", page.id, threshold)

        # A pixel is ink when it differs from white in any channel by more than
        # the threshold, i.e. when min(R,G,B) falls below the cutoff.
        cutoff = round(255 * (100 - threshold) / 100)
        red, green, blue = page.image_object.convert("RGB").split()
        min_channel = ImageChops.darker(ImageChops.darker(red, green), blue)
        page.image_object = min_channel.point(
            lambda p: 0 if p < cutoff else 255
        ).convert("1")
        self.check_cancelled()

        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def reduce_colours(self, **kwargs: object) -> uuid.UUID:
        """Reduce a page to a small palette."""
        callbacks = _note_callbacks(kwargs)
        return self.send("reduce_colours", kwargs, **callbacks)

    def do_reduce_colours(self, request: Request) -> None:
        """Reduce a page to at most a chosen number of colours."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        self.check_cancelled()

        colours = int(options["colours"])
        logger.info("Reduce colours of %s to %s", page.id, colours)

        image = cast("Image.Image", page.image_object)
        if image.mode in ("1", "CMYK") or _has_alpha(image):
            # Bilevel pages are already at most two colours; alpha would be
            # discarded by the quantizer; CMYK quantization is unsupported.
            return
        page.image_object = quantize_image(image, colours)
        self.check_cancelled()

        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        page.original = False
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def brightness_contrast(self, **kwargs: object) -> uuid.UUID:
        """Adjust brightness and contrast."""
        callbacks = _note_callbacks(kwargs)
        return self.send("brightness_contrast", kwargs, **callbacks)

    def do_brightness_contrast(self, request: Request) -> None:
        """Adjust brightness and contrast in thread."""
        options = cast("dict[str, Any]", request.args[0])
        brightness, contrast = options["brightness"], options["contrast"]
        page = self.get_page(id=options["page"])
        logger.info(
            "Enhance %s with brightness %s, contrast %s",
            page.id,
            brightness,
            contrast,
        )
        self.check_cancelled()

        if page.image_object.mode in ("P", "1"):
            page.image_object = page.image_object.convert("RGB")
        page.image_object = ImageEnhance.Brightness(
            cast("Image.Image", page.image_object)
        ).enhance(brightness)
        page.image_object = ImageEnhance.Contrast(page.image_object).enhance(contrast)
        self.check_cancelled()

        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def negate(self, **kwargs: object) -> uuid.UUID:
        """Negate page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("negate", kwargs, **callbacks)

    def do_negate(self, request: Request) -> None:
        """Negate page in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])

        logger.info("Invert %s", page.id)
        if page.image_object.mode in ("P", "RGBA"):
            page.image_object = page.image_object.convert("RGB")
        page.image_object = ImageOps.invert(cast("Image.Image", page.image_object))
        self.check_cancelled()

        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def unsharp(self, **kwargs: object) -> uuid.UUID:
        """Run unsharp mask."""
        callbacks = _note_callbacks(kwargs)
        return self.send("unsharp", kwargs, **callbacks)

    def do_unsharp(self, request: Request) -> None:
        """Run unsharp mask in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        radius = options["radius"]
        percent = options["percent"]
        threshold = options["threshold"]

        logger.info(
            "Unsharp mask %s radius %s percent %s threshold %s",
            page.id,
            radius,
            percent,
            threshold,
        )
        if page.image_object.mode in ("P", "1"):
            page.image_object = page.image_object.convert("RGB")
        page.image_object = page.image_object.filter(
            ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=threshold)
        )
        self.check_cancelled()

        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def crop(self, **kwargs: object) -> uuid.UUID:
        """Crop page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("crop", kwargs, **callbacks)

    def do_crop(self, request: Request) -> None:
        """Crop page in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        left = options["x"]
        top = options["y"]
        width = options["w"]
        height = options["h"]

        if width <= 0 or height <= 0:
            msg = "Cannot crop with a selection of zero or negative size"
            raise ValueError(msg)

        logger.info("Crop %s x %s y %s w %s h %s", page.id, left, top, width, height)

        page.image_object = page.image_object.crop(
            (left, top, left + width, top + height)
        )
        self.check_cancelled()

        page.width = page.image_object.width
        page.height = page.image_object.height

        if page.text_layer is not None:
            bboxtree = Bboxtree(page.text_layer)
            page.text_layer = bboxtree.crop(left, top, width, height).json()

        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty
        page.saved = False
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def split_page(self, **kwargs: object) -> uuid.UUID:
        """Split page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("split_page", kwargs, **callbacks)

    def do_split_page(self, request: Request) -> None:
        """Split page in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        image = page.image_object
        image2 = image.copy()

        logger.info(
            "Splitting in direction %s @ %s -> %s + %s",
            options["direction"],
            options["position"],
            page.id,
            page.id,
        )
        # split the image
        boxes = _calculate_crop_tuples(options, cast("Image.Image", image))
        page.image_object = image.crop(boxes[0])
        image2 = image2.crop(boxes[1])
        self.check_cancelled()

        # Write them
        page.width = page.image_object.width
        page.height = page.image_object.height
        page.dirty_time = dt.datetime.now(_LOCAL_TZ)  # flag as dirty

        # split doesn't change the resolution, so we can safely copy it
        new2 = Page(
            image_object=image2,
            dir=options.get("dir"),
            delete=True,
            resolution=page.resolution,
            dirty_time=page.dirty_time,
        )
        if page.text_layer is not None:
            bboxtree = Bboxtree(page.text_layer)
            bboxtree2 = Bboxtree(page.text_layer)
            page.text_layer = bboxtree.crop(*boxes[0]).json()
            new2.text_layer = bboxtree2.crop(*boxes[2]).json()

        # have to insert the extra page first, because after the replacing the
        # input page, it won't exist any more.
        request.data(
            {
                "type": "page",
                "row": self.add_page(new2, insert_after=page.id),
                "insert-after": page.id,
            }
        )
        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id)),
                "replace": page.id,
            }
        )

    def tesseract(self, **kwargs: object) -> uuid.UUID:
        """Run tesseract."""
        callbacks = _note_callbacks(kwargs)
        return self.send("tesseract", kwargs, **callbacks)

    def do_tesseract(self, request: Request) -> None:
        """Run tesseract in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        if options["language"] is None:
            raise ValueError(_("No tesseract language specified"))
        self.check_cancelled()

        path, tessdata_error = resolve_tessdata_dir(options.get("tessdata_dir", ""))
        if tessdata_error is not None:
            request.error(tessdata_error)
            return
        path = cast("str", path)
        variables = resolve_file_variables(
            parse_variables(cast("str | None", options.get("variables", "")))
        )
        engine_mode = _engine_mode(options.get("engine_mode"))
        logger.info(
            "OCR %s with tesseract lang=%s path=%s variables=%s psm=%s oem=%s",
            page.id,
            options["language"],
            path,
            variables,
            options.get("psm"),
            engine_mode_name(options.get("engine_mode")),
        )
        with tesserocr.PyTessBaseAPI(init=False) as api:
            try:
                api.InitFull(
                    path=path,
                    lang=options["language"],
                    variables=variables,
                    oem=engine_mode,
                )
            except RuntimeError as exc:
                raise RuntimeError(
                    _(
                        "Failed to initialise OCR with the %(mode)s engine mode: "
                        "%(error)s"
                    )
                    % {
                        "mode": engine_mode_name(options.get("engine_mode")),
                        "error": exc,
                    }
                ) from exc
            api.SetPageSegMode(_page_segmentation_mode(options.get("psm")))
            for name in variables:
                if api.GetVariableAsString(name) is None:
                    raise ValueError(
                        _("Unknown Tesseract option: %(variable)s") % {"variable": name}
                    )
            api.SetVariable("tessedit_create_hocr", "T")
            api.SetVariable("hocr_font_info", "T")
            image = page.image_object.convert("L")
            api.SetImageBytes(
                cast("str", cast("object", image.tobytes())),
                image.width,
                image.height,
                1,
                image.width,
            )
            api.Recognize()
            # GetHOCRText returns only the body fragment, so wrap it in a
            # full document for import_hocr to parse.
            hocr = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
    "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <title></title>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8"/>
 </head>
 <body>
{api.GetHOCRText(0)}
 </body>
</html>
"""

            logger.info(
                "OCR %s produced %s bytes of hOCR",
                page.id,
                len(hocr.encode("utf-8")),
            )
            page.import_hocr(hocr)
            page.ocr_flag = True
            page.ocr_time = dt.datetime.now(_LOCAL_TZ)
        self.check_cancelled()

        request.data(
            {
                "type": "page",
                "row": self.replace_page(page, cast("int", page.id), reuse_image=True),
                "replace": page.id,
            }
        )

    def auto_rotate(self, **kwargs: object) -> uuid.UUID:
        """Detect and correct the orientation of the given pages."""
        callbacks = _note_callbacks(kwargs)
        return self.send("auto_rotate", kwargs, **callbacks)

    def do_auto_rotate(self, request: Request) -> None:
        """Detect and correct page orientation in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page_ids = cast("list[int]", options["pages"])
        tessdata_dir = options.get("tessdata_dir", "")
        if not page_ids:
            request.data({"type": "auto-rotate-summary", "rotated": 0, "unchanged": 0})
            return
        if not osd_available(tessdata_dir):
            request.error(_("Auto-rotate requires the tesseract osd language data"))
            return

        rotated = 0
        unchanged = 0
        total = len(page_ids)
        try:
            with orientation_detector(tessdata_dir) as api:
                for i, page_id in enumerate(page_ids, start=1):
                    self.progress = (i - 1) / total
                    self.message = _(
                        "Checking the orientation of page %(current)i of %(total)i"
                    ) % {"current": i, "total": total}
                    self.check_cancelled()
                    page = self.get_page(id=page_id)
                    orientation = detect_orientation(
                        api, cast("Image.Image", page.image_object)
                    )
                    correction = orientation_correction(orientation)
                    if correction is None or correction == 0:
                        unchanged += 1
                        logger.info(
                            "Auto-rotate left page %s unchanged: %s",
                            page.id,
                            orientation,
                        )
                        continue
                    self._rotate_page(page, correction)
                    self.check_cancelled()
                    request.data(
                        {
                            "type": "page",
                            "row": self.replace_page(page, cast("int", page.id)),
                            "replace": page.id,
                        }
                    )
                    rotated += 1
        except CancelledError:
            raise
        except RuntimeError as exc:
            request.error(str(exc))
            return

        self.progress = 1.0
        logger.info(
            "Auto-rotate rotated %s and left %s page(s) unchanged",
            rotated,
            unchanged,
        )
        request.data(
            {"type": "auto-rotate-summary", "rotated": rotated, "unchanged": unchanged}
        )

    def unpaper(self, **kwargs: object) -> uuid.UUID:
        """Run unpaper."""
        callbacks = _note_callbacks(kwargs)
        return self.send("unpaper", kwargs, **callbacks)

    def _run_unpaper_cmd(self, request: Request) -> tuple[object, object | None]:
        options = cast("dict[str, Any]", request.args[0])
        # SIM115: cross-scope file handle used intentionally
        out = tempfile.NamedTemporaryFile(  # noqa: SIM115
            dir=options.get("dir"), suffix=".pnm"
        )
        out2 = None
        options["options"]["command"][-2] = out.name

        index = options["options"]["command"].index("--output-pages")
        if options["options"]["command"][index + 1] == "2":
            # SIM115: cross-scope file handle used intentionally
            out2 = tempfile.NamedTemporaryFile(  # noqa: SIM115
                dir=options.get("dir"), suffix=".pnm"
            )
            options["options"]["command"][-1] = out2.name
        else:
            del options["options"]["command"][-1]

        spo = exec_command_run(
            options["options"]["command"],
            options.get("pidfile"),
            check=True,
            capture_output=True,
            text=True,
        )
        logger.info(spo.stdout)
        if spo.stderr:
            logger.error(spo.stderr)
            request.data(spo.stderr)
            if not Path(out.name).stat().st_size:
                raise subprocess.CalledProcessError(
                    spo.returncode, options["options"]["command"]
                )

        self.check_cancelled()
        spo.stdout = re.sub(
            r"Processing[ ]sheet.*[.]pnm\n",
            r"",
            spo.stdout,
            count=1,
            flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        if spo.stdout:
            logger.warning(spo.stdout)
            request.data(spo.stdout)
            if not Path(out.name).stat().st_size:
                raise subprocess.CalledProcessError(
                    spo.returncode, options["options"]["command"]
                )

        if (
            options["options"]["command"][index + 1] == "2"
            and options["options"].get("direction") == "rtl"
        ):
            out, out2 = out2, out
        return out, out2

    def do_unpaper(self, request: Request) -> None:
        """Run unpaper in thread."""
        options = cast("dict[str, Any]", request.args[0])
        page = self.get_page(id=options["page"])
        try:
            image = page.image_object
            depth = page.get_depth()

            suffix = ".pbm"
            if depth > 1:
                suffix = ".pnm"

            # Temporary filename for new file
            with tempfile.NamedTemporaryFile(
                dir=options.get("dir"), suffix=suffix
            ) as infile:
                logger.debug(
                    "Writing %s -> %s for unpaper",
                    page.id,
                    infile.name,
                )
                image.save(infile.name)
                options["options"]["command"][-3] = infile.name
                out, out2 = self._run_unpaper_cmd(request)

                # unpaper doesn't change the resolution, so we can safely copy it
                new = Page(
                    filename=out.name,
                    dir=options.get("dir"),
                    delete=True,
                    format="Portable anymap",
                    resolution=page.resolution,
                    dirty_time=dt.datetime.now(_LOCAL_TZ),
                )

                # have to send the 2nd page 1st, as the page_id for the 1st will
                # cease to exist after replacing it
                if out2:
                    new2 = Page(
                        filename=out2.name,
                        dir=options.get("dir"),
                        delete=True,
                        format="Portable anymap",
                        resolution=page.resolution,
                        dirty_time=dt.datetime.now(_LOCAL_TZ),
                    )
                    request.data(
                        {
                            "type": "page",
                            "row": self.add_page(new2, insert_after=page.id),
                            "insert-after": page.id,
                        }
                    )
                request.data(
                    {
                        "type": "page",
                        "row": self.replace_page(new, cast("int", page.id)),
                        "replace": page.id,
                    }
                )

        except (OSError, PermissionError) as err:
            logger.exception("Error creating file in %s", options["dir"])
            request.error(f"Error creating file in {options['dir']}: {err}.")

    def import_page(self, **kwargs: object) -> uuid.UUID:
        """Import page from file or object."""
        callbacks = _note_callbacks(kwargs)
        return self.send("import_page", kwargs, **callbacks)

    def do_import_page(self, request: Request) -> None:
        """Import page from file or object."""
        kwargs = cast("dict[str, Any]", request.args[0])
        insert_after = kwargs.pop("insert_after", None)
        page = Page(**kwargs)
        xresolution, yresolution, units = page.get_resolution()
        row = self.add_page(page, insert_after=insert_after)
        page_id = row[2]
        logger.info(
            "Added page id %s at page %s with resolution %s,%s,%s",
            page_id,
            row[0],
            xresolution,
            yresolution,
            units,
        )
        data = {
            "type": "page",
            "row": row,
        }
        if insert_after is not None:
            data["insert-after"] = insert_after
        request.data(data)


def _calculate_crop_tuples(
    options: dict[str, object], image: Image.Image
) -> tuple[
    tuple[int, int, int, int],
    tuple[int, int, int, int],
    tuple[int, int, int, int],
]:
    position = int(cast("int", options["position"]))
    if options["direction"] == "v":
        width = position
        height = image.height
        right = width
        bottom = 0
        width2 = image.width - width
        height2 = height
    else:
        width = image.width
        height = position
        right = 0
        bottom = height
        width2 = width
        height2 = image.height - height

    return cast(
        "tuple[tuple[int, int, int, int], tuple[int, int, int, int], tuple[int, int, int, int]]",
        (
            (0, 0, width, height),
            (right, bottom, right + width2, bottom + height2),
            (right, bottom, width2, height2),
        ),
    )
