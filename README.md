<p align="center">
  <img src="banner.png" alt="Lightroom CC Preset Manager Banner" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-macOS-171515?style=for-the-badge&logo=apple&logoColor=white" alt="macOS Support">
  <img src="https://img.shields.io/badge/Language-Python_3-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3">
  <img src="https://img.shields.io/badge/Database-SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/License-MIT-F7931E?style=for-the-badge" alt="License">
</p>

# Lightroom CC Preset & Profile Manager for macOS

A lightweight, zero-dependency command-line utility designed to search, sort, backup, delete, and restore presets and profiles directly from **Adobe Lightroom CC (the cloud-based version)** on macOS.

Managing presets and profiles in Lightroom CC can be frustrating and slow when dealing with large volumes. Doing it manually on the filesystem is ignored by Lightroom CC, which simply restores them from the cloud sync cache. This tool interacts directly with both the physical files and the underlying SQLite database catalog to guarantee clean, cloud-synchronized deletions.

---

## ⚠️ WARNING & DISCLAIMER

> [!CAUTION]
> **Use of this tool is entirely at your own risk. You are solely responsible for any database catalog corruption, sync failures, or data loss.**
> 
> This tool directly modifies the internal SQLite database (`Managed Catalog.mcat`) of Lightroom CC. Direct database manipulation is not officially supported by Adobe. Always ensure you have a complete backup of your library and catalog before running this tool.

---

## Key Features

* 🚀 **Cloud-Synced Deletions**: Writes MessagePack deletion tombstones (`_deleted = true`) to the catalog database to notify the Creative Cloud sync engine to delete the records from the cloud, preventing them from being re-downloaded.
* 📅 **Date-Added Sorting**: Unpacks and decodes creation timestamps from the catalog database so you can sort items chronologically (Newest First or Oldest First), making it easy to identify recently imported presets to clean up.
* 📊 **Dashboard Sort Preview**: Immediately displays a real-time preview of the top 5 sorted items when you switch sort orders or refresh inventory.
* 📦 **Complete Backup & Reversion**: Saves physical files and raw database record states in a backup package containing a `db_backup.json` metadata dump. This allows you to completely undo deletions.
* 🪶 **Zero-Dependency & Portable**: Written in standard Python 3. It utilizes a custom, built-in MessagePack unpacker so it doesn't require any third-party library installations (no `pip install msgpack` needed).

---

## Prerequisites
* **macOS**
* **Python 3**
* **Lightroom CC** (Cloud-based version, not Lightroom Classic)

---

## How to Use

### 1. Close Lightroom
Before running the utility, **close Adobe Lightroom CC completely**. If Lightroom is open, it holds a database lock on the catalog, preventing the manager from writing updates.

### 2. Run the Script
Download the `lightroom-manager.py` file, open your Terminal, and run:
```bash
python3 lightroom-manager.py
```

### 3. Navigate the Dashboard
The script scans your default pictures directory (`~/Pictures/Lightroom Library.lrlibrary`) to auto-detect your catalog.

```text
==============================================
LIGHTROOM PRESET / PROFILE MANAGER
==============================================
Library: /Users/stevo/Pictures/Lightroom Library.lrlibrary
Catalog: /Users/stevo/Pictures/Lightroom Library.lrlibrary/47df10e5390c4350b80c209b9a5d936b/Managed Catalog.mcat

==============================================
LIGHTROOM INVENTORY (LOADED FROM DB)
==============================================
Presets : 818
Profiles: 810
Total   : 1628
==============================================

SORT PREVIEW (TOP 5 ITEMS):
----------------------------------------------
   1. PRESET   | 2026-08-15 | Portra 400 Warm | VSCO Film Pack
   2. PRESET   | 2026-08-15 | Ektar 100 Landscape | Kodachrome Look
   3. PROFILE  | 2026-08-15 | Classic Monochrome | Film Profiles
   4. PROFILE  | 2026-08-15 | Cinematic Teal & Orange | Creative Looks
   5. PROFILE  | 2026-08-15 | Portrait Soft Glow | Standard Profiles
  ... and 125 more items. (Use Search menu options 1-3 to view all)
----------------------------------------------

MENU
----------------------------------------------
1. Search presets
2. Search profiles
3. Search everything
4. Restore a previous backup
5. Refresh inventory
6. Change sort order (Current: Date Added (Newest First))
7. Delete items added in the last X hours
Q. Quit
----------------------------------------------
Choice: 
```

* **Searching & Filtering (1, 2, 3)**: Search by name or group (e.g. `leica`, `vsco`). Press **Enter** on a blank search prompt to list all items in the current sort order.
* **Selection**: Enter item numbers separated by commas or ranges (e.g., `1,4,7` or `1-20`) to select items for deletion.
* **Deletion**: Type `DELETE` to confirm. Physical files are backed up, and the database catalog records are updated.
* **Restoration (4)**: Choose a timestamped backup folder to restore both the filesystem files and database catalog records to their original states.
* **Dynamic Sorting (6)**: Cycles sorting between **Alphabetical**, **Date Added (Newest First)**, and **Date Added (Oldest First)**.
* **Bulk Delete by Time (7)**: Scan and query the catalog for all presets/profiles added within the last X hours (e.g. 12 or 24) and review them before bulk-deleting.

---

## Technical Details

Lightroom CC implements a CouchDB-style document revision store inside its SQLite catalog. When a preset is deleted, the catalog marks it as deleted and assigns a new revision UUID to force a sync. 

Simply deleting physical files under `cr_settings` or `cr_cameraprofiles` is not enough, as the database still tracks the document and prompts the Creative Cloud sync client to re-download the missing files.

This manager executes a transaction-safe database update:
1. Moves the local physical file (`.xmp` or `.dcp`) into the `~/Lightroom Preset Backups/` directory.
2. Updates the `docs` table to mark `deleted = 1` for the preset's matching `fullDocId`.
3. Updates the winning revision row in `revs` to set `deleted = 1`, writes a new random revision UUID, and writes the serialized MessagePack deletion tombstone bytes:
   ```python
   TOMBSTONE = b'\x82\xa8_deleted\xc3\xa4type\xa5asset'
   ```
4. Once you launch Lightroom CC, it loads the catalog, notices the local deletion tombstones, and syncs the deletions up to your Creative Cloud account.

---

## License

This project is licensed under the MIT License - see the LICENSE file for details.
