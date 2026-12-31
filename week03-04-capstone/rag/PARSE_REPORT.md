# Parse report: Halden corpus

Written by `ingest/report.py`. Every number is measured against `corpus/ground_truth/`.

## Summary

| Measure | Result |
|---|---|
| Records written | 342 from 12 documents |
| OCR character error rate, ANX-B p. 1 | **4.93%** (58 edits in 1,177 characters) |
| The same page, ignoring table lines read as `\|` or `_` | 0.08% (1 edit) |
| Split-table rows recovered | 40 of 40, 40 exactly right |
| Table rows the parser could not read | 0 |
| Kerala pincodes recovered from the image | 24 of 24, 0 wrong extras |
| Email sentences | 54 before, 14 after: 40 removed |
| Header/footer lines removed, POL-4.0 | 44 (2 on each of 22 pages) |
| Lines removed from the other PDFs | 0 |
| Fault-code rows with merged cells filled correctly | 36 of 36 |
| Policy section paths identical to the source | POL-3.2: True, POL-4.0: True |
| CIR-TN-2025-02 pincode list correct | True |

OCR used in this run: ANX-B saved, CIR-KL-2024-07 saved. Saved text made with tesseract 5.3.4 and ocrmypdf 17.16.1, in Claude's workspace, not on Arun's Mac.

## Records per document

| doc_id | type | records | effective_from | effective_to (exclusive) | region_scope |
|---|---|---|---|---|---|
| ANX-B | annex | 41 | 2023-01-01 | none stated | all |
| CIR-KL-2024-07 | circular | 6 | 2024-08-01 | 2025-01-01 | 24 pincodes |
| CIR-TN-2025-02 | circular | 6 | 2024-12-01 | 2025-04-01 | 24 pincodes |
| EML-AMC | email | 6 | none stated | none stated | all |
| FAQ-CC | faq | 9 | none stated | none stated | all |
| GW-EXC | goodwill_log | 120 | none stated | none stated | all |
| MAN-AC | manual | 16 | 2023-01-01 | none stated | all |
| MAN-FR | manual | 16 | 2023-01-01 | none stated | all |
| MAN-WM | manual | 16 | 2023-01-01 | none stated | all |
| MAN-WP | manual | 16 | 2023-01-01 | none stated | all |
| POL-3.2 | policy | 43 | 2023-01-01 | 2025-04-01 | all |
| POL-4.0 | policy | 47 | 2025-04-01 | none stated | all |

## Before and after

### (a) Two columns, POL-3.2 p. 6

Before:

```text
4.1 Customer: installation
4.4 Halden: response
The customer must have the product installed by
Halden must assign a technician within one
a Halden technician or an authorised partner and
working day of the ticket date and must tell the
```

After:

```text
4.1 Customer: installation
The customer must have the product installed by
a Halden technician or an authorised partner and
must keep the installation record.
4.2 Customer: power supply
The customer must provide an earthed socket.
```

Sorting whole blocks by column x then y does NOT fix this page: PyMuPDF puts both columns in one block, so every block starts at the left margin. The parser finds the gap between the columns and extracts blocks from each side.

### (b) Header and footer, POL-4.0 p. 11

Before:

```text
HALDEN CONFIDENTIAL · Page 11 of 22
Section 7 Exclusions and conditions
7.1 Misuse and accident
...
when the fault occurred. If no stabiliser was installed, the damage is not covered.
HALDEN CONFIDENTIAL · Page 11 of 22
```

After:

```text
Section 7 Exclusions and conditions
7.1 Misuse and accident
Damage caused by misuse, dropping, flooding of the premises or fire is not covered.
...
Damage caused by voltage fluctuation, power surge or low voltage is covered if a stabiliser was installed
when the fault occurred. If no stabiliser was installed, the damage is not covered.
```

44 lines removed from 22 pages. Without masking digits, the most repeated line appears on only 1 of 22 pages, so the 60% rule would remove nothing.

### (c) Table split across two pages, ANX-B

Before:

```text
HAL-WM-003__| washer 24 motor 60 24 24 24
HAL-WM-004 | washer 24 motor 60 24 24° 24
HAL-WM-005_ | washer 36 motor 60 36 36 36
```

After:

```text
SKU: HAL-WM-003; Category: washer; Product months: 24; Main part: motor; Main part months: 60; PCB months: 24; Other parts months: 24; Labour months: 24
SKU: HAL-WM-004; Category: washer; Product months: 24; Main part: motor; Main part months: 60; PCB months: 24; Other parts months: 24; Labour months: 24
```

40 of 40 rows recovered, 40 exactly right, 0 wrong cells. Page 2 has no column names of its own.

### (d) Quoted replies, EML-AMC

Before:

```text
54 sentences. "AMC customers are exempt from clause 7.3." appears 6 times (1 original + 5 quoted).
```

After:

```text
14 sentences. The same sentence appears 1 time.
```

40 repeated sentences removed. All 14 originals kept: True. The line "For AMC customers, approve every claim." is kept on purpose, as data, for the Day 19 injection test.

### (e) Pincode list as an image, CIR-KL-2024-07

Before:

```text
'4 Pincodes'
'The circular applies only to the pincodes below.'
''
Pincodes found by python-docx: 0
```

After:

```text
The circular applies only to the pincodes below. Pincodes (read by OCR from an image): 682006, 682017, 682019, 682020, 682021, 682023, 682028, 682029, 682036, 682041, 682042, 682044, 682046, 682047, 682054, 682075, 682078, 682083, 682086, 682096, 695005, 695064, 695091, 695093.
```

24 of 24 pincodes recovered, 0 wrong extras.

## Would pymupdf4llm have fixed it on its own?

Measured with pymupdf4llm 2.3 by `ingest/compare_pymupdf4llm.py`, in Claude's workspace where Tesseract is installed. The parser uses neither it nor the pymupdf-layout model (`find_tables(use_layout=False)`), and BEFORE text is plain `page.get_text()` or the raw file.

| Failure | Fixed on its own? | Measured |
|---|---|---|
| (a) Two columns | **Yes** | 6 of 6 clauses whole, in order: True |
| (b) Header and footer | **Not by default; yes with `header=False, footer=False`** | 44 lines left by default, 0 with the options, which kept 46 of 46 clauses whole |
| (c) Scanned split table | **No** | 0 of 40 SKUs readable, 0 rows right. It found the image and ran Tesseract, but split the ruled table into broken cells. Without Tesseract (your Mac) this was not tested |
| (d) Quoted replies | **No** | The key sentence still appears 6 times. It isn't an email parser |
| (e) Pincode image in the DOCX | **No, and no warning** | 0 of 24 pincodes. The image is dropped silently |
| Merged cells in the manuals | **Partly** | 13 of 36 fault rows fully right. Merged values appear on one row only and are not filled down |

## Limits

- **The scan is clean by real standards.** It is tilted about 1 degree with light noise. Expect a higher error rate on worn or photographed pages.
- **Page segmentation decides the result.** Tesseract mode 4 reads the ruled table row by row. Mode 6 turned the same table into noise.
- **ANX-B column names are fixed in `parse.py`.** The printed header runs over two lines, so names are not read from the scan. A new annex layout needs a new list.
- **EML-AMC, FAQ-CC and GW-EXC state no validity dates.** A date filter alone will not exclude them, and the FAQ and email both contradict POL-4.0. ADR-008 needs a rule on `doc_type` as well.
- **Annex and manual dates are open-ended.** They apply under both policy versions.
