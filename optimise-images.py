#!/usr/bin/env python3
"""
optimise-images.py

Turns Lightroom exports into the portfolio, with no hand-editing.

    images/full/          ->  your exports, untouched (stays local, git-ignored).
                              Subfolders are fine (e.g. Lightroom's "Untitled Export").
                              images/full/journal/ is special: resized for journal posts
                              but NOT added to the portfolio.
    public/images/thumb/  ->  1000px long edge, quality 85, used in the grid
    public/images/large/  ->  2560px long edge, quality 92, used in the lightbox
    public/js/photos.js   ->  rewritten every run (do not edit by hand)

What it reads from each export (fill these in Lightroom's Metadata panel):

    Caption              ->  alt text (description for screen readers and search engines)
    City, Country        ->  place   (IPTC "Image" section, NOT "Contact")
    Keywords             ->  categories, one filter tab each. Several = several tabs.
    Category (optional)  ->  also used as categories, split on spaces/commas
    Capture date         ->  order on the site, newest first (saved in photos.js);
                              falls back to the camera's own timestamp
    photo-details.txt    ->  captions, places and keywords typed by hand, for photos whose
                              files have none (or to correct ones that do). It wins over
                              what is inside the file. One photo per line:
                                  name | caption | place | keywords
    Camera, lens, focal length, f/, shutter, ISO
                         ->  settings line under the caption (from camera EXIF)

Usage:
    python3 optimise-images.py            # process new or re-exported photos, rebuild photos.js
    python3 optimise-images.py --force    # re-make every web image

Once a photo is on the site it stays there, even if you later delete its export from
images/full/: its details are carried over from the existing photos.js. To take a photo
down, delete its .webp from public/images/thumb and public/images/large, then run again.
To change a photo or its caption, re-export it into images/full/ and run again.

Privacy: EXIF/GPS metadata is dropped from the web images by design, so the published
copies carry no location, camera serial number or editing history. Only the fields
listed above are copied into photos.js. Originals never leave your computer.

Requires Pillow:  python3 -m pip install --user pillow
"""

import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    from PIL import Image, ImageCms, ImageOps
except ImportError:
    sys.exit("Pillow is not installed. Run:  python3 -m pip install --user pillow")

ROOT = Path(__file__).parent
FULL = ROOT / "images" / "full"
THUMB = ROOT / "public" / "images" / "thumb"
LARGE = ROOT / "public" / "images" / "large"
PHOTOS_JS = ROOT / "public" / "js" / "photos.js"
DETAILS = ROOT / "photo-details.txt"

SIZES = {  # folder: (max long-edge px, webp quality)
    THUMB: (1000, 85),
    LARGE: (2560, 92),
}
ACCEPT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}

NS = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "photoshop": "http://ns.adobe.com/photoshop/1.0/",
    "xmp": "http://ns.adobe.com/xap/1.0/",
}


# ---------- metadata ----------------------------------------------------------

def read_xmp(path: Path) -> dict:
    """Pull caption, place, categories and date from the XMP block Lightroom embeds."""
    data = path.read_bytes()
    m = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", data, re.S)
    meta = {"alt": "", "place": "", "tags": [], "date": ""}
    if not m:
        return meta
    try:
        root = ET.fromstring(m.group(0))
    except ET.ParseError:
        return meta

    descs = root.findall(".//rdf:Description", NS)

    def simple(prefix, name):
        """A property stored either as an attribute or as a child element."""
        key = "{%s}%s" % (NS[prefix], name)
        for d in descs:
            if key in d.attrib:
                return d.attrib[key].strip()
            el = d.find(f"{prefix}:{name}", NS)
            if el is not None and el.text and el.text.strip():
                return el.text.strip()
        return ""

    def items(prefix, name):
        """A list property (rdf:Alt / rdf:Bag / rdf:Seq)."""
        for d in descs:
            el = d.find(f"{prefix}:{name}", NS)
            if el is not None:
                return [li.text.strip() for li in el.iter("{%s}li" % NS["rdf"]) if li.text and li.text.strip()]
        return []

    caption = items("dc", "description") or items("dc", "title")
    meta["alt"] = caption[0] if caption else ""

    # The photo's location (IPTC "Image" section). The "Contact" country is the
    # photographer's own address, so it is deliberately ignored.
    city, country = simple("photoshop", "City"), simple("photoshop", "Country")
    meta["place"] = ", ".join(p for p in (city, country) if p)

    raw = items("dc", "subject") + re.split(r"[,\s]+", simple("photoshop", "Category"))
    tags = []
    for word in raw:
        t = slug(word)
        if t and t not in tags:
            tags.append(t)
    meta["tags"] = tags

    meta["date"] = simple("photoshop", "DateCreated") or simple("xmp", "CreateDate")
    return meta


