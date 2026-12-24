"""Saves each quote request as one folder: record.json plus its photos.

    <data_dir>/<request_id>/record.json
    <data_dir>/<request_id>/license_front_0.jpg
    <data_dir>/<request_id>/plate_0.jpg

Driver license photos are sensitive personal data. The default data folder is
in the user's home directory, outside the repo, and files are created
owner-read/write only.
"""

import json
import os
import re
import secrets
import tempfile
import threading
from datetime import datetime, timezone

DEFAULT_DATA_DIR = os.path.expanduser("~/.quote_intake/requests")

MAX_PHOTO_BYTES = 10 * 1024 * 1024
PHOTO_RETENTION_DAYS = 30  # matches the privacy notice

# Photo slots the form can send. Index is the driver/vehicle position.
PHOTO_FIELD_RE = re.compile(r"^(license_front|license_back|plate|vin)_(\d)$")

_SIGNATURES = [
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
]


def sniff_image(data):
    """Return (extension, mime) for JPEG/PNG/WebP/HEIC bytes, else None."""
    for sig, ext, mime in _SIGNATURES:
        if data.startswith(sig):
            return ext, mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
        return "heic", "image/heic"
    return None


class PhotoError(Exception):
    pass


class QuoteStore:
    def __init__(self, data_dir=None):
        self.data_dir = data_dir or os.environ.get("QUOTE_DATA_DIR") or DEFAULT_DATA_DIR
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, request_id, *parts):
        if not re.fullmatch(r"qr_[0-9a-f]{16}", request_id or ""):
            raise KeyError(request_id)
        return os.path.join(self.data_dir, request_id, *parts)

    def create(self, record, photos):
        """Save a cleaned record and its photos; return the stored record.

        photos: {field_name: bytes}, field_name like "license_front_0".
        """
        checked = []
        for field, data in photos.items():
            m = PHOTO_FIELD_RE.match(field)
            if not m:
                raise PhotoError(f"Unknown photo field {field}")
            kind, idx = m.group(1), int(m.group(2))
            owners = record["drivers"] if kind.startswith("license") else record["vehicles"]
            if idx >= len(owners):
                raise PhotoError(f"{field} has no matching "
                                 f"{'driver' if kind.startswith('license') else 'vehicle'}")
            if len(data) > MAX_PHOTO_BYTES:
                raise PhotoError(f"{field} is larger than 10 MB")
            kind_mime = sniff_image(data)
            if not kind_mime:
                raise PhotoError(f"{field} is not a JPEG, PNG, WebP or HEIC image")
            checked.append((field, kind, idx, data, *kind_mime))

        request_id = "qr_" + secrets.token_hex(8)
        folder = self._path(request_id)
        with self._lock:
            os.makedirs(folder, mode=0o700)
            photo_meta = []
            for field, kind, idx, data, ext, mime in checked:
                name = f"{field}.{ext}"
                self._write(os.path.join(folder, name), data)
                meta = {"file": name, "kind": kind, "mime": mime, "bytes": len(data)}
                photo_meta.append(meta)
                if kind in ("plate", "vin"):
                    record["vehicles"][idx][f"{kind}_photo"] = name
                else:
                    record["drivers"][idx][f"{kind}_photo"] = name

            stored = {
                "id": request_id,
                "status": "submitted",
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                **record,
                "photos": photo_meta,
            }
            self._write(os.path.join(folder, "record.json"),
                        json.dumps(stored, indent=2).encode())
        return stored

    def get(self, request_id):
        try:
            with open(self._path(request_id, "record.json"), "rb") as f:
                return json.load(f)
        except FileNotFoundError:
            raise KeyError(request_id)

    def photo_path(self, request_id, name):
        if not re.fullmatch(r"(license_front|license_back|plate|vin)_\d\.(jpg|png|webp|heic)", name):
            raise KeyError(name)
        path = self._path(request_id, name)
        if not os.path.isfile(path):
            raise KeyError(name)
        return path

    def list(self):
        out = []
        for name in sorted(os.listdir(self.data_dir)):
            try:
                r = self.get(name)
            except (KeyError, ValueError):
                continue
            out.append({"id": r["id"], "created_at": r["created_at"], "status": r["status"],
                        "drivers": len(r["drivers"]), "vehicles": len(r["vehicles"]),
                        "state": r["address"]["state"]})
        out.sort(key=lambda r: r["created_at"], reverse=True)
        return out

    def purge_photos(self, days=PHOTO_RETENTION_DAYS, now=None):
        """Delete license and plate photos older than `days`.

        The privacy notice promises photos are deleted within 30 days after
        the quote unless a carrier asks for a copy; set "photo_hold": true on
        a record to keep its photos. Returns the ids that were purged.
        """
        now = now or datetime.now(timezone.utc)
        purged = []
        for name in os.listdir(self.data_dir):
            try:
                rec = self.get(name)
            except (KeyError, ValueError):
                continue
            if rec.get("photo_hold") or rec.get("photos_deleted_at") or not rec.get("photos"):
                continue
            if (now - datetime.fromisoformat(rec["created_at"])).days < days:
                continue
            with self._lock:
                for meta in rec["photos"]:
                    try:
                        os.remove(self._path(name, meta["file"]))
                    except FileNotFoundError:
                        pass
                rec["photos"] = []
                rec["photos_deleted_at"] = now.isoformat(timespec="seconds")
                for d in rec["drivers"]:
                    d.pop("license_front_photo", None)
                    d.pop("license_back_photo", None)
                for v in rec["vehicles"]:
                    v.pop("plate_photo", None)
                    v.pop("vin_photo", None)
                self._write(self._path(name, "record.json"), json.dumps(rec, indent=2).encode())
            purged.append(name)
        return purged

    @staticmethod
    def _write(path, data):
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
