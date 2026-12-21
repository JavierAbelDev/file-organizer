"""Preview, file and restore regular files in a single trusted directory."""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT = {
    "Images": [".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"],
    "Documents": [".pdf", ".txt", ".docx", ".md", ".csv"],
    "Archives": [".tar.gz", ".zip", ".gz", ".7z"],
    "Audio": [".mp3", ".wav", ".flac"],
    "Video": [".mp4", ".webm", ".mov"],
}


def rules(config):
    if not isinstance(config, dict) or not config:
        raise ValueError("expected a non-empty JSON object")
    mapping = {}
    for folder, extensions in config.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,63}", folder) or folder.endswith(" "):
            raise ValueError("invalid folder name")
        if not isinstance(extensions, list) or not extensions:
            raise ValueError("each folder needs a list of extensions")
        for ext in extensions:
            if not isinstance(ext, str) or not re.fullmatch(r"(\.[a-zA-Z0-9_-]+)+", ext):
                raise ValueError("extensions must start with a dot")
            if ext.lower() in mapping:
                raise ValueError(f"ambiguous rule for {ext}")
            mapping[ext.lower()] = folder
    return sorted(mapping.items(), key=lambda item: -len(item[0]))


def regular(path):
    return stat.S_ISREG(path.lstat().st_mode) and not path.is_symlink()


def safe_directory(path):
    if path.is_symlink() or path.is_junction() or (path.exists() and not path.is_dir()):
        raise ValueError(f"unsafe destination folder: {path.name}")


def valid_part(part):
    return (isinstance(part, str) and bool(part) and not part.startswith(".")
            and not any(c in part for c in "/\\:\x00") and part.rstrip(". ") == part)


def plan(root, config, exclude=None):
    mapping = rules(config)
    taken = set()
    for path in sorted(root.iterdir(), key=lambda p: (p.name.casefold(), p.name)):
        if not valid_part(path.name) or path == exclude or not regular(path):
            continue
        for ext, folder in mapping:
            if path.name.lower().endswith(ext):
                directory = root / folder
                safe_directory(directory)
                target = directory / path.name
                suffix = path.name[-len(ext):]
                stem = path.name[:-len(ext)]
                number = 1
                while os.path.lexists(target) or str(target).casefold() in taken:
                    target = directory / f"{stem} ({number}){suffix}"
                    number += 1
                taken.add(str(target).casefold())
                yield path, target
                break


def digest(path):
    if not regular(path):
        raise ValueError(f"not a regular file: {path.name}")
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def move(source, target):
    # Windows rename rejects an existing target. POSIX rename can replace it.
    safe_directory(source.parent)
    safe_directory(target.parent)
    if not regular(source):
        raise ValueError("source changed")
    target.parent.mkdir(exist_ok=True)
    if os.name == "nt":
        source.rename(target)
    else:
        os.link(source, target)
        source.unlink()


def apply(root, pairs):
    run = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    log = root / f".organizer-{run}.jsonl"
    print(f"Journal: {log.name}")
    with log.open("x", encoding="utf-8") as stream:
        for source, target in pairs:
            # Write ahead so a stopped run can still be recovered.
            entry = [source.name, target.parent.name, target.name, digest(source)]
            stream.write(json.dumps(entry) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            move(source, target)
    return log


def read_journal(root, name):
    if not re.fullmatch(r"\.organizer-\d{8}-\d{6}-[a-f0-9]{8}\.jsonl", name):
        raise ValueError("supply only the journal filename")
    log = root / name
    if not regular(log):
        raise ValueError("unsafe journal")
    for line in reversed(log.read_text(encoding="utf-8").splitlines()):
        entry = json.loads(line)
        if not isinstance(entry, list) or len(entry) != 4:
            raise ValueError("invalid journal")
        for part in entry:
            if not valid_part(part):
                raise ValueError("unsafe journal record")
        original, folder, current, checksum = entry
        safe_directory(root / folder)
        yield root / folder / current, root / original, checksum


def undo(root, name, execute):
    errors = 0
    for source, target, checksum in list(read_journal(root, name)):
        try:
            if not os.path.lexists(source) and os.path.lexists(target) and digest(target) == checksum:
                print(f"Already in place: {target.name}")
                continue
            if os.path.lexists(target) or digest(source) != checksum:
                raise ValueError("occupied original name or changed content")
            print(f"{source.relative_to(root)} -> {target.name}")
            if execute:
                move(source, target)
        except (ValueError, OSError) as exc:
            print(f"Skipped {source.name}: {exc}", file=sys.stderr)
            errors += 1
    return int(bool(errors))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--config", type=Path, help="JSON file with custom rules")
    options.add_argument("--undo", metavar="JOURNAL", help="restore from a journal filename")
    parser.add_argument("--apply", action="store_true", help="perform the displayed operations")
    args = parser.parse_args(argv)
    try:
        root = args.directory.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("expected a directory")
        if not args.apply:
            print("Preview only. Add --apply to make changes.")
        if args.undo is not None:
            return undo(root, args.undo, args.apply)
        config = args.config.resolve() if args.config else None
        data = json.loads(config.read_text(encoding="utf-8-sig")) if config else DEFAULT
        pairs = list(plan(root, data, config))
        for source, target in pairs:
            print(f"{source.name} -> {target.relative_to(root)}")
        print(f"{len(pairs)} file(s)")
        if args.apply and pairs:
            apply(root, pairs)
        return 0
    except (ValueError, OSError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
