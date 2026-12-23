#!/usr/bin/env python3
"""Bangun Plugin.json POCONG MOVIE dari daftar kurasi sources.json.

Repo ini full nebeng: tidak ada file .cs3 yang disimpan di sini.
Tiap ekstensi diambil metadatanya dari plugins.json penyedia aslinya,
termasuk authors dan repositoryUrl, supaya kredit tetap milik
pembuatnya. URL file .cs3 juga menunjuk langsung ke penyedia asli,
jadi update mengikuti mereka.

Aturan tampilan Plugin.json:
- entri urut abjad berdasarkan "name"
- di dalam tiap entri, "name" paling atas dan "url" paling bawah

Skrip ini juga memperbarui tabel kredit di README.md di antara
penanda <!-- KREDIT:MULAI --> dan <!-- KREDIT:SELESAI -->.

Kalau satu upstream gagal dihubungi, entri lama plugin itu dari
Plugin.json sebelumnya dipertahankan dan diberi peringatan, supaya
satu penyedia yang sedang down tidak menghapus daftar.

Pakai:
    python3 tools/sync_plugin_json.py
    python3 tools/sync_plugin_json.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources.json"
PLUGIN_JSON = ROOT / "Plugin.json"
README = ROOT / "README.md"

KEY_ORDER = [
    "name",
    "internalName",
    "version",
    "status",
    "language",
    "tvTypes",
    "authors",
    "description",
    "iconUrl",
    "repositoryUrl",
    "apiVersion",
    "fileSize",
    "url",
]

# fileHash sengaja tidak disalin: upstream yang cepat update (mis.
# StreamPlay) membuat hash basi di antara jadwal sync dan CloudStream
# menolak unduhan karena digest tidak cocok.
# Field yang disalin apa adanya dari upstream. name boleh dioverride
# di sources.json; description, authors, dan repositoryUrl selalu dari
# upstream, itu kreditnya. Deskripsi ditempeli label sumber otomatis.
UPSTREAM_FIELDS = [
    "internalName",
    "version",
    "status",
    "language",
    "tvTypes",
    "authors",
    "iconUrl",
    "repositoryUrl",
    "apiVersion",
    "fileSize",
    "url",
]


def fetch_json(url: str):
    request = urllib.request.Request(
        url, headers={"User-Agent": "pocong-movie-sync"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def reorder(entry: dict) -> dict:
    ordered = {k: entry[k] for k in KEY_ORDER if k in entry and k != "url"}
    for key, value in entry.items():
        if key not in ordered and key != "url":
            ordered[key] = value
    if "url" in entry:
        ordered["url"] = entry["url"]
    return ordered


def build() -> list[dict]:
    curated = json.loads(SOURCES.read_text(encoding="utf-8"))["plugins"]
    previous = {}
    if PLUGIN_JSON.exists():
        for entry in json.loads(PLUGIN_JSON.read_text(encoding="utf-8")):
            previous[entry.get("name")] = entry

    cache: dict[str, list | None] = {}
    entries: list[dict] = []
    for item in curated:
        name = item["name"]
        upstream_url = item["upstreamPlugins"]
        if upstream_url not in cache:
            try:
                cache[upstream_url] = fetch_json(upstream_url)
            except Exception as error:
                print(
                    f"PERINGATAN: gagal mengambil {upstream_url}: {error}",
                    file=sys.stderr,
                )
                cache[upstream_url] = None
        upstream_list = cache[upstream_url]
        match = None
        if upstream_list:
            match = next(
                (
                    p
                    for p in upstream_list
                    if p.get("internalName") == item["matchInternalName"]
                ),
                None,
            )
        if match is None:
            if name in previous:
                print(
                    f"PERINGATAN: {name} tidak ketemu di upstream, "
                    "entri lama dipertahankan.",
                    file=sys.stderr,
                )
                entries.append(previous[name])
                continue
            print(
                f"ERROR: {name} ({item['matchInternalName']}) tidak ada "
                f"di {upstream_url} dan belum ada entri lama.",
                file=sys.stderr,
            )
            raise SystemExit(1)

        entry = {"name": name}
        for field in UPSTREAM_FIELDS:
            if field in match:
                entry[field] = match[field]
        description = match.get("description") or item.get("description", "")
        repo_label = str(entry.get("repositoryUrl", "")).removeprefix(
            "https://github.com/"
        )
        if repo_label:
            description = f"{description} · Sumber: {repo_label}".strip(" ·")
        entry["description"] = description
        entries.append(reorder(entry))
        print(
            f"{name}: v{entry.get('version')} status {entry.get('status')} "
            f"dari {entry.get('repositoryUrl', upstream_url)}"
        )

    entries.sort(key=lambda e: str(e.get("name", "")).casefold())
    return entries


def credit_table(entries: list[dict]) -> str:
    lines = [
        "| Ekstensi | Pembuat | Repo penyedia |",
        "| --- | --- | --- |",
    ]
    for entry in entries:
        authors = ", ".join(entry.get("authors") or ["-"])
        repo_url = entry.get("repositoryUrl", "")
        repo_label = repo_url.removeprefix("https://github.com/")
        repo_cell = f"[{repo_label}]({repo_url})" if repo_url else "-"
        lines.append(f"| {entry['name']} | {authors} | {repo_cell} |")
    return "\n".join(lines)


def update_readme(entries: list[dict]) -> str | None:
    if not README.exists():
        return None
    text = README.read_text(encoding="utf-8")
    start_marker = "<!-- KREDIT:MULAI -->"
    end_marker = "<!-- KREDIT:SELESAI -->"
    if start_marker not in text or end_marker not in text:
        return None
    before, rest = text.split(start_marker, 1)
    _, after = rest.split(end_marker, 1)
    return (
        before
        + start_marker
        + "\n"
        + credit_table(entries)
        + "\n"
        + end_marker
        + after
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="hanya periksa; kode keluar 1 kalau hasil bangun beda dari file",
    )
    args = parser.parse_args()

    entries = build()
    new_plugin = json.dumps(entries, indent=2, ensure_ascii=False) + "\n"
    new_readme = update_readme(entries)

    if args.check:
        current_plugin = (
            PLUGIN_JSON.read_text(encoding="utf-8") if PLUGIN_JSON.exists() else ""
        )
        current_readme = README.read_text(encoding="utf-8") if README.exists() else ""
        if new_plugin != current_plugin or (
            new_readme is not None and new_readme != current_readme
        ):
            print("Belum sinkron. Jalankan tanpa --check.")
            return 1
        print("Sudah sinkron.")
        return 0

    PLUGIN_JSON.write_text(new_plugin, encoding="utf-8")
    print(f"Plugin.json ditulis: {len(entries)} ekstensi, urut abjad.")
    if new_readme is not None:
        README.write_text(new_readme, encoding="utf-8")
        print("Tabel kredit README.md diperbarui.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