def read_exif_date(path: Path) -> str:
    """The camera's own capture time as '2025-05-26T13:02:30', for photos that carry
    no Lightroom (XMP) date. Returns '' if the file has none."""
    try:
        with Image.open(path) as im:
            raw = str(im.getexif().get_ifd(0x8769).get(0x9003, "")).strip("\x00 ")   # DateTimeOriginal
    except Exception:
        return ""
    m = re.fullmatch(r"(\d{4}):(\d{2}):(\d{2}) (\d{2}:\d{2}:\d{2})", raw)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}T{m.group(4)}" if m else ""


def read_details(known: set) -> tuple:
    """photo-details.txt: captions, places and keywords written by hand, for photos whose
    files carry none (or to correct ones that do). One photo per line:

        name | caption | place | keywords

    Returns ({'dscf4681.webp': {'alt':..., 'place':..., 'category':...}}, [problems]).
    Empty fields are ignored, so only what you fill in changes."""
    if not DETAILS.exists():
        return {}, []
    out, problems = {}, []
    for n, raw in enumerate(DETAILS.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) > 4:
            problems.append(f"{DETAILS.name} line {n}: more than 4 parts. A caption cannot contain the | character.")
            continue
        parts += [""] * (4 - len(parts))
        name = slug(Path(parts[0]).stem) + ".webp"
        if name not in known:
            problems.append(f"{DETAILS.name} line {n}: no photo called '{parts[0]}' on the site. Check the spelling.")
            continue
        tags = []
        for word in parts[3].split(","):                # commas only, so 'Street Photography' stays one keyword
            t = slug(word)
            if t and t not in tags:
                tags.append(t)
        details = {"alt": parts[1], "place": parts[2], "category": " ".join(tags)}
        out[name] = {k: v for k, v in details.items() if v}
    return out, problems


def camera_name(make: str, model: str, lens: str) -> str:
    """'FUJIFILM' + 'X-T2' -> 'Fujifilm X-T2'. Returns '' if the file names no model, or
    if the lens name already includes the camera, as phones do."""
    if not model or model.lower() in lens.lower():
        return ""
    brand = make.split()[0] if make else ""            # 'NIKON CORPORATION' -> 'NIKON'
    if brand and brand.lower() in lens.lower() and lens.lower().endswith("camera"):
        return ""                                      # 'SM-S928B' is 'Samsung Galaxy ... Rear Wide Camera'
    if not brand or model.lower().startswith(brand.lower()):
        name = model                                   # 'Canon EOS R6' already has its brand
    else:
        name = f"{brand.capitalize() if brand.isupper() or brand.islower() else brand} {model}"
    return name


