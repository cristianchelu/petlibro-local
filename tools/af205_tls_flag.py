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
import shutil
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db", help="a copy of /oem/database/device_params_new.db from the feeder")
    ap.add_argument("--set", type=int, choices=(0, 1), help="0 = plain MQTT on 1883, 1 = TLS on 8883")
    ap.add_argument("--yes", action="store_true", help="really write (without it --set is a dry run)")
    args = ap.parse_args()

    mode = "rw" if args.set is not None and args.yes else "ro"
    try:
        conn = sqlite3.connect("file:%s?mode=%s" % (args.db, mode), uri=True)
        rows = find_cert_rows(conn)
    except sqlite3.DatabaseError as exc:
        print("Could not read %s as an SQLite database: %s" % (args.db, exc))
        return 2

    if not rows:
        print("No CERT setting found (looked for a row naming \"CERT\", or id 9 with an 88-byte value).")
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

    backup = "%s.bak-%s" % (args.db, time.strftime("%Y%m%d-%H%M%S"))
    conn.close()
    shutil.copy2(args.db, backup)
    conn = sqlite3.connect(args.db)
    with conn:
        quoted_t = '"%s"' % row["table"].replace('"', '""')
        quoted_c = '"%s"' % row["column"].replace('"', '""')
        n = conn.execute("UPDATE %s SET %s = ? WHERE rowid = ? AND %s = ?" % (quoted_t, quoted_c, quoted_c),
                         (bytes(new_blob), row["rowid"], row["blob"])).rowcount
    if n != 1:
        print("The row changed while writing; nothing was written. The backup is %s." % backup)
        return 1
    print("Byte 0x10 set from %d to %d. Original kept as %s." % (current, args.set, backup))
    print("Copy the file back to /oem/database/device_params_new.db on the feeder and reboot it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
