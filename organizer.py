import sys
import json
import shutil
import hashlib
import logging
import argparse
from pathlib import Path
from datetime import datetime

CONFIG_FILE = Path("config.json")
MANIFEST_NAME = ".suitcase_manifest.json"
LOG_FILENAME = "organizer.log"
DUPLICATES_FOLDER = "Duplicates"

DEFAULT_CONFIG = {
    "theme": "dark",
    "default_directory": "",
    "categories": {
        "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp"],
        "PDFs": [".pdf"],
        "Documents": [".docx", ".doc", ".txt", ".md", ".pptx", ".ppt", ".xlsx", ".xls", ".csv"],
        "Code": [".py", ".c", ".cpp", ".h", ".json", ".xml", ".html", ".css", ".js"],
        "Archives": [".zip", ".tar", ".gz", ".7z", ".rar"],
        "Audio_Video": [".mp3", ".wav", ".mp4", ".mkv", ".avi", ".mov"]
    }
}


def load_config() -> dict:
    """Loads configuration from config.json or initializes defaults if not found."""
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return DEFAULT_CONFIG


def save_config(config_data: dict) -> None:
    """Saves updated settings or categories back to config.json."""
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=2)


def setup_logger(log_dir: Path) -> logging.Logger:
    """Configures a dedicated file logger for the target directory."""
    logger = logging.getLogger("Suitcase")
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        log_path = log_dir / LOG_FILENAME
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def calculate_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    """Calculates SHA-256 hash reading the file in 64 KB binary chunks."""
    sha = hashlib.sha256()
    try:
        with open(file_path, "rb") as f:
            while chunk := f.read(chunk_size):
                sha.update(chunk)
        return sha.hexdigest()
    except Exception:
        return ""


def get_destination_category(file_path: Path, categories: dict) -> str:
    ext = file_path.suffix.lower()
    for category, extensions in categories.items():
        if ext in extensions:
            return category
    return "Others"


def get_unique_destination_path(target_dir: Path, filename: str, logger: logging.Logger) -> Path:
    dest = target_dir / filename
    if not dest.exists():
        return dest

    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = target_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            logger.warning(f"File collision: '{filename}' will be saved as '{candidate.name}'")
            return candidate
        counter += 1


def plan_moves(target_dir: Path, logger: logging.Logger, categories: dict) -> tuple[list[tuple[Path, Path]], list[tuple[Path, Path]]]:
    """Scans directory, checks SHA-256 duplicates, and plans destination paths."""
    normal_moves = []
    duplicate_moves = []
    seen_hashes = {}

    ignored_names = {"organizer.py", MANIFEST_NAME, LOG_FILENAME, "config.json", "toolbox.py", "gui.py", "reader.py"}

    for entry in target_dir.iterdir():
        if entry.is_file() and entry.name not in ignored_names:
            file_hash = calculate_sha256(entry)

            if file_hash and file_hash in seen_hashes:
                original = seen_hashes[file_hash]
                logger.info(f"Duplicate detected: '{entry.name}' is identical to '{original.name}'")
                dest_folder = target_dir / DUPLICATES_FOLDER
                dest_path = get_unique_destination_path(dest_folder, entry.name, logger)
                duplicate_moves.append((entry, dest_path))
            else:
                if file_hash:
                    seen_hashes[file_hash] = entry
                category = get_destination_category(entry, categories)
                dest_folder = target_dir / category
                dest_path = get_unique_destination_path(dest_folder, entry.name, logger)
                normal_moves.append((entry, dest_path))

    return normal_moves, duplicate_moves


