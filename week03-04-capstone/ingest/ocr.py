"""OCR for the two image-only sources, with a saved-text fallback.

    python ocr.py --save     # run OCR and refresh corpus/ocr/ (needs tesseract + ocrmypdf)

corpus/ocr/manifest.json holds the hash of each source image, so a saved text that no
longer matches its image is reported instead of trusted silently.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import docx
import pymupdf

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
DOCS, OCR_DIR = CORPUS / "docs", CORPUS / "ocr"
ANNEX, KERALA = "ANX-B", "CIR-KL-2024-07_pincodes"
# Page segmentation matters: mode 4 keeps ruled table rows whole; mode 6 turned them to noise.
ANNEX_PSM, PINCODE_PSM = "4", "6"


def docx_images(path: Path) -> list[bytes]:
    d = docx.Document(str(path))
    return [d.part.related_parts[b.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")].blob
            for b in d.element.body.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip")]


def source_hash(name: str) -> str:
    h = hashlib.sha256()
    if name == ANNEX:
        with pymupdf.open(DOCS / "ANX-B.pdf") as pdf:
            for page in pdf:
                for img in page.get_images():
                    h.update(pdf.extract_image(img[0])["image"])
    else:
        for blob in docx_images(DOCS / "CIR-KL-2024-07.docx"):
            h.update(blob)
    return h.hexdigest()


def tools_available(name: str) -> bool:
    need = ("tesseract", "ocrmypdf") if name == ANNEX else ("tesseract",)
    return all(shutil.which(t) for t in need)


def run_ocr(name: str) -> list[str]:
    """Return one text per page."""
    with tempfile.TemporaryDirectory() as tmp:
        if name == ANNEX:
            side = Path(tmp) / "side.txt"
            subprocess.run(["ocrmypdf", "--quiet", "--force-ocr", "--deskew", "--tesseract-pagesegmode", ANNEX_PSM, "--output-type", "pdf",
                            "--sidecar", str(side), str(DOCS / "ANX-B.pdf"), str(Path(tmp) / "out.pdf")], check=True)
            return [p.strip() for p in side.read_text(encoding="utf-8").split("\f") if p.strip()]
        pages = []
        for i, blob in enumerate(docx_images(DOCS / "CIR-KL-2024-07.docx")):
            img = Path(tmp) / f"{i}.png"
            img.write_bytes(blob)
            res = subprocess.run(["tesseract", str(img), "-", "--psm", PINCODE_PSM], check=True, capture_output=True, text=True)
            pages.append(res.stdout.strip())
        return pages


def get_text(name: str, mode: str = "auto") -> tuple[list[str], str]:
    """(pages, source). source is 'fresh', 'saved', 'saved-stale' or 'missing'. Never raises for a missing tool."""
    if mode != "saved" and tools_available(name):
        return run_ocr(name), "fresh"
    files = sorted(OCR_DIR.glob(f"{name}_p*.txt"))
    if not files:
        print(f"WARNING: no OCR tool and no saved text for {name}. Its content is missing from the output.")
        return [], "missing"
    if mode != "saved":
        print(f"NOTE: Tesseract/ocrmypdf not available: using saved OCR text for {name} from corpus/ocr/")
    manifest = json.loads((OCR_DIR / "manifest.json").read_text(encoding="utf-8"))
    stale = manifest["sources"].get(name) != source_hash(name)
    if stale:
        print(f"WARNING: the image in {name} changed after this OCR text was saved. Re-run ocr.py --save.")
    return [f.read_text(encoding="utf-8").strip() for f in files], "saved-stale" if stale else "saved"


def save() -> None:
    OCR_DIR.mkdir(exist_ok=True)
    version = lambda c: subprocess.run([c, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    manifest = {"tesseract": version("tesseract"), "ocrmypdf": version("ocrmypdf"),
                "page_segmentation": {ANNEX: ANNEX_PSM, KERALA: PINCODE_PSM}, "sources": {}}
    for name in (ANNEX, KERALA):
        for n, text in enumerate(run_ocr(name), 1):
            (OCR_DIR / f"{name}_p{n}.txt").write_text(text + "\n", encoding="utf-8")
        manifest["sources"][name] = source_hash(name)
    (OCR_DIR / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"Saved OCR text to {OCR_DIR}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", action="store_true", required=True)
    ap.parse_args()
    save()
