#!/usr/bin/env python3
"""Enumerate OpenWrt package directories under package/ and split into balanced shards."""
import argparse
import hashlib
import json
import os
import re

EXCLUDE = {"base-files", "kernel", "toolchain", "linux-libc-headers", "libc", "libgcc"}

# Heavy packages that dominate build time; spread them across different shards.
HEAVY = (
    "rust", "golang", "llvm", "clang", "qt6", "qt5", "mariadb", "icu",
    "boost", "glib2", "node", "python3", "php", "gcc", "binutils",
)


def discover(root="."):
    pkg_root = os.path.join(root, "package")
    result = []
    candidates = [pkg_root]
    feeds_dir = os.path.join(pkg_root, "feeds")
    if os.path.isdir(feeds_dir):
        for feed in sorted(os.listdir(feeds_dir)):
            p = os.path.join(feeds_dir, feed)
            if os.path.isdir(p) and not os.path.islink(p):
                candidates.append(p)
            elif os.path.islink(p):
                candidates.append(p)
    seen = set()
    for base in candidates:
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            d = os.path.join(base, name)
            if name.startswith(".") or name in EXCLUDE:
                continue
            if not os.path.isdir(d) or not os.path.isfile(os.path.join(d, "Makefile")):
                continue
            rel = os.path.relpath(d, pkg_root).replace(os.sep, "/")
            if rel in seen:
                continue
            seen.add(rel)
            result.append(rel)
    return result


def shard_key(rel):
    name = rel.rsplit("/", 1)[-1]
    heavy = any(h in name for h in HEAVY)
    bucket = hashlib.sha256(rel.encode()).hexdigest()
    return (0 if heavy else 1, bucket)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--mode", choices=["all", "regex", "incremental"], default="all")
    ap.add_argument("--pattern", default="")
    ap.add_argument("--days", default="1")
    ap.add_argument("--shards", type=int, default=6)
    ap.add_argument("--out-dir", default="shards")
    args = ap.parse_args()

    pkgs = discover(args.root)
    if args.mode == "regex" and args.pattern:
        rx = re.compile(args.pattern)
        pkgs = [p for p in pkgs if rx.search(p)]
    elif args.mode == "incremental":
        import subprocess
        out = subprocess.check_output(
            ["git", "log", "--since=%s days ago" % args.days, "--name-only", "--pretty=format:"],
            cwd=args.root, text=True, errors="replace")
        touched = set()
        for line in out.splitlines():
            parts = line.strip().split("/")
            for i, part in enumerate(parts):
                if part in ("package", "applications", "net", "system", "utils", "libs",
                            "kernel", "services", "language", "themes", "admin", "modules"):
                    if i + 1 < len(parts):
                        touched.add(parts[i + 1])
        pkgs = [p for p in pkgs if p.rsplit("/", 1)[-1] in touched]
        if not pkgs:
            pkgs = discover(args.root)

    # Interleave heavy items with regular ones, then distribute round-robin.
    heavy = sorted([p for p in pkgs if shard_key(p)[0] == 0])
    normal = sorted([p for p in pkgs if shard_key(p)[0] == 1])
    ordered = []
    for i in range(max(len(heavy), len(normal))):
        if i < len(heavy):
            ordered.append(heavy[i])
        if i < len(normal):
            ordered.append(normal[i])

    os.makedirs(args.out_dir, exist_ok=True)
    groups = [[] for _ in range(args.shards)]
    for idx, p in enumerate(ordered):
        groups[idx % args.shards].append(p)
    for i, g in enumerate(groups):
        with open(os.path.join(args.out_dir, "shard-%d.txt" % i), "w") as f:
            f.write("\n".join(g) + "\n")
    with open(os.path.join(args.out_dir, "matrix.json"), "w") as f:
        json.dump({"include": [{"shard": i, "count": len(g)} for i, g in enumerate(groups)]}, f)
    print("total=%d shards=%d counts=%s" % (len(pkgs), args.shards, [len(g) for g in groups]))


if __name__ == "__main__":
    main()
