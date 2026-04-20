#!/usr/bin/env python3
"""
scribd-dl — Mac terminal Scribd downloader
Downloads PDFs, text docs, audiobooks from Scribd to your Desktop.
"""

import subprocess
import sys
import os

DESKTOP = os.path.expanduser("~/Desktop")
REQUIRED = ["requests", "beautifulsoup4", "img2pdf", "lxml"]

def ensure_deps():
    import importlib
    missing = []
    check = {"requests": "requests", "beautifulsoup4": "bs4", "img2pdf": "img2pdf", "lxml": "lxml"}
    for pkg, mod in check.items():
        try:
            importlib.import_module(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"Installing missing packages: {', '.join(missing)}")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet"] + missing)

ensure_deps()

import re
import json
import shutil
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/123.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
})


# ── Helpers ──────────────────────────────────────────────────────────────────

def sanitize(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()

def dest(filename):
    return os.path.join(DESKTOP, filename)

def stream_download(url, filepath, label=""):
    print(f"  Downloading {label or os.path.basename(filepath)} …")
    r = SESSION.get(url, stream=True, timeout=60)
    r.raise_for_status()
    with open(filepath, "wb") as f:
        shutil.copyfileobj(r.raw, f)
    print(f"  Saved → {filepath}")
    return filepath


# ── Content-type detection ────────────────────────────────────────────────────

def detect_type(url, soup):
    if "/audiobook/" in url:
        return "audiobook"
    if soup.find(class_="book_preview_module"):
        return "book"
    # Check for image-based document
    if soup.find("img", class_="absimg") or soup.find("img", {"class": re.compile(r"absimg")}):
        return "image_doc"
    return "text_doc"


# ── Text document ─────────────────────────────────────────────────────────────

def _parse_jsonp(text):
    """Strip JSONP callback wrapper and return parsed JSON."""
    m = re.search(r'\w+\((.+)\)\s*;?\s*$', text, re.DOTALL)
    return json.loads(m.group(1)) if m else json.loads(text)

def download_text_doc(url, soup, title):
    print("Detected: text document")
    # Find JSONP page URLs
    jsonp_urls = []
    for tag in soup.find_all("div", {"data-page": True}):
        src = tag.get("data-src") or tag.get("src")
        if src:
            jsonp_urls.append(src)

    # Fallback: look in script tags / JSON blobs
    if not jsonp_urls:
        for script in soup.find_all("script"):
            if script.string and "jsonp_url" in script.string:
                urls = re.findall(r'"jsonp_url"\s*:\s*"([^"]+)"', script.string)
                jsonp_urls.extend(urls)

    if not jsonp_urls:
        # Last resort — look for absimg images
        return download_image_doc(url, soup, title)

    text_chunks = []
    for i, jurl in enumerate(jsonp_urls, 1):
        print(f"  Fetching page {i}/{len(jsonp_urls)} …", end="\r")
        try:
            r = SESSION.get(jurl, timeout=30)
            data = _parse_jsonp(r.text)
            for block in data.get("words", []) if isinstance(data, dict) else []:
                if isinstance(block, dict):
                    text_chunks.append(block.get("text", ""))
        except Exception:
            pass

    out_path = dest(f"{title}.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(text_chunks))
    print(f"\n  Saved → {out_path}")


# ── Image document → PDF ──────────────────────────────────────────────────────

def download_image_doc(url, soup, title):
    print("Detected: image document (will combine into PDF)")
    import img2pdf
    import tempfile

    img_urls = []
    for tag in soup.find_all("img"):
        cls = " ".join(tag.get("class", []))
        src = tag.get("src") or tag.get("data-src") or ""
        if "absimg" in cls or "/images/" in src:
            if src and src.startswith("http"):
                img_urls.append(src)

    # Fallback: parse JSONP URLs and convert to image URLs
    if not img_urls:
        for tag in soup.find_all("div", {"data-page": True}):
            src = tag.get("data-src") or ""
            if src:
                img_url = src.replace("/pages/", "/images/").split("?")[0]
                img_urls.append(img_url)

    if not img_urls:
        print("  Could not find page images. The document may require a Scribd account.")
        return

    tmp_dir = tempfile.mkdtemp()
    img_files = []
    for i, iurl in enumerate(img_urls, 1):
        print(f"  Downloading page {i}/{len(img_urls)} …", end="\r")
        try:
            r = SESSION.get(iurl, timeout=30)
            r.raise_for_status()
            ext = "jpg" if "jpeg" in r.headers.get("content-type", "") else "png"
            p = os.path.join(tmp_dir, f"page_{i:04d}.{ext}")
            with open(p, "wb") as f:
                f.write(r.content)
            img_files.append(p)
        except Exception:
            pass

    if not img_files:
        print("\n  No images downloaded.")
        return

    out_path = dest(f"{title}.pdf")
    with open(out_path, "wb") as f:
        f.write(img2pdf.convert(img_files))
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"\n  Saved → {out_path}")


# ── Audiobook ─────────────────────────────────────────────────────────────────

def download_audiobook(url, soup, title):
    print("Detected: audiobook")

    # Try to find playlist data in page JSON
    playlist_url = None
    for script in soup.find_all("script"):
        s = script.string or ""
        if "playlist" in s.lower() and "mp3" in s.lower():
            urls = re.findall(r'https?://[^\s"\']+\.mp3[^\s"\']*', s)
            if urls:
                out = dest(f"{title}.mp3")
                stream_download(urls[0], out, title)
                return

    # Try Scribd API for audiobook tracks
    doc_id_match = re.search(r'/(\d+)/', url)
    if doc_id_match:
        doc_id = doc_id_match.group(1)
        api = f"https://www.scribd.com/audiobooks/{doc_id}/listen"
        try:
            r = SESSION.get(api, timeout=15)
            data = r.json()
            tracks = data.get("payload", {}).get("book", {}).get("tracks", [])
            for i, track in enumerate(tracks, 1):
                track_url = track.get("url") or track.get("mp3")
                if track_url:
                    fname = f"{title}_track{i:02d}.mp3"
                    stream_download(track_url, dest(fname), fname)
            return
        except Exception:
            pass

    print("  Could not extract audio. Full audiobooks require a Scribd Premium account.")


# ── Book (ebook) ──────────────────────────────────────────────────────────────

def download_book(url, soup, title):
    print("Detected: ebook (downloading available preview)")
    # Books require auth — download what's available as images
    download_image_doc(url, soup, title)


# ── Direct file link ──────────────────────────────────────────────────────────

def download_direct(url, title):
    """For direct media file URLs (mp3, mp4, pdf, etc.)."""
    ext = url.split("?")[0].rsplit(".", 1)[-1].lower()
    allowed = {"mp3", "mp4", "pdf", "m4a", "m4b", "epub", "zip"}
    if ext not in allowed:
        ext = "bin"
    out = dest(f"{title}.{ext}")
    stream_download(url, out, title)


# ── Main ──────────────────────────────────────────────────────────────────────

def run():
    print("\n=== Scribd Downloader for Mac ===")
    print("Downloads files to your Desktop.\n")

    url = input("Enter the Scribd URL (or direct file URL): ").strip()
    if not url:
        print("No URL entered. Exiting.")
        return

    # Direct media file?
    lowurl = url.lower().split("?")[0]
    if any(lowurl.endswith(f".{e}") for e in ["mp3","mp4","m4a","pdf","epub"]):
        title = sanitize(os.path.basename(lowurl).rsplit(".", 1)[0]) or "download"
        download_direct(url, title)
        return

    print(f"\nFetching page: {url}")
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"Error fetching page: {e}")
        return

    soup = BeautifulSoup(r.text, "lxml")

    # Get title
    title_tag = soup.find("title") or soup.find("h1")
    raw_title = title_tag.get_text(strip=True) if title_tag else "scribd_download"
    raw_title = raw_title.replace(" | Scribd", "").replace("- Scribd", "").strip()
    title = sanitize(raw_title) or "scribd_download"
    print(f"Title: {title}")

    content_type = detect_type(url, soup)
    if content_type == "audiobook":
        download_audiobook(url, soup, title)
    elif content_type == "book":
        download_book(url, soup, title)
    elif content_type == "image_doc":
        download_image_doc(url, soup, title)
    else:
        download_text_doc(url, soup, title)

    print("\nDone! Check your Desktop.")


if __name__ == "__main__":
    run()
