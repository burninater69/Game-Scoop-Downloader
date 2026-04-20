#!/usr/bin/env python3
"""
Game Scoop! Podcast Downloader
Windows 11 app to find, download, and convert Game Scoop! episodes for iPhone.

Setup:
  1. python -m pip install requests beautifulsoup4 lxml
  2. Download ffmpeg from https://www.gyan.dev/ffmpeg/builds/
     (ffmpeg-release-essentials.zip) — extract and either add to PATH
     or paste the full path to ffmpeg.exe in the FFmpeg Path field.
  3. python game_scoop_downloader.py
"""

__version__ = "1.0.0"

import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox
import threading
import os
import re
import time
import json
import subprocess
import queue
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

try:
    import requests
    from bs4 import BeautifulSoup
    import mutagen.mp4
    import mutagen.id3
except ImportError:
    import sys, subprocess as sp
    sp.run([sys.executable, "-m", "pip", "install",
            "requests", "beautifulsoup4", "lxml", "mutagen"], check=True)
    import requests
    from bs4 import BeautifulSoup
    import mutagen.mp4
    import mutagen.id3


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

AUDIO_EXTS = (".mp3", ".m4a", ".ogg", ".aac", ".wav", ".opus")


# ─────────────────────────────────────────────────────────────────────────────
# Data container
# ─────────────────────────────────────────────────────────────────────────────

class EpisodeInfo:
    def __init__(self, num):
        self.num = num
        self.article_url = None
        self.download_url = None
        self.title = None
        self.date_str = None
        self.description = None


# ─────────────────────────────────────────────────────────────────────────────
# Main application
# ─────────────────────────────────────────────────────────────────────────────

