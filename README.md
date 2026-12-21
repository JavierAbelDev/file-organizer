# File Organizer

Preview a folder cleanup, apply the moves and use the generated journal to restore unchanged files. Only regular files directly inside the selected directory are considered.

## Try it in a scratch folder

Use Python 3.12 or newer. Download the repository and open a terminal in it. The standard library is enough. This example creates a temporary folder with two sample files and prints its path.

```sh
python -c "import tempfile, pathlib; p=pathlib.Path(tempfile.mkdtemp()); (p/'sales.csv').touch(); (p/'chart.PNG').touch(); print(p)"
```

Replace `SCRATCH` below with that path. Run the preview first.

```sh
python organize.py "SCRATCH" --config rules.json
```

```text
Preview only. Add --apply to make changes.
chart.PNG -> Screenshots/chart.PNG
sales.csv -> Reports/sales.csv
2 file(s)
```

Path separators depend on your system. When the plan looks right, run the same command with `--apply`.

```sh
python organize.py "SCRATCH" --config rules.json --apply
```

## Undo a run

Copy the journal **filename** printed by the apply step in place of `JOURNAL`. Keep it inside the original directory.

```sh
python organize.py "SCRATCH" --undo JOURNAL
python organize.py "SCRATCH" --undo JOURNAL --apply
```

The first command previews the restore. The second replays entries in reverse order. Files with changed contents or occupied original paths are skipped. Empty folders and the journal remain for inspection.

## Rules

Without a config, the built-in groups cover images, documents, archives, audio and video. A custom JSON object replaces them. For example, the included `rules.json` uses these groups.

```json
{
  "Reports": [".csv", ".tsv", ".json"],
  "Screenshots": [".png", ".webp"],
  "Backups": [".tar.gz", ".zip"]
}
```

Matching ignores case and uses the longest suffix. Duplicate rules are rejected. A conflict creates a numbered name such as `chart (1).PNG`. Dotfiles, nested directories, symlinks, the active configuration and unrecognized extensions are skipped.

## Safety and limitations

Use a trusted local folder with no concurrent writers. Keep a backup of important files. A preview is recalculated at apply time.

Each JSON Lines journal entry stores the original name, destination folder, final name and SHA-256 digest before a move. Treat journals as private. A stopped batch can leave partial results. Inspect the folder and preview undo before retrying. On POSIX, moving requires hard links on the same filesystem. On Windows, a rename fails if the destination already exists.

## Tests

```sh
python -m unittest -v
```

Tests work exclusively in temporary directories. The CLI exits with `0` on success, `1` for skipped restores and `2` for a stopped run or invalid arguments.