def read_settings(path: Path) -> str:
    """Camera | lens | focal length, aperture, shutter | ISO from the camera EXIF, e.g.
    'Fujifilm X-T2 | XF56mmF1.2 R | 56mm, f/2.8, 1/250s | ISO 160'. Parts the file does
    not have are left out. Serial numbers, owner names and GPS are never read."""
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            ex = exif.get_ifd(0x8769)                  # Exif sub-IFD
    except Exception:
        return ""
    make, model = (str(exif.get(tag, "")).strip("\x00 ") for tag in (0x010F, 0x0110))  # Make, Model
    lens = str(ex.get(0xA434, "")).strip("\x00 ")     # LensModel
    f, t, iso = ex.get(0x829D), ex.get(0x829A), ex.get(0x8827)  # FNumber, ExposureTime, ISO

    try:
        focal = float(ex.get(0x920A) or 0)             # FocalLength, in mm
    except (TypeError, ValueError, ZeroDivisionError):
        focal = 0

    exposure = []
    if focal > 0:                                      # 0 or unreadable means not recorded
        exposure.append(f"{round(focal, 1):g}mm")
    if f:
        exposure.append(f"f/{float(f):g}")
    if t:
        t = float(t)
        exposure.append(f"1/{round(1 / t)}s" if 0 < t < 1 else f"{t:g}s")
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    parts = [camera_name(make, model, lens), lens, ", ".join(exposure), f"ISO {iso}" if iso else ""]
    return " | ".join(p for p in parts if p)


