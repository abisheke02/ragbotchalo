"""
Folder watcher - monitors school document folders for changes.
Uses watchdog for real-time events + periodic full scan as backup.

Handles:
  - New file → ingest
  - Modified file → re-ingest
  - Deleted file → remove chunks
  - Renamed file → delete old + ingest new
"""
import time
import hashlib
import logging
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileModifiedEvent, FileDeletedEvent, FileMovedEvent

from app.config import SCHOOLS, SCAN_INTERVAL, ERP_SYNC_INTERVAL_MINUTES
from app.ingest import ingest_file, delete_file_chunks, compute_file_hash
from app.erp_client import is_erp_enabled
from app.erp_sync import sync_circulars, sync_homework
from app import db

logging.basicConfig(level=logging.INFO, format="%(asctime)s [WATCHER] %(message)s")
logger = logging.getLogger(__name__)

# Supported file extensions
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".txt", ".md"}


def is_supported_file(path: Path) -> bool:
    """Check if file is a supported document type."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS and not path.name.startswith(".")


def get_school_id_for_path(filepath: Path) -> str | None:
    """Determine which school a file belongs to based on its folder."""
    filepath_str = str(filepath.resolve())
    for school_id, school_cfg in SCHOOLS.items():
        docs_folder = str(Path(school_cfg["docs_folder"]).resolve())
        if filepath_str.startswith(docs_folder):
            return school_id
    return None


class DocEventHandler(FileSystemEventHandler):
    """Handle filesystem events for document folders."""

    def __init__(self):
        self.conn = db.get_db()

    def on_created(self, event):
        if event.is_directory:
            return
        path = Path(event.src_path)
        if not is_supported_file(path):
            return
        school_id = get_school_id_for_path(path)
        if not school_id:
            return
        logger.info(f"New file detected: {path.name} (school: {school_id})")
        try:
            chunks = ingest_file(path, school_id, self.conn)
            logger.info(f"  → Ingested {chunks} chunks from {path.name}")
        except Exception as e:
            logger.error(f"  → Failed to ingest {path.name}: {e}")

    def on_modified(self, event):
        if event.is_directory:
            return
        path = Path(event.src_path)
        if not is_supported_file(path):
            return
        school_id = get_school_id_for_path(path)
        if not school_id:
            return
        logger.info(f"File modified: {path.name} (school: {school_id})")
        try:
            chunks = ingest_file(path, school_id, self.conn)
            if chunks > 0:
                logger.info(f"  → Re-ingested {chunks} chunks from {path.name}")
        except Exception as e:
            logger.error(f"  → Failed to re-ingest {path.name}: {e}")

    def on_deleted(self, event):
        if event.is_directory:
            return
        path = Path(event.src_path)
        if not is_supported_file(path):
            return
        school_id = get_school_id_for_path(path)
        if not school_id:
            return
        logger.info(f"File deleted: {path.name} (school: {school_id})")
        try:
            delete_file_chunks(path.name, school_id, self.conn)
            logger.info(f"  → Removed chunks for {path.name}")
        except Exception as e:
            logger.error(f"  → Failed to remove chunks for {path.name}: {e}")

    def on_moved(self, event):
        if event.is_directory:
            return
        # Treat as delete old + create new
        old_path = Path(event.src_path)
        new_path = Path(event.dest_path)

        school_id = get_school_id_for_path(old_path) or get_school_id_for_path(new_path)
        if not school_id:
            return

        # Delete old
        if is_supported_file(old_path):
            logger.info(f"File moved from: {old_path.name}")
            delete_file_chunks(old_path.name, school_id, self.conn)

        # Ingest new
        if is_supported_file(new_path):
            logger.info(f"File moved to: {new_path.name}")
            try:
                chunks = ingest_file(new_path, school_id, self.conn)
                logger.info(f"  → Ingested {chunks} chunks from {new_path.name}")
            except Exception as e:
                logger.error(f"  → Failed to ingest {new_path.name}: {e}")


def full_scan(school_id: str, docs_folder: str, force: bool = False):
    """
    Full scan of a school's docs folder.
    Catches anything watchdog might miss (e.g., files added while service was down).
    """
    conn = db.get_db()
    folder = Path(docs_folder)

    if not folder.exists():
        logger.warning(f"Docs folder does not exist: {docs_folder} (school: {school_id})")
        return

    # Get currently tracked files
    tracked = db.get_all_tracked_files(conn, school_id)

    # Scan disk
    on_disk = {}
    for filepath in folder.rglob("*"):
        if filepath.is_file() and is_supported_file(filepath):
            file_hash = compute_file_hash(filepath.read_bytes())
            on_disk[filepath.name] = {"hash": file_hash, "path": filepath}

    # Ingest new or modified files
    for filename, info in on_disk.items():
        if force or filename not in tracked or tracked[filename] != info["hash"]:
            logger.info(f"[SCAN] Ingesting: {filename} (school: {school_id})")
            try:
                chunks = ingest_file(info["path"], school_id, conn, force=force)
                logger.info(f"  → {chunks} chunks created")
            except Exception as e:
                logger.error(f"  → Failed: {e}")

    # Remove files no longer on disk
    for filename in tracked:
        if filename not in on_disk:
            logger.info(f"[SCAN] Removing deleted file: {filename} (school: {school_id})")
            delete_file_chunks(filename, school_id, conn)


def start_watcher():
    """Start watching all school document folders."""
    observer = Observer()
    handler = DocEventHandler()

    watched_paths = []
    for school_id, school_cfg in SCHOOLS.items():
        docs_folder = school_cfg["docs_folder"]
        folder_path = Path(docs_folder)

        if not folder_path.exists():
            logger.warning(f"Creating docs folder: {docs_folder} (school: {school_id})")
            folder_path.mkdir(parents=True, exist_ok=True)

        observer.schedule(handler, str(folder_path), recursive=True)
        watched_paths.append(f"  {school_id}: {docs_folder}")
        logger.info(f"Watching: {docs_folder} (school: {school_id})")

    observer.start()
    logger.info("Folder watcher started. Watching:")
    for p in watched_paths:
        logger.info(p)

    # Initial full scan
    logger.info("Running initial full scan...")
    for school_id, school_cfg in SCHOOLS.items():
        full_scan(school_id, school_cfg["docs_folder"])
    logger.info("Initial scan complete.")

    # Periodic full scan (backup for missed events)
    last_erp_sync = 0.0
    erp_sync_interval_seconds = ERP_SYNC_INTERVAL_MINUTES * 60
    try:
        while True:
            time.sleep(SCAN_INTERVAL)
            logger.info("Running periodic full scan...")
            for school_id, school_cfg in SCHOOLS.items():
                full_scan(school_id, school_cfg["docs_folder"])
            # Pull circulars/homework from ERP on its own cadence (no-op when erp.base_url is unset)
            if is_erp_enabled() and time.time() - last_erp_sync >= erp_sync_interval_seconds:
                logger.info("Running ERP circular/homework sync...")
                for school_id in SCHOOLS:
                    try:
                        n_circ = sync_circulars(school_id)
                        n_hw = sync_homework(school_id)
                        if n_circ or n_hw:
                            logger.info(f"  → {school_id}: {n_circ} circulars, {n_hw} homework indexed")
                    except Exception as e:
                        logger.error(f"  → ERP sync failed for {school_id}: {e}")
                last_erp_sync = time.time()
            # Also cleanup old sessions
            conn = db.get_db()
            db.cleanup_old_sessions(conn)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


if __name__ == "__main__":
    start_watcher()
