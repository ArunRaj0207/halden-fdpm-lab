"""Build the ground truth for redaction recall WITHOUT using any phone regex.

data/generate.py plants a phone in 8% of non-null tech_notes but records only the
aggregate in DATA_CARD.md (and that count is itself measured with a regex). This script
re-runs the generator with seed 42 into a temporary folder, with add_phone_to_note
swapped for a copy that makes the SAME random calls in the SAME order and also records the
exact phone string it planted. Then it checks the regenerated service_tickets.csv is
byte-identical to data/raw/service_tickets.csv (so the recording did not change the data)
and writes data/raw/note_phone_key.csv: ticket_id, planted_phone. data/raw is gitignored.

Needs the locked versions (faker 40.63.0, pandas 3.1.1), as in uv.lock.

    uv run python week02-data/pii/build_answer_key.py
"""
import csv
import filecmp
import importlib.util
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GEN = REPO / "data" / "generate.py"
RAW = REPO / "data" / "raw"
OUT = RAW / "note_phone_key.csv"


def main():
    spec = importlib.util.spec_from_file_location("halden_generate", GEN)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)

    planted = {}  # full note text -> planted phone string

    def recording_add_phone_to_note(note):
        # Same calls, same order as generate.add_phone_to_note.
        phone = gen.format_phone(gen.random_mobile(), gen.random.choice(gen.NOTE_PHONE_FORMATS))
        out = f"{note}, {gen.random.choice(gen.NOTE_PHONE_PHRASES).format(phone=phone)}"
        planted[out] = phone
        return out

    with tempfile.TemporaryDirectory() as tmp:
        gen.RAW_DIR = Path(tmp)
        gen.DATA_DIR = Path(tmp).parent          # only used for printing relative paths
        gen.write_data_card = lambda: None       # never touch the real DATA_CARD.md
        gen.add_phone_to_note = recording_add_phone_to_note
        gen.main()

        regenerated = Path(tmp) / "service_tickets.csv"
        if not filecmp.cmp(regenerated, RAW / "service_tickets.csv", shallow=False):
            sys.exit("REFUSED: regenerated service_tickets.csv differs from data/raw/ "
                     "(different faker/pandas version?). Answer key not written.")

        rows = []
        with regenerated.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["tech_notes"] in planted:
                    rows.append((r["ticket_id"], planted[r["tech_notes"]]))

    if len(rows) != len(planted):
        sys.exit(f"REFUSED: {len(planted)} phones planted but {len(rows)} notes matched")
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["ticket_id", "planted_phone"])
        w.writerows(sorted(rows))
    print(f"answer key: {len(rows):,} notes with a planted phone -> {OUT.relative_to(REPO)} "
          "(service_tickets.csv byte-identical to data/raw)")


if __name__ == "__main__":
    main()
