"""Pull queued Delta 11 run packages, verify them, publish locally, then ack.

Only Python's standard library is used.  The bridge remains responsible for
authentication and transport access; this program does not alter its binding.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
import zipfile


class PackageError(ValueError):
    """A package or its local destination failed verification."""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def valid_run_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value):
        raise PackageError("invalid run_id")
    return relative_name(value)


def relative_name(value):
    """Reject aliases and Windows special paths before creating any files."""
    if not isinstance(value, str) or not value or "\\" in value:
        raise PackageError("invalid relative file name")
    parts = value.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL", *("COM" + str(i) for i in range(1, 10)),
                *("LPT" + str(i) for i in range(1, 10))}
    if any(not p or p in (".", "..") or p.endswith((".", " "))
           or any(ord(c) < 32 or c in '<>:"|?*' for c in p)
           or p.split(".", 1)[0].upper() in reserved for p in parts):
        raise PackageError("unsafe or ambiguous file name")
    return value


def json_object(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise PackageError("duplicate JSON key")
            result[key] = value
        return result

    def invalid_constant(_):
        raise PackageError("non-finite JSON number")

    try:
        return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid_constant)
    except (ValueError, UnicodeError) as error:
        raise PackageError("invalid JSON") from error


def manifest_files(data, run_id):
    manifest = json_object(data)
    if (not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int
            or manifest["schema_version"] != 1 or manifest.get("run_id") != run_id
            or manifest.get("data_kind") not in ("mock", "real")
            or not isinstance(manifest.get("files"), list)):
        raise PackageError("invalid manifest identity/schema")
    files, names = {}, set()
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256", "bytes"}:
            raise PackageError("invalid manifest files entry")
        name = relative_name(entry["path"])
        if name == "manifest.json" or name.casefold() in names:
            raise PackageError("duplicate or self-listed manifest file")
        names.add(name.casefold())
        digest, size = entry["sha256"], entry["bytes"]
        if digest is None and size is None:
            if not name.startswith("images/"):
                raise PackageError("only unavailable image slots may be null")
        elif (not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
              or type(size) is not int or size < 0):
            raise PackageError("invalid manifest hash/size")
        files[name] = entry
    if "focus/focus_index.json" not in files or files["focus/focus_index.json"]["sha256"] is None:
        raise PackageError("missing focus index")
    return files


def expected_directories(files):
    result = {"images", "focus"}
    for name, entry in files.items():
        if entry["sha256"] is not None:
            result.update(p.as_posix() for p in PurePosixPath(name).parents if p.as_posix() != ".")
    return result


def is_link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def verify_directory(directory, run_id):
    if not directory.is_dir() or is_link(directory):
        raise PackageError("destination is not a regular directory")
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file() or is_link(manifest_path):
        raise PackageError("missing/linked manifest")
    files = manifest_files(manifest_path.read_bytes(), run_id)
    actual_files, actual_dirs = set(), set()
    for base, dirs, names in os.walk(directory, followlinks=False):
        for name in dirs + names:
            path = Path(base) / name
            if is_link(path):
                raise PackageError("linked/reparse entry is forbidden")
            relative = path.relative_to(directory).as_posix()
            relative_name(relative)
            if path.is_dir():
                actual_dirs.add(relative)
            elif path.is_file():
                actual_files.add(relative)
            else:
                raise PackageError("non-regular package entry")
    expected_files = {"manifest.json"} | {name for name, item in files.items() if item["sha256"] is not None}
    if actual_files != expected_files or actual_dirs != expected_directories(files):
        raise PackageError("package files/directories do not exactly match manifest")
    for name, entry in files.items():
        if entry["sha256"] is not None:
            data = (directory / name).read_bytes()
            if len(data) != entry["bytes"] or sha256(data) != entry["sha256"]:
                raise PackageError("manifest hash/size mismatch: " + name)
    return files


def canonical_zip(directory):
    """The v1 bridge's exact sorted, uncompressed, fixed-metadata ZIP format."""
    entries = {}
    for path in directory.rglob("*"):
        name = path.relative_to(directory).as_posix()
        entries[name + "/" if path.is_dir() else name] = path
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = ((0o40755 << 16) | 0x10) if name.endswith("/") else 0o100644 << 16
            archive.writestr(info, b"" if name.endswith("/") else entries[name].read_bytes())
    return output.getvalue()