def slug(text: str) -> str:
    """'Street Photography' -> 'street-photography' (safe for filenames and tags)."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ---------- images ------------------------------------------------------------

def process(src: Path, out_name: str, force: bool) -> bool:
    """Write thumb + large for one source file. Returns True if anything was written."""
    targets = {folder: folder / out_name for folder in SIZES}
    src_time = src.stat().st_mtime
    if not force and all(t.exists() and t.stat().st_mtime >= src_time for t in targets.values()):
        return False                              # up to date (re-exports are picked up)

    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)          # respect rotation from camera
        icc = im.info.get("icc_profile")
        if icc:                                   # wide-gamut export (Display P3, AdobeRGB)?
            try:                                  # convert to sRGB so colours match what you graded
                im = ImageCms.profileToProfile(
                    im,
                    ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                    ImageCms.createProfile("sRGB"),
                    outputMode="RGB",
                )
            except Exception:
                pass                              # unreadable profile: carry on as-is
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")                # drop alpha / CMYK / etc.

        for folder, (max_edge, quality) in SIZES.items():
            folder.mkdir(parents=True, exist_ok=True)
            copy = im.copy()
            copy.thumbnail((max_edge, max_edge), Image.LANCZOS)   # keeps aspect, never upsizes
            copy.save(targets[folder], "WEBP", quality=quality, method=6)  # no metadata is written
    return True


# ---------- photos.js ---------------------------------------------------------

HEADER = """/*
  photos.js: GENERATED by optimise-images.py. Do not edit by hand; changes are
  overwritten on the next run. Edit the photo's metadata in Lightroom instead,
  re-export into images/full/, and run:  python3 optimise-images.py

  Fields: file (in images/thumb and images/large), w and h (grid image size in
  pixels, so the page knows each photo's shape), date (capture date, used only
  to keep the newest first), alt (Lightroom Caption),
  place (City, Country), category (Keywords, space separated; one tab each),
  settings (Camera | lens | focal length, aperture, shutter | ISO, read from
  the camera data; parts the file does not have are left out).
*/
"""


FIELDS = ("file", "w", "h", "date", "alt", "place", "category", "settings")


def read_photos_js() -> list:
    """The photos currently listed in photos.js, so ones whose original has been
    deleted can stay on the site. Anything unreadable is skipped."""
    if not PHOTOS_JS.exists():
        return []
    decoder, entries = json.JSONDecoder(), []
    for line in PHOTOS_JS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not (line.startswith("{ file:") and line.endswith("},")):
            continue
        body, pos, entry = line[1:-2].strip(), 0, {}
        try:
            while pos < len(body):
                m = re.compile(r"[\s,]*([a-z]+):\s*").match(body, pos)
                if not m:
                    break
                entry[m.group(1)], pos = decoder.raw_decode(body, m.end())
        except ValueError:
            continue
        if re.fullmatch(r"[A-Za-z0-9._-]+\.webp", str(entry.get("file", ""))):
            entries.append(entry)
    return entries


def write_photos_js(entries: list) -> None:
    lines = []
    for e in entries:
        fields = ", ".join(f"{k}: {json.dumps(e.get(k, ''), ensure_ascii=False)}" for k in FIELDS)
        lines.append(f"  {{ {fields} }},")
    PHOTOS_JS.write_text(HEADER + "const PHOTOS = [\n" + "\n".join(lines) + ("\n" if lines else "") + "];\n", encoding="utf-8")


# ---------- main --------------------------------------------------------------

def main() -> None:
    force = "--force" in sys.argv
    if not FULL.exists():
        sys.exit(f"No {FULL} folder found. Create it and export your photos into it.")

    previous = read_photos_js()                    # read before anything is rewritten
    sources = sorted(p for p in FULL.rglob("*") if p.is_file() and p.suffix.lower() in ACCEPT and not p.name.startswith("."))

    old_settings = {e["file"]: e.get("settings", "") for e in previous}
    entries, seen, problems = [], {}, []
    for src in sources:
        name = slug(src.stem) + ".webp"
        rel = src.relative_to(FULL)
        if name in seen:
            problems.append(f"{rel}: same name as {seen[name]}, skipped. Rename one in Lightroom.")
            continue
        seen[name] = rel

        status = "done" if process(src, name, force) else "same"
        if rel.parts[0].lower() == "journal":          # journal-only: resized, not in the portfolio
            print(f"  {status}  {rel}  ->  journal only, use as  {name}")
            continue

        meta = read_xmp(src)
        print(f"  {status}  {rel}  ->  {', '.join(meta['tags']) or 'no categories'}")

        with Image.open(THUMB / name) as t:            # the grid lays tiles out from this shape
            w, h = t.size
        entries.append({"file": name, "w": w, "h": h, "alt": meta["alt"], "place": meta["place"],
                        "category": " ".join(meta["tags"]),
                        "settings": read_settings(src) or old_settings.get(name, ""),  # export without camera data
                        "date": meta["date"] or read_exif_date(src)})

    # Photos already on the site whose original is no longer in images/full stay
    # on the site, as long as their web image still exists.
    kept = []
    for old in previous:
        name = old["file"]
        if name in seen or not (THUMB / name).exists():
            continue
        if not (old.get("w") and old.get("h")):
            with Image.open(THUMB / name) as t:
                old["w"], old["h"] = t.size
        old.setdefault("date", "")
        kept.append(name)
        entries.append(old)

    # Hand-written details (photo-details.txt) fill in or correct what the files carry.
    details, detail_problems = read_details({e["file"] for e in entries})
    problems += detail_problems
    for e in entries:
        e.update(details.get(e["file"], {}))
    for e in entries:                                  # warn about what is still missing
        if not e.get("alt"):
            problems.append(f"{e['file']}: no caption (alt text for screen readers). Add it in photo-details.txt or Lightroom.")
        if not e.get("category"):
            problems.append(f"{e['file']}: no keywords, so it only appears under 'All'. Add them in photo-details.txt or Lightroom.")

    # Newest capture first. Photos with no recorded date keep their old order, at the end.
    entries.sort(key=lambda e: e["date"], reverse=True)
    write_photos_js(entries)

    listed = {e["file"] for e in entries}
    orphans = sorted(p.name for p in THUMB.glob("*.webp") if p.name not in seen and p.name not in listed) if THUMB.exists() else []
    tags = sorted({t for e in entries for t in e["category"].split()})
    print(f"\n{len(entries)} photo(s) written to public/js/photos.js")
    print(f"Categories: {', '.join(tags) or 'none'}")
    if details:
        print(f"Details from {DETAILS.name} applied to {len(details)} photo(s).")
    for p in problems:
        print(f"  ! {p}")
    if kept:
        print(f"  {len(kept)} photo(s) kept on the site without an original in images/full.")
        print("    To take one down, delete its .webp from public/images/thumb and public/images/large, then run this again.")
    if orphans:
        print(f"  ! Web images not in the portfolio (fine if a journal post or the Contact page uses them): {', '.join(orphans)}")
    print()


if __name__ == "__main__":
    main()
