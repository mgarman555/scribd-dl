# scribd-dl

Mac terminal downloader for Scribd — PDFs, text documents, and audiobooks, saved directly to your Desktop.

## Setup (one time)

```bash
python3 scribd_dl.py
```

That's it. The script auto-installs its own dependencies on first run.

## Usage

Run the script and paste any Scribd URL when prompted:

```
=== Scribd Downloader for Mac ===

Enter the Scribd URL (or direct file URL): https://www.scribd.com/document/...
```

The file is saved to `~/Desktop`.

## Supported content

| Type | Output |
|------|--------|
| Text documents | `.txt` |
| Image-based documents | `.pdf` (pages combined) |
| Audiobooks (preview) | `.mp3` |
| Direct file links | original format |

> **Note:** Full audiobooks and premium books require a Scribd Premium account. Free content and previews download without login.

## Requirements

- Python 3.8+
- Internet connection
- Dependencies auto-installed: `requests`, `beautifulsoup4`, `img2pdf`, `lxml`

## Credits

Inspired by [Phoenix124/scribd-downloader](https://github.com/Phoenix124/scribd-downloader). Rewritten as a single-file Mac terminal tool.
