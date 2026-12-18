#!/usr/bin/env python3
"""Show or change the MQTT TLS flag of a Granary 2 Vision (PLAF205) feeder, in a copy of its settings database.

Out of the box the Granary 2 Vision talks MQTT over TLS on port 8883 and trusts only Petlibro's own
certificate authority, so it cannot connect to a local broker. Its firmware (af205.bin) decides
this from one byte: TLS is on when byte 0x10 of the CERT setting (setting id 9, 88 bytes) is not
zero. With that byte at 0 the feeder connects with plain MQTT on port 1883 like the other
Petlibro feeders, and Petlibro Local can take it from there. The byte survives reboots.

The settings live in the SQLite database /oem/database/device_params_new.db on the feeder. This
script never talks to the feeder: copy that file off it (you need a root shell on the feeder),
run this script on the copy, copy the file back and reboot the feeder. Keep the original copy.

The database layout was not seen directly, only the firmware's code that reads it, so the script
looks for the CERT row instead of assuming table and column names. It refuses to write unless it
finds exactly one 88-byte CERT value.

    python3 tools/af205_tls_flag.py device_params_new.db            # show what it finds
    python3 tools/af205_tls_flag.py device_params_new.db --set 0    # dry run: what would change
    python3 tools/af205_tls_flag.py device_params_new.db --set 0 --yes   # write (makes a .bak first)

--set 1 turns TLS back on (or copy your original file back). Requires Python 3.9+, no extra
packages. Details: docs/devices.md, "Granary 2 Vision".
"""
import argparse
import hashlib
import os
import sqlite3
import sys
import time

CERT_ID = 9
CERT_KEY = "CERT"
CERT_SIZE = 88
TLS_OFFSET = 0x10


def _hex(blob: bytes, length: int = 0x20) -> str:
    rows = []
    for off in range(0, min(len(blob), length), 16):
        chunk = blob[off:off + 16]
        rows.append("  %04x  %s" % (off, " ".join("%02x" % b for b in chunk)))
    return "\n".join(rows)


def find_cert_rows(conn: sqlite3.Connection) -> list[dict]:
    """Rows that look like the CERT setting: a row naming it ("CERT", or id 9 with an 88-byte
    value) and a BLOB long enough to hold the flag. Rows naming "CERT" win over id-only ones."""
    by_key, by_id = [], []
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for table in tables:
        quoted = '"%s"' % table.replace('"', '""')
        try:
            cur = conn.execute("SELECT rowid, * FROM %s" % quoted)
        except sqlite3.OperationalError:
            continue   # WITHOUT ROWID tables: not supported, reported below if nothing is found
        cols = [d[0] for d in cur.description][1:]
        for row in cur:
            rowid, values = row[0], row[1:]
            named_key = any(isinstance(v, str) and v.strip().upper() == CERT_KEY for v in values)
            named_id = any(isinstance(v, int) and not isinstance(v, bool) and v == CERT_ID for v in values)
            for col, val in zip(cols, values):
                if not isinstance(val, bytes) or len(val) <= TLS_OFFSET:
                    continue
                hit = {"table": table, "rowid": rowid, "column": col, "blob": val}
                if named_key:
                    by_key.append(hit)
                elif named_id and len(val) == CERT_SIZE:
                    by_id.append(hit)
    return by_key or by_id


