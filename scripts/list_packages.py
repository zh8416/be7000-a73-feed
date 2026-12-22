#!/usr/bin/env python3
"""List OpenWrt packages to compile, supporting all / incremental / regex modes."""
import argparse
import glob
import os
import re
import subprocess

EXCLUDE = {"base-files", "kernel", "toolchain", "linux-libc-headers", "libc", "libgcc"}


def discover_packages(root="."):
    pkgs = set()
    roots = [os.path.join(root, "package")]
    roots += glob.glob(os.path.join(root, "package", "feeds", "*"))
    for base in roots:
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=True):
            if "Makefile" not in filenames:
                continue
            # Avoid traversing into nested feeds link loops
            dirnames[:] = [d for d in dirnames if not (d == "feeds" and dirpath.endswith("package"))]
            txt = open(os.path.join(dirpath, "Makefile"), errors="replace").read()
            for m in re.finditer(r"^\s*define\s+Package/([A-Za-z0-9_.+-]+)\s*$", txt, re.M):
                pkgs.add(m.group(1))
            for m in re.finditer(r"\bBuildPackage,([A-Za-z0-9_.+-]+)", txt):
                pkgs.add(m.group(1))
    return sorted(p for p in pkgs if p not in EXCLUDE)


def changed_files(days):
    out = subprocess.check_output(
        ["git", "log", "--since=%d days ago" % days, "--name-only", "--pretty=format:"],
        text=True, errors="replace")
    return [l.strip() for l in out.splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["all", "incremental", "regex"], default="incremental")
    ap.add_argument("--pattern", default="")
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--out", default="pkgs.txt")
    args = ap.parse_args()

    all_pkgs = discover_packages()
    if args.mode == "all":
        selected = all_pkgs
    elif args.mode == "regex":
        rx = re.compile(args.pattern or ".*")
        selected = [p for p in all_pkgs if rx.search(p)]
    else:
        files = changed_files(args.days)
        paths = set()
        for f in files:
            parts = f.split("/")
            # Typical paths: package/foo/Makefile, feeds/luci/applications/foo/Makefile
            for i, part in enumerate(parts):
                if part in ("package", "applications", "net", "system", "utils", "libs", "kernel", "services", "language", "themes", "admin", "modules"):
                    if i + 1 < len(parts):
                        paths.add(parts[i + 1])
        selected = [p for p in all_pkgs if p in paths or any(p.startswith(d + "-") for d in paths)]
        if not selected:
            selected = all_pkgs[:50]
    with open(args.out, "w") as f:
        f.write("\n".join(sorted(set(selected))) + "\n")
    print("mode=%s total=%d selected=%d" % (args.mode, len(all_pkgs), len(set(selected))))


if __name__ == "__main__":
    main()