def save_manifest(target_dir: Path, moves: list[tuple[Path, Path]]) -> None:
    manifest_path = target_dir / MANIFEST_NAME
    data = {
        "timestamp": datetime.now().isoformat(),
        "moves": [{"original": str(src), "current": str(dst)} for src, dst in moves]
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def organize(target_dir: Path, dry_run_only: bool = False, auto_confirm: bool = False) -> None:
    config = load_config()
    categories = config.get("categories", DEFAULT_CONFIG["categories"])

    logger = setup_logger(target_dir)
    logger.info(f"--- Starting organize session on: {target_dir} ---")

    normal_moves, duplicate_moves = plan_moves(target_dir, logger, categories)
    all_moves = normal_moves + duplicate_moves

    if not all_moves:
        print("No loose files found to organize.")
        logger.info("Scan completed: No loose files found.")
        return

    print("\n--- Move Preview (Dry Run) ---")
    if normal_moves:
        print(f"Categorized Files ({len(normal_moves)}):")
        for src, dst in normal_moves:
            print(f"  {src.name:<30} -> {dst.parent.name}/{dst.name}")

    if duplicate_moves:
        print(f"\nExact Duplicates Flagged ({len(duplicate_moves)}):")
        for src, dst in duplicate_moves:
            print(f"  [DUP] {src.name:<24} -> {DUPLICATES_FOLDER}/{dst.name}")

    print(f"\nTotal operations planned: {len(all_moves)}\n")

    if dry_run_only:
        print("[Dry-run mode] No files were moved.")
        logger.info("Dry-run preview completed. Exiting without changes.")
        return

    if not auto_confirm:
        confirm = input("Execute these moves? (yes/no): ").strip().lower()
        if confirm not in ("y", "yes"):
            print("Operation cancelled. No files were moved.")
            logger.info("Organize operation cancelled by user.")
            return

    successful_moves = []
    for src, dst in all_moves:
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(src), str(dst))
            successful_moves.append((src, dst))
            logger.info(f"Moved: '{src.name}' -> '{dst.relative_to(target_dir)}'")
        except Exception as e:
            error_msg = f"Failed to move '{src.name}': {e}"
            print(error_msg)
            logger.error(error_msg)

    if successful_moves:
        save_manifest(target_dir, successful_moves)
        print(f"\nDone. Successfully organized {len(successful_moves)}/{len(all_moves)} files.")
        print(f"Manifest written to: {target_dir / MANIFEST_NAME}")
        logger.info(f"Organize session complete. Moved {len(successful_moves)}/{len(all_moves)} files.")


def undo(target_dir: Path, auto_confirm: bool = False) -> None:
    logger = setup_logger(target_dir)
    logger.info(f"--- Starting undo session on: {target_dir} ---")

    manifest_path = target_dir / MANIFEST_NAME
    if not manifest_path.exists():
        msg = f"Error: No undo manifest ({MANIFEST_NAME}) found in {target_dir}."
        print(msg)
        logger.warning(msg)
        return

    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    moves = data.get("moves", [])
    if not moves:
        print("Manifest is empty; nothing to undo.")
        logger.info("Manifest was empty; nothing to undo.")
        return

    print(f"\n--- Undo Preview ---")
    print(f"Restoring {len(moves)} files back to base folder: {target_dir}")
    for item in moves:
        print(f"  {Path(item['current']).name:<30} -> Root folder")

    if not auto_confirm:
        confirm = input("\nProceed with undo? (yes/no): ").strip().lower()
        if confirm not in ("y", "yes"):
            print("Undo cancelled.")
            logger.info("Undo operation cancelled by user.")
            return

    reverted_count = 0
    folders_to_check = set()

    for item in moves:
        src = Path(item["current"])
        dst = Path(item["original"])
        if src.exists():
            try:
                shutil.move(str(src), str(dst))
                reverted_count += 1
                folders_to_check.add(src.parent)
                logger.info(f"Reverted: '{src.name}' -> '{dst.name}'")
            except Exception as e:
                error_msg = f"Failed to revert '{src.name}': {e}"
                print(error_msg)
                logger.error(error_msg)
        else:
            skip_msg = f"Skipping '{src.name}': file not found at {src}"
            print(skip_msg)
            logger.warning(skip_msg)

    for folder in folders_to_check:
        try:
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()
                logger.info(f"Removed empty directory: '{folder.name}'")
        except OSError as e:
            logger.warning(f"Could not remove directory '{folder.name}': {e}")

    manifest_path.unlink()
    print(f"\nUndo complete. Restored {reverted_count}/{len(moves)} files.")
    logger.info(f"Undo session complete. Restored {reverted_count}/{len(moves)} files.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="suitcase",
        description="Suitcase: Safe, hash-aware, manifest-backed file organization utility."
    )
    parser.add_argument("target", nargs="?", default=None, help="Directory path to organize or undo.")
    parser.add_argument("-u", "--undo", action="store_true", help="Reverses previous organization run.")
    parser.add_argument("-d", "--dry-run", action="store_true", help="Simulate without moving files.")
    parser.add_argument("-y", "--yes", action="store_true", help="Auto-confirm without interactive prompt.")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    target_str = args.target
    if not target_str:
        target_str = input("Enter path to directory: ").strip().strip('"')

    target_path = Path(target_str)
    if not target_path.is_dir():
        print(f"Error: '{target_str}' is not a valid directory.")
        sys.exit(1)

    if args.undo:
        undo(target_path, auto_confirm=args.yes)
    else:
        organize(target_path, dry_run_only=args.dry_run, auto_confirm=args.yes)


if __name__ == "__main__":
    main()