def md5_of(path: str) -> str:
    """The same checksum as md5sum on the feeder, to check a copy arrived whole."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _remove_created(paths: set, db: str) -> None:
    for p in (db + "-wal", db + "-shm"):
        if p not in paths and os.path.exists(p) and os.path.getsize(p) in (0, 32768):
            try:
                os.remove(p)
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db", help="a copy of /oem/database/device_params_new.db from the feeder")
    ap.add_argument("--set", type=int, choices=(0, 1), help="0 = plain MQTT on 1883, 1 = TLS on 8883")
    ap.add_argument("--yes", action="store_true", help="really write (without it --set is a dry run)")
    args = ap.parse_args()

    if not os.path.isfile(args.db):
        print("No such file: %s" % args.db)
        return 2
    # Only a log that was already there and has something in it counts: opening a WAL
    # database makes SQLite create empty -wal and -shm files, removed again below.
    existed = {p for p in (args.db + "-wal", args.db + "-shm") if os.path.exists(p)}
    has_wal = os.path.exists(args.db + "-wal") and os.path.getsize(args.db + "-wal") > 0
    mode = "rw" if args.set is not None and args.yes else "ro"
    print("File: %s, %d bytes, md5 %s" % (args.db, os.path.getsize(args.db), md5_of(args.db)))
    try:
        conn = sqlite3.connect("file:%s?mode=%s" % (args.db, mode), uri=True)
        # A copy taken while the feeder was writing to it can be half old, half new.
        check = [r[0] for r in conn.execute("PRAGMA integrity_check")]
        rows = find_cert_rows(conn)
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
    except sqlite3.DatabaseError as exc:
        print("Could not read %s as an SQLite database: %s" % (args.db, exc))
        print("If it is a copy, it may be incomplete or taken mid-write: copy it off the feeder again.")
        return 2
    if check != ["ok"]:
        print("The database is damaged (SQLite integrity check: %s)." % "; ".join(check[:3]))
        print("If it is a copy, it may have been taken while the feeder was writing: copy it again.")
        if args.set is not None:
            print("Nothing is written.")
        return 2
    print("Integrity check: ok")
    if journal == "wal":
        # Recent changes may sit in the -wal file next to the database, not in it.
        print("Note: this database uses a write-ahead log (%s-wal). %s" % (
            os.path.basename(args.db),
            "It was found next to the file and is read together with it." if has_wal else
            "No -wal file is next to it. If the feeder had one, copy it here too, with the same name."))

    if not rows:
        print("No CERT setting found (looked for a row naming \"CERT\", or id 9 with an 88-byte value).")
        if journal == "wal" and not has_wal:
            print("It may be in the feeder's -wal file: copy device_params_new.db-wal here too and try again.")
        print("Tables in this file:")
        for (name, sql) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"):
            print("  %s: %s" % (name, sql))
        return 1

    for i, r in enumerate(rows, 1):
        flag = r["blob"][TLS_OFFSET]
        print("Candidate %d: table %s, row %s, column %s, %d bytes" % (i, r["table"], r["rowid"], r["column"], len(r["blob"])))
        print(_hex(r["blob"]))
        print("  byte 0x10 = %d -> %s" % (flag, "TLS on (port 8883)" if flag else "TLS off (plain MQTT on 1883)"))

    if args.set is None:
        return 0
    if len(rows) != 1:
        print("More than one candidate, so nothing is written. Please open an issue with the output above.")
        return 1
    row = rows[0]
    if len(row["blob"]) != CERT_SIZE:
        print("The CERT value is %d bytes, not the %d the firmware uses, so nothing is written." % (len(row["blob"]), CERT_SIZE))
        return 1
    current = row["blob"][TLS_OFFSET]
    if bool(current) == bool(args.set):
        print("Byte 0x10 already means %s; nothing to change." % ("TLS on" if current else "TLS off"))
        return 0
    new_blob = bytearray(row["blob"])
    new_blob[TLS_OFFSET] = args.set
    if not args.yes:
        print("Dry run: would set byte 0x10 from %d to %d. Add --yes to write." % (current, args.set))
        return 0

    # A complete, standalone copy (SQLite's backup also takes what is still in the -wal file).
    backup = "%s.bak-%s" % (args.db, time.strftime("%Y%m%d-%H%M%S"))
    with sqlite3.connect(backup) as dest:
        conn.backup(dest)
    dest.close()
    with conn:
        quoted_t = '"%s"' % row["table"].replace('"', '""')
        quoted_c = '"%s"' % row["column"].replace('"', '""')
        n = conn.execute("UPDATE %s SET %s = ? WHERE rowid = ? AND %s = ?" % (quoted_t, quoted_c, quoted_c),
                         (bytes(new_blob), row["rowid"], row["blob"])).rowcount
    if n != 1:
        print("The row changed while writing; nothing was written. The backup is %s." % backup)
        return 1
    if journal == "wal":
        # Fold the log into the file, so the one file holds everything.
        # Its mode stays as it was; only the contents move into the file.
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    # Check what was written, then remove the empty log files SQLite leaves (or makes) here.
    with sqlite3.connect("file:%s?mode=ro" % args.db, uri=True) as after:
        ok = [r[0] for r in after.execute("PRAGMA integrity_check")] == ["ok"]
        still = [r["blob"][TLS_OFFSET] for r in find_cert_rows(after)]
    after.close()
    for leftover in (args.db + "-wal", args.db + "-shm"):
        if os.path.exists(leftover) and (os.path.getsize(leftover) == 0
                                         or (leftover.endswith("-shm") and not os.path.exists(args.db + "-wal"))):
            os.remove(leftover)
    if not ok or still != [args.set]:
        print("The written file did not check out (integrity %s, byte 0x10 now %s). Use the backup %s."
              % ("ok" if ok else "FAILED", still, backup))
        return 1
    print("Byte 0x10 set from %d to %d. Original kept as %s (a complete copy)." % (current, args.set, backup))
    print("The changed file's md5 is %s: after copying it to the feeder, md5sum there must show the same."
          % md5_of(args.db))
    print("Copy %s back to /oem/database/device_params_new.db on the feeder and reboot it." % os.path.basename(args.db))
    if journal == "wal" or has_wal:
        print("IMPORTANT: when you put it back, delete the feeder's device_params_new.db-wal and -shm files at the")
        print("same time (see the guide), or they can undo this change.")
    return 0


def _main() -> int:
    import atexit
    db = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    if db:
        before = {p for p in (db + "-wal", db + "-shm") if os.path.exists(p)}
        atexit.register(_remove_created, before, db)
    return main()


if __name__ == "__main__":
    sys.exit(_main())