class GameScoopDownloader:

    def __init__(self):
        self.root = tk.Tk()
        self.root.title(f"Game Scoop! Podcast Downloader v{__version__}")
        self.root.geometry("900x680")
        self.root.minsize(700, 560)

        self.session = requests.Session()
        self.session.headers.update(HEADERS)

        self.is_running = False
        self.log_queue = queue.Queue()

        self.cache_file = Path.home() / ".game_scoop_cache.json"
        self.url_cache: dict = self._load_cache()

        self._build_ui()
        self._auto_detect_ffmpeg()
        self._check_ffmpeg_async()
        self._poll_log()
        self._log(f"Game Scoop! Podcast Downloader v{__version__} started.")

    # ── Cache ─────────────────────────────────────────────────────────────────

    def _load_cache(self):
        try:
            if self.cache_file.exists():
                return json.loads(self.cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def _save_cache(self):
        try:
            self.cache_file.write_text(
                json.dumps(self.url_cache, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        pad = ttk.Frame(root, padding=12)
        pad.grid(sticky="nsew")
        pad.columnconfigure(0, weight=1)
        pad.rowconfigure(5, weight=1)

        # Title
        ttk.Label(
            pad, text=f"Game Scoop! Podcast Downloader  v{__version__}",
            font=("Segoe UI", 15, "bold")
        ).grid(row=0, column=0, pady=(0, 10))

        # ── Settings ──
        sf = ttk.LabelFrame(pad, text="Settings", padding=10)
        sf.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        sf.columnconfigure(1, weight=1)

        # Episode range
        ttk.Label(sf, text="Episode Range:").grid(row=0, column=0, sticky="w", pady=4)
        rng = ttk.Frame(sf)
        rng.grid(row=0, column=1, sticky="w", pady=4)
        ttk.Label(rng, text="From:").pack(side="left")
        self.start_ep = tk.IntVar(value=1)
        ttk.Spinbox(rng, from_=1, to=9999, textvariable=self.start_ep,
                    width=7).pack(side="left", padx=(4, 14))
        ttk.Label(rng, text="To:").pack(side="left")
        self.end_ep = tk.IntVar(value=10)
        ttk.Spinbox(rng, from_=1, to=9999, textvariable=self.end_ep,
                    width=7).pack(side="left", padx=(4, 0))

        # Output directory
        ttk.Label(sf, text="Output Directory:").grid(row=1, column=0, sticky="w", pady=4)
        od = ttk.Frame(sf)
        od.grid(row=1, column=1, sticky="ew", pady=4)
        od.columnconfigure(0, weight=1)
        self.output_dir = tk.StringVar(
            value=str(Path.home() / "Downloads" / "GameScoop")
        )
        ttk.Entry(od, textvariable=self.output_dir).grid(
            row=0, column=0, sticky="ew", padx=(0, 6)
        )
        ttk.Button(od, text="Browse…", command=self._browse_dir).grid(row=0, column=1)

        # FFmpeg path
        ttk.Label(sf, text="FFmpeg Path:").grid(row=2, column=0, sticky="w", pady=4)
        ff = ttk.Frame(sf)
        ff.grid(row=2, column=1, sticky="ew", pady=4)
        ff.columnconfigure(0, weight=1)
        self.ffmpeg_path = tk.StringVar(value="ffmpeg")
        ttk.Entry(ff, textvariable=self.ffmpeg_path).grid(
            row=0, column=0, sticky="ew", padx=(0, 6)
        )
        ttk.Button(ff, text="Browse…", command=self._browse_ffmpeg).grid(row=0, column=1)

        # Format
        ttk.Label(sf, text="Output Format:").grid(row=3, column=0, sticky="w", pady=4)
        fmf = ttk.Frame(sf)
        fmf.grid(row=3, column=1, sticky="w", pady=4)
        self.output_format = tk.StringVar(value="mp3")
        ttk.Radiobutton(fmf, text="M4A / AAC — recommended for iPhone",
                        variable=self.output_format, value="m4a").pack(side="left", padx=(0, 16))
        ttk.Radiobutton(fmf, text="MP3",
                        variable=self.output_format, value="mp3").pack(side="left")

        # Skip existing
        self.skip_existing = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            sf, text="Skip episodes that are already downloaded",
            variable=self.skip_existing
        ).grid(row=4, column=1, sticky="w", pady=4)

        # ── Buttons ──
        bf = ttk.Frame(pad)
        bf.grid(row=2, column=0, pady=6)
        self.start_btn = ttk.Button(bf, text="▶  Start Download",
                                    width=20, command=self._start)
        self.start_btn.pack(side="left", padx=4)
        self.stop_btn = ttk.Button(bf, text="■  Stop",
                                   width=10, command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        ttk.Button(bf, text="Retag Existing",
                   command=self._retag_existing).pack(side="left", padx=4)
        ttk.Button(bf, text="Clear URL Cache",
                   command=self._clear_cache).pack(side="left", padx=4)
        ttk.Button(bf, text="Open Folder",
                   command=self._open_folder).pack(side="left", padx=4)

        # ── Progress ──
        pf = ttk.Frame(pad)
        pf.grid(row=3, column=0, sticky="ew", pady=(4, 2))
        pf.columnconfigure(0, weight=1)
        self.progress_var = tk.DoubleVar()
        ttk.Progressbar(pf, variable=self.progress_var,
                        maximum=100).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.pct_lbl = ttk.Label(pf, text="  0%", width=6)
        self.pct_lbl.grid(row=0, column=1)

        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(pad, textvariable=self.status_var,
                  foreground="gray").grid(row=4, column=0, sticky="w")

        # ── Log ──
        ttk.Label(pad, text="Log:").grid(row=5, column=0, sticky="w", pady=(8, 2))
        self.log_box = scrolledtext.ScrolledText(
            pad, height=16, state="disabled",
            font=("Consolas", 9), wrap="word", bg="#1e1e1e", fg="#d4d4d4",
            insertbackground="white"
        )
        self.log_box.grid(row=6, column=0, sticky="nsew")
        pad.rowconfigure(6, weight=1)

    # ── UI helpers ────────────────────────────────────────────────────────────

    def _browse_dir(self):
        d = filedialog.askdirectory(title="Select Output Directory")
        if d:
            self.output_dir.set(d)

    def _browse_ffmpeg(self):
        f = filedialog.askopenfilename(
            title="Select ffmpeg.exe",
            filetypes=[("Executable", "*.exe"), ("All files", "*.*")]
        )
        if f:
            self.ffmpeg_path.set(f)

    def _clear_cache(self):
        if messagebox.askyesno("Clear Cache", "Remove all cached episode URLs?"):
            self.url_cache.clear()
            self._save_cache()
            self._log("URL cache cleared.")

    def _open_folder(self):
        p = self.output_dir.get()
        if os.path.isdir(p):
            os.startfile(p)
        else:
            messagebox.showinfo("Not Found", "Output folder does not exist yet.")

    def _auto_detect_ffmpeg(self):
        """Set ffmpeg path to the copy in the script directory if present."""
        local = Path(__file__).parent / "ffmpeg.exe"
        if local.exists():
            self.ffmpeg_path.set(str(local))

    def _check_ffmpeg_async(self):
        def check():
            try:
                r = subprocess.run(
                    [self.ffmpeg_path.get(), "-version"],
                    capture_output=True, timeout=8
                )
                if r.returncode == 0:
                    v = r.stdout.decode(errors="replace").splitlines()[0]
                    self._log(f"ffmpeg OK: {v}")
                    return
            except Exception:
                pass
            self._log(
                "WARNING: ffmpeg not found.\n"
                "  Download from https://www.gyan.dev/ffmpeg/builds/ \n"
                "  (ffmpeg-release-essentials.zip), extract, then set the path above."
            )
        threading.Thread(target=check, daemon=True).start()

    # ── Logging ───────────────────────────────────────────────────────────────

    def _log(self, msg):
        self.log_queue.put(msg)

    def _poll_log(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                ts = datetime.now().strftime("%H:%M:%S")
                self.log_box.config(state="normal")
                self.log_box.insert("end", f"[{ts}] {msg}\n")
                self.log_box.see("end")
                self.log_box.config(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log)

    # ── Download control ──────────────────────────────────────────────────────

    def _start(self):
        try:
            start, end = self.start_ep.get(), self.end_ep.get()
        except (tk.TclError, ValueError):
            messagebox.showerror("Invalid Input", "Episode numbers must be integers.")
            return

        if start < 1 or end < start:
            messagebox.showerror("Invalid Range", f"Range {start}–{end} is not valid.")
            return

        out = self.output_dir.get().strip()
        if not out:
            messagebox.showerror("No Directory", "Please select an output directory.")
            return

        os.makedirs(out, exist_ok=True)
        self.is_running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.progress_var.set(0)

        threading.Thread(
            target=self._run_range, args=(start, end, out), daemon=True
        ).start()

    def _stop(self):
        self.is_running = False
        self.status_var.set("Stopping after current episode…")
        self._log("Stop requested.")

    def _set_progress(self, done, total):
        pct = done / total * 100 if total else 0
        self.progress_var.set(pct)
        self.pct_lbl.config(text=f"{pct:4.0f}%")

    # ── Main loop ─────────────────────────────────────────────────────────────

    def _run_range(self, start, end, out_dir):
        total = end - start + 1
        done, failed = 0, []

        for ep in range(start, end + 1):
            if not self.is_running:
                break

            self._log(f"\n{'─' * 60}")
            self._log(f"Episode {ep}  ({done}/{total} done so far)")
            self.root.after(0, lambda e=ep: self.status_var.set(f"Processing episode {e}…"))
            self.root.after(0, lambda d=done, t=total: self._set_progress(d, t))

            try:
                self._process_episode(ep, out_dir)
                done += 1
            except Exception as exc:
                self._log(f"  ✗ FAILED: {exc}")
                failed.append(ep)

            if self.is_running:
                time.sleep(2)   # polite delay between requests

        self._log(f"\n{'═' * 60}")
        self._log(f"Finished. {done}/{total} episodes saved successfully.")
        if failed:
            self._log(f"")
            self._log(f"  ✗ {len(failed)} episode(s) failed to download:")
            for ep in failed:
                self._log(f"      Episode {ep}")
            self._log(f"  To retry, set the range to these episodes and run again.")
        self._log(f"{'═' * 60}")

        self.root.after(0, lambda: self._set_progress(total, total))
        self.root.after(0, self._finish)

    def _finish(self):
        self.is_running = False
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.status_var.set("Done.")

    # ── Per-episode processing ────────────────────────────────────────────────

    def _process_episode(self, ep_num, out_dir):
        fmt = self.output_format.get()
        safe = f"Game Scoop! Ep {ep_num}"
        final = os.path.join(out_dir, f"{safe}.{fmt}")

        if self.skip_existing.get() and os.path.isfile(final):
            self._log("  ↷ Skipped (already exists).")
            return

        info = EpisodeInfo(ep_num)

        # 1 – find article URL
        info.article_url = self._find_article_url(ep_num)
        if not info.article_url:
            raise ValueError("Could not locate IGN article URL for this episode")
        self._log(f"  Article  : {info.article_url}")

        # 2 – scrape download link + metadata
        self._scrape_episode(info)
        if not info.download_url:
            raise ValueError("No audio download link found on the article page")
        self._log(f"  Audio    : {info.download_url}")
        self._log(f"  Title    : {info.title}")
        self._log(f"  Date     : {info.date_str}")

        # 3 – download audio file
        src_ext = _guess_ext(info.download_url)
        tmp = os.path.join(out_dir, f"{safe}_tmp{src_ext}")
        self._log("  Downloading…")
        self._download(info.download_url, tmp)

        # iOS Apple Podcasts reads COMM / ©cmt for the list-view description
        # preview on sideloaded files — so put the description first, article
        # URL as a trailing line.
        comment = _build_comment(info.description, ep_num, info.article_url)
        meta = {
            "title":       safe,
            "artist":      "Game Scoop! / IGN",
            "album":       "Game Scoop!",
            "track":       str(ep_num),
            "genre":       "Podcast",
            "date":        info.date_str or "",
            "comment":     comment,
            "description": info.description or "",
        }
        if info.description:
            self._log(f"  Desc     : {info.description[:80]}"
                      f"{'…' if len(info.description) > 80 else ''}")

        # 4 – tag (and convert only if the source format differs from the target)
        if src_ext == f".{fmt}":
            # Source is already the right format — rename and tag in place,
            # no lossy re-encoding needed.
            self._log(f"  Source is already {fmt.upper()}, tagging in place…")
            os.replace(tmp, final)
        else:
            self._log(f"  Converting {src_ext.lstrip('.').upper()} → {fmt.upper()}…")
            self._convert(tmp, final, meta)
            try:
                os.remove(tmp)
            except OSError:
                pass

        if fmt == "mp3":
            self._tag_mp3(final, meta)

        mb = os.path.getsize(final) / 1_048_576
        self._log(f"  ✓ Saved  : {os.path.basename(final)}  ({mb:.1f} MB)")

    # ── URL discovery ─────────────────────────────────────────────────────────

    def _find_article_url(self, ep_num):
        key = str(ep_num)
        if key in self.url_cache:
            self._log("  (URL from cache)")
            return self.url_cache[key]

        url = (
            self._search_duckduckgo(ep_num)
            or self._search_ign_direct(ep_num)
            or self._search_wayback(ep_num)
            or self._search_bing(ep_num)
        )

        if url:
            self.url_cache[key] = url
            self._save_cache()
        return url

    def _search_ign_direct(self, ep_num):
        """
        Probe IGN article URLs directly using estimated dates.
        Episode 1 aired 2006-07-20; episodes are roughly weekly.
        We try the estimated date then step outward by ±7-day increments.
        Uses HEAD requests so it's fast even when dates are slightly off.
        """
        from datetime import date, timedelta
        start = date(2006, 7, 20)
        estimated = start + timedelta(weeks=ep_num - 1)
        offsets = [0, 7, -7, 14, -14, 21, -21, 28, -28]
        for delta in offsets:
            candidate = estimated + timedelta(days=delta)
            url = (
                f"https://www.ign.com/articles/"
                f"{candidate.year}/{candidate.month:02d}/{candidate.day:02d}/"
                f"game-scoop-podcast-episode-{ep_num}"
            )
            try:
                r = self.session.head(url, timeout=8, allow_redirects=True)
                if r.status_code == 200:
                    self._log(f"  Direct probe found: {url}")
                    return url
            except Exception:
                pass
        self._log(f"  Direct probe: no match in ±28-day window")
        return None

    def _search_duckduckgo(self, ep_num):
        """Scrape DuckDuckGo HTML results — no API key required.

        Two-pass: first by URL slug (fast), then by exact episode title text
        (catches descriptive-slug articles like 'game-scoop-podcast-early-e3-scoops'
        where the audio link text still contains 'Game Scoop! Episode N').
        """
        queries = [
            f"site:ign.com game scoop podcast episode {ep_num}",
            f'site:ign.com "Game Scoop! Episode {ep_num}"',
        ]
        for query in queries:
            try:
                r = self.session.get(
                    "https://html.duckduckgo.com/html/",
                    params={"q": query},
                    headers={**HEADERS, "Referer": "https://duckduckgo.com/"},
                    timeout=15,
                )
                # DDG returns 202 for bot-check pages but the body still has results
                if r.status_code not in (200, 202):
                    self._log(f"  DuckDuckGo: HTTP {r.status_code}")
                    continue
                soup = BeautifulSoup(r.text, "lxml")
                loose = []
                for a in soup.select("a.result__a"):
                    href = a.get("href", "")
                    m = re.search(r"uddg=([^&]+)", href)
                    real = requests.utils.unquote(m.group(1)) if m else href
                    if _is_episode_url(real, ep_num):
                        return _ensure_absolute(real)
                    if _is_gamescoop_url(real):
                        loose.append(_ensure_absolute(real))
                for candidate in loose:
                    if self._verify_article_for_episode(candidate, ep_num):
                        self._log(f"  DuckDuckGo: verified via page content: {candidate}")
                        return candidate
            except Exception as e:
                self._log(f"  DuckDuckGo error: {e}")
        self._log(f"  DuckDuckGo: no matching result")
        return None

    def _search_bing(self, ep_num):
        """Scrape Bing HTML results as a fallback.

        Two-pass: URL slug first, then exact episode title text.
        """
        queries = [
            f"site:ign.com game-scoop-podcast-episode-{ep_num}",
            f'site:ign.com "Game Scoop! Episode {ep_num}"',
        ]
        for query in queries:
            try:
                r = self.session.get(
                    "https://www.bing.com/search",
                    params={"q": query},
                    headers={**HEADERS, "Referer": "https://www.bing.com/"},
                    timeout=15,
                )
                if r.status_code != 200:
                    self._log(f"  Bing: HTTP {r.status_code}")
                    continue
                soup = BeautifulSoup(r.text, "lxml")
                loose = []
                for a in soup.select("li.b_algo h2 a, cite"):
                    href = a.get("href", "") or a.get_text(strip=True)
                    if _is_episode_url(href, ep_num):
                        return _ensure_absolute(href)
                    if _is_gamescoop_url(href):
                        loose.append(_ensure_absolute(href))
                for candidate in loose:
                    if self._verify_article_for_episode(candidate, ep_num):
                        self._log(f"  Bing: verified via page content: {candidate}")
                        return candidate
            except Exception as e:
                self._log(f"  Bing error: {e}")
        self._log(f"  Bing: no matching result")
        return None

    def _search_wayback(self, ep_num):
        """
        Wayback Machine CDX API — last resort.

        Two date-rate estimates are used:
          • Weekly (7 days/ep) — accurate for early episodes
          • Historical average (8.6 days/ep) — accurate for episode ~100+

        Two CDX passes:
          1. Strict: episode number must appear in the URL slug (fast).
          2. Loose (avg-rate months only): any game-scoop article, verified
             by page fetch (catches descriptive slugs like 'early-e3-scoops').
        """
        from datetime import date, timedelta
        start = date(2006, 7, 20)
        est_weekly = start + timedelta(weeks=ep_num - 1)
        est_avg    = start + timedelta(days=round((ep_num - 1) * 8.6))

        # All months to try for the strict pass (both estimates ±1 month)
        months_strict = set()
        for estimated in [est_weekly, est_avg]:
            for delta in [-30, 0, 30]:
                d = estimated + timedelta(days=delta)
                months_strict.add((d.year, d.month))

        # Months for the loose pass (avg-rate estimate ±1 month only — more
        # likely to be correct for later episodes with descriptive slugs)
        months_loose = set()
        for delta in [-30, 0, 30]:
            d = est_avg + timedelta(days=delta)
            months_loose.add((d.year, d.month))

        for year, month in sorted(months_strict):
            result = self._cdx_query_month(ep_num, year, month)
            if result:
                return result

        for year, month in sorted(months_loose):
            result = self._cdx_query_month_loose(ep_num, year, month)
            if result:
                return result

        self._log(f"  Wayback CDX: no result")
        return None

    def _cdx_query_month(self, ep_num, year, month):
        """CDX prefix query scoped to a single month — returns quickly."""
        for attempt in range(2):
            try:
                r = self.session.get(
                    "https://web.archive.org/cdx/search/cdx",
                    params={
                        "url": f"www.ign.com/articles/{year}/{month:02d}/",
                        "matchType": "prefix",
                        "output": "json",
                        "limit": 5,
                        "fl": "original",
                        "filter": [
                            "statuscode:200",
                            rf"original:.*game-scoop[^/]*episode-{ep_num}(/|$)",
                        ],
                        "collapse": "urlkey",
                    },
                    timeout=20,
                )
                if r.status_code != 200:
                    return None
                rows = r.json()
                for row in rows[1:]:
                    url = row[0]
                    if _is_episode_url(url, ep_num):
                        return _ensure_absolute(url)
                return None
            except requests.Timeout:
                if attempt < 1:
                    time.sleep(2)
                else:
                    self._log(f"  Wayback CDX {year}/{month:02d}: timed out")
            except Exception as e:
                self._log(f"  Wayback CDX {year}/{month:02d} error: {e}")
                return None
        return None

    def _cdx_query_month_loose(self, ep_num, year, month):
        """CDX prefix query returning any game-scoop article from the month.

        Used when the article slug doesn't contain the episode number.
        Verifies each candidate by fetching its page and checking whether the
        audio href contains 'Episode N' (URL-encoded or plain).
        """
        try:
            r = self.session.get(
                "https://web.archive.org/cdx/search/cdx",
                params={
                    "url": f"www.ign.com/articles/{year}/{month:02d}/",
                    "matchType": "prefix",
                    "output": "json",
                    "limit": 10,
                    "fl": "original",
                    "filter": [
                        "statuscode:200",
                        r"original:.*game-scoop.*",
                    ],
                    "collapse": "urlkey",
                },
                timeout=20,
            )
            if r.status_code != 200:
                return None
            rows = r.json()
            for row in rows[1:]:
                url = row[0]
                if not _is_gamescoop_url(url):
                    continue
                # Skip if the slug clearly belongs to a different episode
                m = re.search(r"episode-(\d+)", url.lower())
                if m and int(m.group(1)) != ep_num:
                    continue
                if self._verify_article_for_episode(url, ep_num):
                    self._log(f"  Wayback CDX (loose): verified {url}")
                    return _ensure_absolute(url)
        except requests.Timeout:
            self._log(f"  Wayback CDX {year}/{month:02d} (loose): timed out")
        except Exception as e:
            self._log(f"  Wayback CDX {year}/{month:02d} (loose) error: {e}")
        return None

    def _verify_article_for_episode(self, url, ep_num):
        """Fetch a candidate article and confirm it's for ep_num.

        Some IGN articles use a descriptive slug (no episode number in the URL)
        but the hosted audio file name still contains "Episode N".
        """
        try:
            r = self.session.get(url, timeout=20)
            if r.status_code != 200:
                return False
            text = r.text
            patterns = [
                f"Episode%20{ep_num}",   # URL-encoded in audio href
                f"Episode+{ep_num}",
                f"Episode {ep_num}",
                f"episode-{ep_num}",
                f"episode_{ep_num}",
                f"episode%20{ep_num}",
            ]
            return any(p.lower() in text.lower() for p in patterns)
        except Exception:
            return False

    # ── Page scraping ─────────────────────────────────────────────────────────

    def _scrape_episode(self, info: EpisodeInfo):
        try:
            r = self.session.get(info.article_url, timeout=25)
            r.raise_for_status()
        except Exception as e:
            raise ValueError(f"Failed to fetch article: {e}")

        html = r.text
        soup = BeautifulSoup(html, "lxml")

        # Strategy 1: any <a> whose href is on a known IGN audio CDN,
        # or whose href ends in a known audio extension.
        # retromovies.ign.com hosts the old podcast files.
        for tag in soup.find_all("a", href=True):
            href = tag["href"]
            href_l = href.lower()
            if (
                any(cdn in href_l for cdn in ("retromovies.ign.com", "media.ign.com",
                                              "assets.ign.com", "ign.com/games/audio"))
                or any(href_l.endswith(ext) for ext in AUDIO_EXTS)
                or any(f"{ext}?" in href_l for ext in AUDIO_EXTS)
            ):
                info.download_url = href if href.startswith("http") else urljoin(info.article_url, href)
                info.title, info.date_str = _parse_link_text(tag.get_text())
                break

        # Strategy 2: Next.js __NEXT_DATA__ JSON blob (modern IGN uses Next.js)
        if not info.download_url:
            nd_tag = soup.find("script", id="__NEXT_DATA__")
            if nd_tag and nd_tag.string:
                try:
                    nd = json.loads(nd_tag.string)
                    info.download_url = _find_audio_in_json(nd)
                except Exception:
                    pass

        # Strategy 3: <audio> / <source src="…">
        if not info.download_url:
            for tag in soup.find_all(["audio", "source"], src=True):
                src = tag["src"]
                if any(ext in src.lower() for ext in AUDIO_EXTS):
                    info.download_url = src if src.startswith("http") else urljoin(info.article_url, src)
                    break

        # Strategy 4: JSON-LD structured data
        if not info.download_url:
            for script in soup.find_all("script", type="application/ld+json"):
                try:
                    ld = json.loads(script.string or "{}")
                    audio_url = (
                        ld.get("contentUrl")
                        or ld.get("url")
                        or (ld.get("audio") or {}).get("contentUrl")
                    )
                    if audio_url and any(ext in audio_url.lower() for ext in AUDIO_EXTS):
                        info.download_url = audio_url
                        break
                except Exception:
                    pass

        # Strategy 5: any audio URL buried in raw HTML / inline JS
        if not info.download_url:
            # Broad regex catches retromovies.ign.com and similar
            m = re.search(
                r'(https?://[^\s\'"<>]+(?:' + '|'.join(re.escape(e) for e in AUDIO_EXTS) + r')[^\s\'"<>]*)',
                html, re.I
            )
            if m:
                info.download_url = m.group(1)

        # Strategy 6: data-audio-url attribute (React component props)
        if not info.download_url:
            tag = soup.find(attrs={"data-audio-url": True})
            if tag:
                info.download_url = tag["data-audio-url"]

        # ── Metadata fallbacks ──────────────────────────────────────────────

        if not info.title:
            og = soup.find("meta", property="og:title")
            if og and og.get("content"):
                info.title = og["content"].strip()
            elif soup.title:
                info.title = soup.title.string.strip()

        # Description — prefer og:description, fall back to meta name=description
        if not info.description:
            desc_candidates = [
                soup.find("meta", property="og:description"),
                soup.find("meta", attrs={"name": "description"}),
                soup.find("meta", attrs={"name": "twitter:description"}),
            ]
            for tag in desc_candidates:
                if tag and tag.get("content"):
                    info.description = tag["content"].strip()
                    break

        # Release-date precedence:
        #   1. The /YYYY/MM/DD/ segment of the IGN article URL (most reliable)
        #   2. The date parsed from the download-link text (e.g. "…Podcast 7/20/06 - …")
        #   3. The article's published-time <meta> tag
        url_date = _date_from_url(info.article_url)
        if url_date:
            info.date_str = url_date
        elif not info.date_str:   # fallback only if link-text didn't already set it
            og_date = soup.find("meta", property="article:published_time")
            if og_date and og_date.get("content"):
                info.date_str = og_date["content"][:10]

    # ── File download ─────────────────────────────────────────────────────────

    def _download(self, url, dest):
        r = self.session.get(url, stream=True, timeout=180)
        r.raise_for_status()

        total = int(r.headers.get("content-length", 0))
        received = 0

        with open(dest, "wb") as f:
            for chunk in r.iter_content(16_384):
                if not self.is_running:
                    f.close()
                    try:
                        os.remove(dest)
                    except OSError:
                        pass
                    raise InterruptedError("Stopped by user")
                f.write(chunk)
                received += len(chunk)
                if total:
                    p = received / total * 100
                    self.root.after(0, lambda v=p: self.progress_var.set(v))

        self._log(f"  Downloaded {received / 1_048_576:.1f} MB")

    # ── MP3 tagging (metadata + podcast flag, single save) ───────────────────

    def _tag_mp3(self, path, meta):
        """Write ID3 metadata to an MP3. Note: iTunes ignores the PCST podcast
        flag in modern versions, so MP3 files will show as Music media kind.

        Date frames written:
          TDRC — Recording Time (iTunes "Year")
          TDRL — Release Time    (iTunes "Release Date")
          TDOR — Original Release Time
          TYER — year             (ID3v2.3 compatibility)
          TDAT — day/month DDMM   (ID3v2.3 compatibility)
        """
        from mutagen.id3 import (ID3, ID3NoHeaderError,
                                  TIT2, TIT3, TPE1, TALB, TRCK, TCON,
                                  TDRC, TDRL, TDOR, TYER, TDAT, TDES, COMM)
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()

        tags["TIT2"] = TIT2(encoding=3, text=meta.get("title", ""))
        tags["TPE1"] = TPE1(encoding=3, text=meta.get("artist", ""))
        tags["TALB"] = TALB(encoding=3, text=meta.get("album", ""))
        tags["TRCK"] = TRCK(encoding=3, text=meta.get("track", ""))
        tags["TCON"] = TCON(encoding=3, text=meta.get("genre", ""))

        date_str = meta.get("date") or ""
        if date_str:
            tags["TDRC"] = TDRC(encoding=3, text=date_str)
            tags["TDRL"] = TDRL(encoding=3, text=date_str)
            tags["TDOR"] = TDOR(encoding=3, text=date_str)
            tags["TYER"] = TYER(encoding=3, text=date_str[:4])
            if len(date_str) >= 10:          # YYYY-MM-DD → DDMM for TDAT
                tags["TDAT"] = TDAT(encoding=3, text=date_str[8:10] + date_str[5:7])
        else:
            self._log(f"  ⚠ Release date is EMPTY — Release Date tag NOT written")

        if meta.get("comment"):
            tags["COMM"] = COMM(encoding=3, lang="eng", desc="", text=meta["comment"])

        if meta.get("description"):
            # TIT3 = subtitle/description (iTunes reads this for some views);
            # TDES = iTunes "Podcast Description" frame.
            tags["TIT3"] = TIT3(encoding=3, text=meta["description"])
            try:
                tags["TDES"] = TDES(encoding=3, text=meta["description"])
            except NameError:
                pass

        try:
            tags.save(path, v2_version=4)
        except Exception as e:
            self._log(f"  ⚠ Failed to save MP3 tags: {e}")
            return

        # Verify the release-date frame was actually persisted.
        if date_str:
            try:
                verify = ID3(path)
                written = verify.get("TDRL")
                if written and str(written.text[0]).startswith(date_str[:4]):
                    self._log(f"  Tags saved (MP3) — release date: {date_str} ✓")
                else:
                    self._log(
                        f"  ⚠ MP3 tags saved but TDRL missing/mismatched after re-read "
                        f"(wanted {date_str}, got {written!r})"
                    )
            except Exception as e:
                self._log(f"  ⚠ Could not verify MP3 tags after save: {e}")
        else:
            self._log(f"  Tags saved (MP3) — release date: (none)")

    def _tag_m4a(self, path, meta):
        """Write iTunes-style atoms on an M4A file (no re-encoding)."""
        from mutagen.mp4 import MP4
        audio = MP4(path)
        if meta.get("title"):   audio["\xa9nam"] = meta["title"]
        if meta.get("artist"):  audio["\xa9ART"] = meta["artist"]
        if meta.get("album"):   audio["\xa9alb"] = meta["album"]
        if meta.get("genre"):   audio["\xa9gen"] = meta["genre"]
        if meta.get("comment"): audio["\xa9cmt"] = meta["comment"]
        if meta.get("description"):
            audio["desc"] = meta["description"]         # short description
            audio["ldes"] = meta["description"]         # long description
        if meta.get("track"):
            try:
                audio["trkn"] = [(int(meta["track"]), 0)]
            except ValueError:
                pass

        date_str = meta.get("date") or ""
        if date_str:
            audio["\xa9day"] = date_str
        else:
            self._log(f"  ⚠ Release date is EMPTY — Release Date atom NOT written")

        try:
            audio.save()
        except Exception as e:
            self._log(f"  ⚠ Failed to save M4A tags: {e}")
            return

        if date_str:
            try:
                verify = MP4(path)
                written = verify.get("\xa9day")
                got = str(written[0]) if written else ""
                if got.startswith(date_str[:4]):
                    self._log(f"  Tags saved (M4A) — release date: {date_str} ✓")
                else:
                    self._log(
                        f"  ⚠ M4A tags saved but ©day missing/mismatched after re-read "
                        f"(wanted {date_str}, got {got!r})"
                    )
            except Exception as e:
                self._log(f"  ⚠ Could not verify M4A tags after save: {e}")
        else:
            self._log(f"  Tags saved (M4A) — release date: (none)")

    # ── Retag existing files ──────────────────────────────────────────────────

    def _retag_existing(self):
        """Rewrite metadata on already-downloaded files (no re-download)."""
        if self.is_running:
            messagebox.showinfo("Busy", "A download is already in progress.")
            return
        out = self.output_dir.get().strip()
        if not os.path.isdir(out):
            messagebox.showinfo("No Folder", "Output folder does not exist.")
            return
        self.is_running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        threading.Thread(target=self._run_retag, args=(out,), daemon=True).start()

    def _run_retag(self, out_dir):
        import glob
        files = []
        for pat in ("Game Scoop! Ep *.mp3", "Game Scoop! Ep *.m4a"):
            files.extend(glob.glob(os.path.join(out_dir, pat)))
        files.sort()

        self._log(f"\n{'─' * 60}")
        self._log(f"Retagging {len(files)} file(s) in {out_dir}")
        updated, skipped, failed = 0, 0, 0

        for idx, path in enumerate(files, 1):
            if not self.is_running:
                break
            name = os.path.basename(path)
            # Accept "Game Scoop! Ep 64.mp3" and variants like
            # "Game Scoop! Ep 64 Part 1.mp3" / "Game Scoop! Ep 64 - something.mp3"
            m = re.match(r"Game Scoop! Ep (\d+)\b", name)
            if not m:
                continue
            ep_num = int(m.group(1))
            self.root.after(0, lambda e=ep_num, i=idx, t=len(files):
                            self.status_var.set(f"Retagging episode {e}  ({i}/{t})"))
            self.root.after(0, lambda i=idx, t=len(files): self._set_progress(i, t))

            try:
                article_url = self.url_cache.get(str(ep_num))
                if not article_url:
                    self._log(f"  Ep {ep_num}: no cached URL — discovering…")
                    article_url = self._find_article_url(ep_num)
                if not article_url:
                    self._log(f"  Ep {ep_num}: could not locate article URL — skipped")
                    skipped += 1
                    continue

                # Scrape the page to pick up the description (and, as a
                # fallback, the date if the URL doesn't carry one).
                description = ""
                url_date = _date_from_url(article_url) or ""
                try:
                    info = EpisodeInfo(ep_num)
                    info.article_url = article_url
                    self._scrape_episode(info)
                    description = info.description or ""
                    scraped_date = info.date_str or ""
                except Exception as e:
                    self._log(f"  ⚠ Ep {ep_num}: page scrape failed — {e}")
                    scraped_date = ""

                # Date precedence: URL path → link text / page meta
                if url_date:
                    date_str = url_date
                    self._log(f"  Ep {ep_num}: release date {date_str} (from URL)")
                elif scraped_date:
                    date_str = scraped_date
                    self._log(f"  Ep {ep_num}: release date {date_str} (from page)")
                else:
                    date_str = ""
                    self._log(f"  ⚠ Ep {ep_num}: could NOT determine release date from URL, link text, or page meta")

                # Use the filename stem as the title so manually-renamed files
                # like "Game Scoop! Ep 64 Part 1" keep their distinguishing suffix.
                title = os.path.splitext(name)[0]
                meta = {
                    "title":       title,
                    "artist":      "Game Scoop! / IGN",
                    "album":       "Game Scoop!",
                    "track":       str(ep_num),
                    "genre":       "Podcast",
                    "date":        date_str,
                    "comment":     _build_comment(description, ep_num, article_url),
                    "description": description,
                }
                if description:
                    self._log(f"  Ep {ep_num}: description — "
                              f"{description[:80]}{'…' if len(description) > 80 else ''}")

                ext = os.path.splitext(path)[1].lower()
                if ext == ".mp3":
                    self._tag_mp3(path, meta)
                elif ext == ".m4a":
                    self._tag_m4a(path, meta)
                else:
                    self._log(f"  Ep {ep_num}: unsupported extension {ext} — skipped")
                    skipped += 1
                    continue
                updated += 1
            except Exception as exc:
                self._log(f"  Ep {ep_num}: FAILED — {exc}")
                failed += 1

        self._log(f"\n{'═' * 60}")
        self._log(f"Retag finished. {updated} updated, {skipped} skipped, {failed} failed.")
        self._log(f"{'═' * 60}")
        self.root.after(0, self._finish)

    # ── Audio conversion ──────────────────────────────────────────────────────

    def _convert(self, src, dst, meta):
        ffmpeg = self.ffmpeg_path.get().strip() or "ffmpeg"
        fmt = self.output_format.get()

        cmd = [ffmpeg, "-y", "-i", src]

        if fmt == "m4a":
            cmd += ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                    "-movflags", "+faststart"]
        else:
            cmd += ["-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", "-ac", "2"]

        for k, v in meta.items():
            if v:
                cmd += ["-metadata", f"{k}={v}"]

        # Explicit release-date keys (ffmpeg maps these to the right frame/atom
        # for each container — iTunes "Release Date" column populated both ways)
        if meta.get("date"):
            cmd += [
                "-metadata", f"year={meta['date'][:4]}",
                "-metadata", f"TDRL={meta['date']}",
                "-metadata", f"TDOR={meta['date']}",
                "-metadata", f"release_date={meta['date']}",
            ]

        cmd.append(dst)

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if result.returncode != 0:
            snippet = result.stderr[-600:] if result.stderr else "(no stderr)"
            raise RuntimeError(f"ffmpeg failed:\n{snippet}")

    # ── Entry point ───────────────────────────────────────────────────────────

    def run(self):
        self.root.mainloop()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _is_episode_url(url: str, ep_num: int) -> bool:
    """Return True if url looks like the right Game Scoop episode page (strict: slug contains episode number)."""
    url_l = url.lower()
    return (
        "ign.com" in url_l
        and "game-scoop" in url_l
        and (
            f"episode-{ep_num}" in url_l
            or f"episode{ep_num}" in url_l
        )
    )


def _is_gamescoop_url(url: str) -> bool:
    """Return True if url is any Game Scoop article on IGN (loose: no episode-number check)."""
    url_l = url.lower()
    return "ign.com" in url_l and "game-scoop" in url_l and "/articles/" in url_l


def _build_comment(description: str | None, ep_num: int, article_url: str | None) -> str:
    """Assemble the comment/©cmt field.

    iOS Apple Podcasts reads COMM (MP3) / ©cmt (M4A) for the list-view preview
    text on sideloaded files, so the description goes first; article URL trails.
    """
    desc = (description or "").strip()
    parts = []
    if desc:
        parts.append(desc)
    src_line = f"Episode {ep_num}"
    if article_url:
        src_line += f" | {article_url}"
    parts.append(src_line)
    return "\n\n".join(parts)


def _date_from_url(url: str) -> str | None:
    """Extract YYYY-MM-DD from an IGN article URL's /YYYY/MM/DD/ path segment."""
    if not url:
        return None
    m = re.search(r"/(\d{4})/(\d{1,2})/(\d{1,2})/", url)
    if not m:
        return None
    try:
        dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def _ensure_absolute(url: str) -> str:
    if url.startswith("http"):
        return url
    return "https://www.ign.com" + (url if url.startswith("/") else "/" + url)


def _guess_ext(url: str) -> str:
    path = urlparse(url).path
    ext = os.path.splitext(path)[1].lower()
    return ext if ext in AUDIO_EXTS else ".mp3"


def _find_audio_in_json(data, _depth=0):
    """Recursively walk a parsed JSON structure looking for an audio file URL."""
    if _depth > 12:
        return None
    if isinstance(data, str):
        dl = data.lower()
        if any(ext in dl for ext in AUDIO_EXTS) and data.startswith("http"):
            return data
        return None
    if isinstance(data, dict):
        for v in data.values():
            found = _find_audio_in_json(v, _depth + 1)
            if found:
                return found
    if isinstance(data, list):
        for item in data:
            found = _find_audio_in_json(item, _depth + 1)
            if found:
                return found
    return None


def _parse_link_text(text: str):
    """
    Parse a download link label like:
      "Game Scoop! Podcast 7/20/06 - 31.7 MBs"
    Returns (title_str, date_str).  Both may be None if not found.
    """
    text = text.strip()
    title, date_str = None, None

    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", text)
    if m:
        mo, day, yr = m.groups()
        if len(yr) == 2:
            yr = ("20" + yr) if int(yr) <= 30 else ("19" + yr)
        try:
            dt = datetime(int(yr), int(mo), int(day))
            date_str = dt.strftime("%Y-%m-%d")
            # Title is everything before the " - size" part
            title = text.split(" - ")[0].strip()
        except ValueError:
            pass

    return title, date_str


# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = GameScoopDownloader()
    app.run()
