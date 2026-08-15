#!/usr/bin/env python3
#
# Lightroom CC Preset/Profile Manager
# A command-line utility to manage, backup, and delete Lightroom CC presets/profiles on macOS.
#
# WARNING & DISCLAIMER:
# This tool directly modifies the local Lightroom CC SQLite database ("Managed Catalog.mcat").
# Use of this tool is entirely at your own risk. The author accepts no responsibility or
# liability for any data loss, catalog corruption, sync failures, or other issues that
# may arise from using this software. Always back up your library before making modifications.
#

import os
import json
import uuid
import shutil
import sqlite3
import struct
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

# ------------------------------------------------------------
# Configuration
# ------------------------------------------------------------

LIBRARY = Path.home() / "Pictures" / "Lightroom Library.lrlibrary"
BACKUP_ROOT = Path.home() / "Lightroom Preset Backups"

# MessagePack tombstone bytes representing: {"_deleted": true, "type": "asset"}
TOMBSTONE = b'\x82\xa8_deleted\xc3\xa4type\xa5asset'

# ------------------------------------------------------------
# Lightroom detection & Catalog DB lookup
# ------------------------------------------------------------

def lightroom_running():
    try:
        result = subprocess.run(
            ["pgrep", "-x", "Lightroom"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return result.returncode == 0
    except Exception:
        return False


def find_library():
    if LIBRARY.exists():
        return LIBRARY

    candidates = list(Path.home().glob("Pictures/Lightroom Library*.lrlibrary"))

    if len(candidates) == 1:
        return candidates[0]

    if not candidates:
        print("\nERROR: Could not find Lightroom Library.lrlibrary")
        print("Expected location:")
        print(LIBRARY)
        sys.exit(1)

    print("\nMultiple Lightroom libraries found:")
    for i, p in enumerate(candidates, 1):
        print(f"{i}. {p}")

    choice = input("\nChoose library: ").strip()

    try:
        return candidates[int(choice) - 1]
    except Exception:
        print("Invalid selection.")
        sys.exit(1)


def get_db_path(library):
    db_files = list(library.glob("**/Managed Catalog.mcat"))
    if not db_files:
        print("\nERROR: Could not find Managed Catalog.mcat inside library:")
        print(library)
        sys.exit(1)
    if len(db_files) > 1:
        print("\nMultiple Lightroom catalogs found:")
        for i, p in enumerate(db_files, 1):
            print(f"{i}. {p.parent.name} ({p})")
        choice = input("\nChoose catalog: ").strip()
        try:
            return db_files[int(choice) - 1]
        except Exception:
            print("Invalid selection.")
            sys.exit(1)
    return db_files[0]


# ------------------------------------------------------------
# MessagePack unpacking (Zero-dependency custom implementation)
# ------------------------------------------------------------

def unpack_msgpack(data, offset=0):
    if offset >= len(data):
        return None, offset
    
    b = data[offset]
    offset += 1
    
    if b <= 0x7f:
        return b, offset
    
    if 0x80 <= b <= 0x8f:
        size = b & 0x0f
        obj = {}
        for _ in range(size):
            k, offset = unpack_msgpack(data, offset)
            v, offset = unpack_msgpack(data, offset)
            obj[k] = v
        return obj, offset
    
    if 0x90 <= b <= 0x9f:
        size = b & 0x0f
        arr = []
        for _ in range(size):
            v, offset = unpack_msgpack(data, offset)
            arr.append(v)
        return arr, offset
    
    if 0xa0 <= b <= 0xbf:
        length = b & 0x1f
        val = data[offset:offset+length].decode('utf-8', errors='replace')
        return val, offset + length
    
    if b == 0xc0:
        return None, offset
    
    if b == 0xc2:
        return False, offset
    
    if b == 0xc3:
        return True, offset
    
    if b == 0xc4:
        length = data[offset]
        offset += 1
        return data[offset:offset+length], offset + length
    
    if b == 0xc5:
        length = int.from_bytes(data[offset:offset+2], 'big')
        offset += 2
        return data[offset:offset+length], offset + length
    
    if b == 0xc6:
        length = int.from_bytes(data[offset:offset+4], 'big')
        offset += 4
        return data[offset:offset+length], offset + length
        
    if b == 0xca:
        val = struct.unpack('>f', data[offset:offset+4])[0]
        return val, offset + 4
        
    if b == 0xcb:
        val = struct.unpack('>d', data[offset:offset+8])[0]
        return val, offset + 8
        
    if b == 0xcc:
        return data[offset], offset + 1
        
    if b == 0xcd:
        return int.from_bytes(data[offset:offset+2], 'big'), offset + 2
        
    if b == 0xce:
        return int.from_bytes(data[offset:offset+4], 'big'), offset + 4
        
    if b == 0xcf:
        return int.from_bytes(data[offset:offset+8], 'big'), offset + 8
        
    if b == 0xd0:
        val = data[offset]
        if val >= 128:
            val -= 256
        return val, offset + 1
        
    if b == 0xd1:
        return int.from_bytes(data[offset:offset+2], 'big', signed=True), offset + 2
        
    if b == 0xd2:
        return int.from_bytes(data[offset:offset+4], 'big', signed=True), offset + 4
        
    if b == 0xd3:
        return int.from_bytes(data[offset:offset+8], 'big', signed=True), offset + 8
        
    if b == 0xd9:
        length = data[offset]
        offset += 1
        return data[offset:offset+length].decode('utf-8', errors='replace'), offset + length
        
    if b == 0xda:
        length = int.from_bytes(data[offset:offset+2], 'big')
        offset += 2
        return data[offset:offset+length].decode('utf-8', errors='replace'), offset + length
        
    if b == 0xdb:
        length = int.from_bytes(data[offset:offset+4], 'big')
        offset += 4
        return data[offset:offset+length].decode('utf-8', errors='replace'), offset + length
        
    if b == 0xdc:
        size = int.from_bytes(data[offset:offset+2], 'big')
        offset += 2
        arr = []
        for _ in range(size):
            v, offset = unpack_msgpack(data, offset)
            arr.append(v)
        return arr, offset
        
    if b == 0xdd:
        size = int.from_bytes(data[offset:offset+4], 'big')
        offset += 4
        arr = []
        for _ in range(size):
            v, offset = unpack_msgpack(data, offset)
            arr.append(v)
        return arr, offset
        
    if b == 0xde:
        size = int.from_bytes(data[offset:offset+2], 'big')
        offset += 2
        obj = {}
        for _ in range(size):
            k, offset = unpack_msgpack(data, offset)
            v, offset = unpack_msgpack(data, offset)
            obj[k] = v
        return obj, offset
        
    if b == 0xdf:
        size = int.from_bytes(data[offset:offset+4], 'big')
        offset += 4
        obj = {}
        for _ in range(size):
            k, offset = unpack_msgpack(data, offset)
            v, offset = unpack_msgpack(data, offset)
            obj[k] = v
        return obj, offset
        
    if b >= 0xe0:
        return b - 256, offset
        
    raise ValueError(f"Unknown msgpack type: {hex(b)}")


# ------------------------------------------------------------
# ISO Timestamp parsing
# ------------------------------------------------------------

def parse_iso_datetime(s):
    if not s:
        return None
    # Standard UTC ISO format: '2026-08-15T13:08:11.123Z' or '2026-08-15T13:08:11Z'
    clean_s = s.replace('Z', '')
    if '+' in clean_s:
        clean_s = clean_s.split('+')[0]
    elif '-' in clean_s and len(clean_s) > 10:
        idx = clean_s.rfind('-')
        if idx > 10:
            clean_s = clean_s[:idx]
            
    try:
        if '.' in clean_s:
            clean_s = clean_s.split('.')[0]
        return datetime.strptime(clean_s, "%Y-%m-%dT%H:%M:%S")
    except Exception:
        try:
            return datetime.strptime(clean_s, "%Y-%m-%d")
        except Exception:
            return None


# ------------------------------------------------------------
# Inventory loading from DB
# ------------------------------------------------------------

def inventory(db_path):
    items = []
    
    settings_dir = db_path.parent / "cr_settings"
    profile_dir = db_path.parent / "cr_cameraprofiles"
    
    conn = sqlite3.connect(db_path)
    conn.text_factory = bytes
    try:
        c = conn.cursor()
        c.execute("""
            SELECT docs.localDocId, docs.fullDocId, docs.winningRevSequence, docs.annotation, 
                   revs.revId, revs.parentRevSequence, revs.content, docs.subtype
            FROM docs
            JOIN revs ON docs.winningRevSequence = revs.sequence
            WHERE docs.type = 'asset'
              AND docs.subtype IN ('preset', 'profile', 'camera_profile')
              AND docs.deleted = 0;
        """)
        
        for localDocId, fullDocId, winningRevSequence, annotation, revId, parentRevSequence, content, subtype in c.fetchall():
            if not content:
                continue
            
            try:
                decoded, _ = unpack_msgpack(content)
            except Exception:
                continue
                
            subtype_str = subtype.decode('utf-8')
            full_doc_id_str = fullDocId.decode('utf-8')
            
            # Retrieve date created
            created = decoded.get('userCreated', '')
            if isinstance(created, bytes):
                created = created.decode('utf-8', errors='replace')
            
            # Retrieve human-readable metadata name/group and match file path
            if subtype_str == 'camera_profile':
                fileName = decoded.get('fileName', '')
                if isinstance(fileName, bytes):
                    fileName = fileName.decode('utf-8', errors='replace')
                name = decoded.get('name', fileName or full_doc_id_str)
                group = '[CAMERA PROFILE]'
                path = profile_dir / fileName if fileName else None
            else:
                name = decoded.get('name', '')
                group = decoded.get('group', '')
                path = settings_dir / f"{full_doc_id_str}.xmp"
                
            if isinstance(name, bytes):
                name = name.decode('utf-8', errors='replace')
            if isinstance(group, bytes):
                group = group.decode('utf-8', errors='replace')
                
            if not name:
                name = full_doc_id_str
                
            kind = 'preset' if subtype_str == 'preset' else 'profile'
            
            items.append({
                "kind": kind,
                "name": name,
                "group": group or "[NO GROUP]",
                "type": subtype_str,
                "uuid": full_doc_id_str,
                "path": str(path) if path and path.exists() else "",
                "created": created or "",
                "localDocId": localDocId,
                "winningRevSequence": winningRevSequence,
                "annotation_hex": annotation.hex() if annotation else None,
                "content_hex": content.hex(),
                "revId": revId.decode('utf-8') if revId else "",
                "parentRevSequence": parentRevSequence,
            })
            
    finally:
        conn.close()
        
    return items


# ------------------------------------------------------------
# Sorting
# ------------------------------------------------------------

def sort_items(items, order):
    if order == 'date_desc':
        # Newest added first, items with missing dates go to the bottom
        return sorted(
            items,
            key=lambda x: (x["created"] != "", x["created"]),
            reverse=True
        )
    elif order == 'date_asc':
        # Oldest added first, items with missing dates go to the bottom
        return sorted(
            items,
            key=lambda x: (x["created"] == "", x["created"])
        )
    else:  # alphabetical
        return sorted(
            items,
            key=lambda x: (
                x["kind"],
                x["group"].lower(),
                x["name"].lower()
            )
        )


# ------------------------------------------------------------
# Display
# ------------------------------------------------------------

def print_item(item, number=None):
    prefix = f"{number:4}. " if number is not None else ""
    kind = "PRESET " if item["kind"] == "preset" else "PROFILE"
    created = item.get("created", "")
    date_str = created[:10] if created else "UNKNOWN   "
    print(
        f"{prefix}{kind:<8} | "
        f"{date_str} | "
        f"{item['name']} "
        f"| {item['group']}"
    )


def show_inventory(items):
    presets = [x for x in items if x["kind"] == "preset"]
    profiles = [x for x in items if x["kind"] == "profile"]

    print("\n==============================================")
    print("LIGHTROOM INVENTORY (LOADED FROM DB)")
    print("==============================================")
    print(f"Presets : {len(presets)}")
    print(f"Profiles: {len(profiles)}")
    print(f"Total   : {len(items)}")
    print("==============================================\n")

    return presets, profiles


def show_preview(items):
    print("SORT PREVIEW (TOP 5 ITEMS):")
    print("----------------------------------------------")
    if not items:
        print("  [No items found]")
    else:
        for i, item in enumerate(items[:5], 1):
            print_item(item, i)
        if len(items) > 5:
            print(f"  ... and {len(items) - 5} more items. (Use Search menu options 1-3 to view all)")
    print("----------------------------------------------")


# ------------------------------------------------------------
# Search
# ------------------------------------------------------------

def search_items(items):
    query = input(
        "\nSearch name/group "
        "(blank = show everything, q = cancel): "
    ).strip()

    if query.lower() == "q":
        return []

    if not query:
        results = items
    else:
        q = query.lower()
        results = [
            x for x in items
            if q in x["name"].lower()
            or q in x["group"].lower()
        ]

    print(f"\nFound {len(results)} item(s):\n")

    for i, item in enumerate(results, 1):
        print_item(item, i)

    return results


# ------------------------------------------------------------
# Selection
# ------------------------------------------------------------

def parse_selection(text, maximum):
    selected = set()

    for part in text.split(","):
        part = part.strip()

        if not part:
            continue

        if "-" in part:
            try:
                a, b = part.split("-", 1)
                a = int(a.strip())
                b = int(b.strip())

                if a > b:
                    a, b = b, a

                for n in range(a, b + 1):
                    if 1 <= n <= maximum:
                        selected.add(n - 1)

            except ValueError:
                pass

        else:
            try:
                n = int(part)

                if 1 <= n <= maximum:
                    selected.add(n - 1)

            except ValueError:
                pass

    return sorted(selected)


def select_items(results):
    if not results:
        print("Nothing to select.")
        return []

    print(
        "\nEnter item numbers separated by commas or ranges."
        "\nExamples:"
        "\n  1,4,7"
        "\n  1-20"
        "\n  1-10,25,40-50"
        "\n"
    )

    text = input("Selection (q = cancel): ").strip()

    if text.lower() == "q":
        return []

    indexes = parse_selection(text, len(results))
    selected = [results[i] for i in indexes]

    print(f"\nSelected {len(selected)} item(s):\n")

    for item in selected:
        print_item(item)

    return selected


# ------------------------------------------------------------
# Backup / removal
# ------------------------------------------------------------

def create_backup():
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup = BACKUP_ROOT / timestamp

    (backup / "presets").mkdir(parents=True, exist_ok=True)
    (backup / "profiles").mkdir(parents=True, exist_ok=True)

    return backup


def remove_items(items, db_path):
    if not items:
        print("Nothing selected.")
        return

    print("\n==============================================")
    print("DRY RUN / REMOVAL REVIEW")
    print("==============================================")

    for item in items:
        print_item(item)

    print(f"\nTOTAL: {len(items)} item(s)")
    print("\nNothing has been changed yet.")

    confirm = input(
        '\nType DELETE to move these items into a backup: '
    ).strip()

    if confirm != "DELETE":
        print("\nCancelled. Nothing changed.")
        return

    backup = create_backup()
    db_backup_file = backup / "db_backup.json"
    
    db_metadata = []
    moved = []

    conn = sqlite3.connect(db_path)
    try:
        c = conn.cursor()
        c.execute("BEGIN TRANSACTION;")
        
        for item in items:
            # Add database record metadata for restore functionality
            meta = {
                "localDocId": item["localDocId"],
                "fullDocId": item["uuid"],
                "winningRevSequence": item["winningRevSequence"],
                "annotation_hex": item["annotation_hex"],
                "type": "asset",
                "subtype": item["type"],
                "revId": item["revId"],
                "parentRevSequence": item["parentRevSequence"],
                "content_hex": item["content_hex"],
            }
            db_metadata.append(meta)

            # Generate new revision UUID for sync engine
            new_rev_id = uuid.uuid4().hex

            # Mark document as deleted in docs table
            c.execute("UPDATE docs SET deleted = 1 WHERE localDocId = ?;", (item["localDocId"],))

            # Mark document as deleted in revs table and insert MessagePack tombstone
            c.execute("""
                UPDATE revs 
                SET deleted = 1, revId = ?, content = ? 
                WHERE sequence = ?;
            """, (new_rev_id, TOMBSTONE, item["winningRevSequence"]))

            # Move physical files if present
            if item["path"]:
                source = Path(item["path"])
                if source.exists():
                    if item["kind"] == "preset":
                        destination = backup / "presets" / source.name
                    else:
                        destination = backup / "profiles" / source.name
                    shutil.move(str(source), str(destination))
                    item["backup_path"] = str(destination)
                else:
                    item["backup_path"] = ""
            else:
                item["backup_path"] = ""

            moved.append(item)

        conn.commit()

        # Save DB records to metadata file
        with db_backup_file.open("w", encoding="utf-8") as f:
            json.dump(db_metadata, f, indent=2)

    except Exception as e:
        conn.rollback()
        print(f"\nERROR modifying catalog: {e}")
        print("Database transaction rolled back. No files were removed.")
        sys.exit(1)
    finally:
        conn.close()

    print("\n==============================================")
    print("DONE")
    print("==============================================")
    print(f"Moved {len(moved)} item(s) to:")
    print(backup)
    print("\nDatabase backup metadata saved in:")
    print(db_backup_file)
    print("\nOpen Lightroom and allow it to sync.")
    print("Keep this backup until you have confirmed everything is correct.")


# ------------------------------------------------------------
# Restore
# ------------------------------------------------------------

def restore(db_path):
    if not BACKUP_ROOT.exists():
        print("\nNo Lightroom backups found.")
        return

    backups = sorted(
        [x for x in BACKUP_ROOT.iterdir() if x.is_dir()],
        reverse=True
    )

    if not backups:
        print("\nNo Lightroom backups found.")
        return

    print("\nAVAILABLE BACKUPS:\n")

    for i, backup in enumerate(backups, 1):
        print(f"{i}. {backup.name}")

    choice = input("\nChoose backup (q = cancel): ").strip()

    if choice.lower() == "q":
        return

    try:
        backup = backups[int(choice) - 1]
    except Exception:
        print("Invalid selection.")
        return

    db_backup_file = backup / "db_backup.json"
    if not db_backup_file.exists():
        print(f"\nERROR: Backup metadata file not found: {db_backup_file}")
        return

    with db_backup_file.open("r", encoding="utf-8") as f:
        db_metadata = json.load(f)

    print(f"\nRestoring from:\n{backup}\n")

    restored = 0
    conn = sqlite3.connect(db_path)
    try:
        c = conn.cursor()
        c.execute("BEGIN TRANSACTION;")
        
        for meta in db_metadata:
            localDocId = meta["localDocId"]
            fullDocId = meta["fullDocId"]
            winningRevSequence = meta["winningRevSequence"]
            annotation = bytes.fromhex(meta["annotation_hex"]) if meta["annotation_hex"] else None
            revId = meta["revId"]
            content = bytes.fromhex(meta["content_hex"])
            subtype_str = meta["subtype"]
            kind = 'preset' if subtype_str == 'preset' else 'profile'
            
            # Revert deleted status in database
            c.execute("""
                UPDATE docs 
                SET deleted = 0, annotation = ? 
                WHERE localDocId = ?;
            """, (annotation, localDocId))
            
            c.execute("""
                UPDATE revs 
                SET deleted = 0, revId = ?, content = ? 
                WHERE sequence = ?;
            """, (revId, content, winningRevSequence))
            
            # Move physical files back
            backup_subdir = "presets" if kind == "preset" else "profiles"
            
            if subtype_str == 'camera_profile':
                decoded, _ = unpack_msgpack(content)
                fileName = decoded.get('fileName', '')
                if isinstance(fileName, bytes):
                    fileName = fileName.decode('utf-8', errors='replace')
                filename = fileName
                dest_dir = db_path.parent / "cr_cameraprofiles"
            else:
                filename = f"{fullDocId}.xmp"
                dest_dir = db_path.parent / "cr_settings"

            source_file = backup / backup_subdir / filename
            dest_file = dest_dir / filename

            if source_file.exists():
                if dest_file.exists():
                    print(f"SKIP - already exists on disk: {filename}")
                else:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(source_file), str(dest_file))
                    print(f"Restored file: {filename}")

            restored += 1

        conn.commit()
        print(f"\nSuccessfully restored {restored} database records and files.")
        
    except Exception as e:
        conn.rollback()
        print(f"\nERROR restoring catalog: {e}")
        print("Database transaction rolled back.")
    finally:
        conn.close()


# ------------------------------------------------------------
# Main menu
# ------------------------------------------------------------

def main():
    if lightroom_running():
        print("\nIMPORTANT:")
        print("Lightroom is currently running.")
        print("Quit Lightroom before using this manager.")
        sys.exit(1)

    library = find_library()
    db_path = get_db_path(library)

    print("\n==============================================")
    print("LIGHTROOM PRESET / PROFILE MANAGER")
    print("==============================================")
    print("\n!!! WARNING & DISCLAIMER !!!")
    print("This utility directly modifies your Lightroom catalog database.")
    print("You are solely responsible for any catalog corruption or data loss.")
    print("Always ensure you have a backup of your photos and catalog.")
    print("==============================================\n")
    print(f"Library: {library}")
    print(f"Catalog: {db_path}")

    # Set default sorting
    sort_order = 'alphabetical'

    items = inventory(db_path)
    sorted_items = sort_items(items, sort_order)
    presets, profiles = show_inventory(sorted_items)
    show_preview(sorted_items)

    while True:
        sort_label = "Alphabetical"
        if sort_order == "date_desc":
            sort_label = "Date Added (Newest First)"
        elif sort_order == "date_asc":
            sort_label = "Date Added (Oldest First)"

        print("\nMENU")
        print("----------------------------------------------")
        print("1. Search presets")
        print("2. Search profiles")
        print("3. Search everything")
        print("4. Restore a previous backup")
        print("5. Refresh inventory")
        print(f"6. Change sort order (Current: {sort_label})")
        print("7. Delete items added in the last X hours")
        print("Q. Quit")
        print("----------------------------------------------")

        choice = input("Choice: ").strip().lower()

        if choice == "1":
            results = search_items(presets)
            if results:
                selected = select_items(results)
                if selected:
                    remove_items(selected, db_path)
                    # Refresh inventory after removing
                    items = inventory(db_path)
                    sorted_items = sort_items(items, sort_order)
                    presets, profiles = show_inventory(sorted_items)
                    show_preview(sorted_items)

        elif choice == "2":
            results = search_items(profiles)
            if results:
                selected = select_items(results)
                if selected:
                    remove_items(selected, db_path)
                    # Refresh inventory after removing
                    items = inventory(db_path)
                    sorted_items = sort_items(items, sort_order)
                    presets, profiles = show_inventory(sorted_items)
                    show_preview(sorted_items)

        elif choice == "3":
            results = search_items(sorted_items)
            if results:
                selected = select_items(results)
                if selected:
                    remove_items(selected, db_path)
                    # Refresh inventory after removing
                    items = inventory(db_path)
                    sorted_items = sort_items(items, sort_order)
                    presets, profiles = show_inventory(sorted_items)
                    show_preview(sorted_items)

        elif choice == "4":
            restore(db_path)
            # Refresh inventory after restoring
            items = inventory(db_path)
            sorted_items = sort_items(items, sort_order)
            presets, profiles = show_inventory(sorted_items)
            show_preview(sorted_items)

        elif choice == "5":
            items = inventory(db_path)
            sorted_items = sort_items(items, sort_order)
            presets, profiles = show_inventory(sorted_items)
            show_preview(sorted_items)

        elif choice == "6":
            if sort_order == 'alphabetical':
                sort_order = 'date_desc'
            elif sort_order == 'date_desc':
                sort_order = 'date_asc'
            else:
                sort_order = 'alphabetical'
            sorted_items = sort_items(items, sort_order)
            presets, profiles = show_inventory(sorted_items)
            show_preview(sorted_items)

        elif choice == "7":
            hours_str = input("\nEnter hours limit (e.g. 12, 24, blank = cancel): ").strip()
            if not hours_str:
                continue
            try:
                hours = float(hours_str)
                if hours <= 0:
                    print("Please enter a positive number of hours.")
                    continue
            except ValueError:
                print("Invalid number of hours.")
                continue

            current_utc = datetime.utcnow()
            limit_time = current_utc - timedelta(hours=hours)

            recent_items = []
            for item in sorted_items:
                created_str = item.get("created", "")
                if created_str:
                    dt = parse_iso_datetime(created_str)
                    if dt and dt > limit_time:
                        recent_items.append(item)

            if not recent_items:
                print(f"\nNo items found added in the last {hours} hour(s).")
                continue

            print(f"\nFound {len(recent_items)} item(s) added in the last {hours} hour(s):\n")
            for i, item in enumerate(recent_items, 1):
                print_item(item, i)

            remove_items(recent_items, db_path)
            # Refresh inventory after removing
            items = inventory(db_path)
            sorted_items = sort_items(items, sort_order)
            presets, profiles = show_inventory(sorted_items)
            show_preview(sorted_items)

        elif choice == "q":
            print("\nGoodbye.")
            break

        else:
            print("Invalid choice.")


if __name__ == "__main__":
    main()