def extract_verified(data, directory, run_id):
    """Validate ZIP names/types first; never use ZipFile.extractall()."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members, folded = {}, set()
        for info in archive.infolist():
            name = relative_name(info.filename[:-1] if info.is_dir() else info.filename)
            if name.casefold() in folded:
                raise PackageError("duplicate ZIP path")
            folded.add(name.casefold())
            mode = info.external_attr >> 16
            if stat.S_IFMT(mode) not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG):
                raise PackageError("non-regular ZIP member")
            if info.flag_bits & 1:
                raise PackageError("encrypted ZIP member")
            members[name] = info
        manifest_info = members.get("manifest.json")
        if manifest_info is None or manifest_info.is_dir():
            raise PackageError("missing ZIP manifest")
        files = manifest_files(archive.read(manifest_info), run_id)
        dirs = expected_directories(files)
        names = {"manifest.json"} | {name for name, item in files.items() if item["sha256"] is not None}
        if set(members) != names | dirs or any(members[name].is_dir() != (name in dirs) for name in members):
            raise PackageError("ZIP members do not exactly match manifest")
        for name in sorted(dirs, key=lambda item: (item.count("/"), item)):
            (directory / name).mkdir()
        for name in sorted(names):
            with archive.open(members[name]) as source, (directory / name).open("xb") as target:
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
    verify_directory(directory, run_id)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PackageError("bridge redirects are not accepted")


class BridgeClient:
    def __init__(self, base):
        parsed = urlsplit(base)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
            raise PackageError("--bridge must be an http(s) base URL")
        self.base = base.rstrip("/")
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(self, path, payload=None):
        headers = {}
        if payload is not None:
            state = json_object(self.request("/api/state"))
            token = state.get("csrf_token") if isinstance(state, dict) else None
            if not isinstance(token, str) or not token:
                raise PackageError("bridge did not supply a session token")
            headers = {"Content-Type": "application/json", "X-MCV-Token": token, "Origin": self.base}
        request = Request(self.base + path, data=None if payload is None else json.dumps(payload).encode("utf-8"), headers=headers)
        try:
            with self.opener.open(request, timeout=30) as response:
                return response.read()
        except HTTPError as error:
            raise PackageError("bridge returned HTTP " + str(error.code)) from error
        except URLError as error:
            raise PackageError("bridge connection failed") from error

    def ack(self, run_id, digest, destination):
        result = json_object(self.request("/api/dataset/ack", {
            "run_id": run_id, "zip_sha256": digest, "remote_path": str(destination),
        }))
        if not isinstance(result, dict) or result.get("state") != "uploaded":
            raise PackageError("bridge did not confirm uploaded state")


def pull_one(client, package, dest):
    if not isinstance(package, dict) or set(package) != {"run_id", "zip_bytes", "zip_sha256"}:
        raise PackageError("invalid packages entry")
    run_id = valid_run_id(package["run_id"])
    digest, size = package["zip_sha256"], package["zip_bytes"]
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest) or type(size) is not int or size <= 0:
        raise PackageError("invalid package digest/size")
    final = dest / run_id
    if final.exists() or final.is_symlink():
        verify_directory(final, run_id)
        existing = canonical_zip(final)
        if len(existing) != size or sha256(existing) != digest:
            raise PackageError("existing destination differs from queued package")
        client.ack(run_id, digest, final)
        return "already_present_acked"
    data = client.request("/api/dataset/package/" + quote(run_id, safe=""))
    if len(data) != size or sha256(data) != digest:
        raise PackageError("ZIP sha256/size mismatch; not acknowledged")
    temporary = dest / (".tmp-" + run_id)
    temporary.mkdir()  # Existing data is never removed or overwritten.
    try:
        extract_verified(data, temporary, run_id)
        if final.exists() or final.is_symlink():
            raise PackageError("destination appeared during transfer")
        temporary.rename(final)
    finally:
        # Only the directory created by this invocation can be removed.
        if temporary.exists() and not is_link(temporary) and temporary.resolve().parent == dest:
            shutil.rmtree(temporary)
    client.ack(run_id, digest, final)
    return "downloaded_verified_acked"


def pull(client, dest, output=print):
    dest = Path(dest).expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)
    packages = json_object(client.request("/api/dataset/packages"))
    if not isinstance(packages, list):
        raise PackageError("packages response must be an array")
    failed = False
    for package in packages:
        run_id = package.get("run_id") if isinstance(package, dict) else None
        try:
            result = pull_one(client, package, dest)
            record = {"run_id": run_id, "result": result}
        except Exception as error:
            # A transport/decoder failure belongs to this package; keep pulling.
            failed = True
            record = {"run_id": run_id, "result": "failed", "error": str(error)}
        output(json.dumps(record, ensure_ascii=False))
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", required=True, help="Bridge base URL")
    parser.add_argument("--dest", default=os.environ.get("MCV_DATASET_DIR"), help="Dataset directory (or MCV_DATASET_DIR)")
    parser.add_argument("--once", action="store_true", help="Run once and exit (the default)")
    args = parser.parse_args(argv)
    if not args.dest or not args.dest.strip():
        parser.error("--dest or MCV_DATASET_DIR is required")
    try:
        return pull(BridgeClient(args.bridge), args.dest)
    except Exception as error:
        print(json.dumps({"result": "failed", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
