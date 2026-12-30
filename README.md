# Paper Tray

Reads supplier invoices and delivery notes from a photo, a scan or a PDF. It shows where on the page it found each figure, says when it is not sure, and learns from corrections. In English and Bangla.

![A photographed invoice with highlighted figures beside the fields they went into](docs/paper.webp)

## What it does

- **Straightens first.** A photo taken at an angle is found on the table, pulled flat, levelled and freed of shadows. Sheets on their side are turned.
- **Reads without templates.** Supplier, number, dates, order, net, tax, total and every row of goods, for layouts and labels it has never seen. A PDF made by a program is read letter by letter, with no guessing.
- **Knows what it does not know.** Each field has a confidence. Doubtful ones are marked, and a click on the right words of the page puts them into the field.
- **Warns like a careful bookkeeper.** Sums that do not add up, a bill that came twice, a price that went up, more billed than delivered.
- **Compares billed and delivered.** Invoices and delivery notes of the same order side by side, row by row.
- **Learns.** Correct a supplier's odd label once, and the next paper from them is read right. What it learned is listed and can be forgotten.
- **Hands on.** Tables for a spreadsheet, and an API for mailboxes, scanners and accounting software.

![Orders with billed and delivered quantities](docs/orders.webp)

| Bangla, dark | On the phone |
|---|---|
| ![](docs/tray-bangla-dark.webp) | <img src="docs/phone.webp" width="220"> |

## How well it reads

450 invented papers, a third each printed clean, scanned and photographed, go the whole way from picture to fields. Company names and layouts are new to the reader, and so are about half of the labels.

| | This app | A list of known labels |
|---|---|---|
| Fields right | **97.6%** | 59.8% |
| Totals right | **97.8%** | 67.8% |
| Invoice and note numbers right | **92.7%** | 45.8% |
| Rows of goods right | **96.0%** | |

- It was sure about 92.8% of the fields, and wrong in 0.5% of those.
- 70% of the papers needed no look at all. 2.2% of these held a mistake nevertheless.
- By picture: clean 98.6%, scans 98.2%, photos 95.9%.

**What this does not say.** The papers are invented. Real ones have stamps, creases, handwriting and stranger layouts, so expect lower figures. The app counts its own hits and misses on the papers you approve and shows them on a page of its own. Handwriting is not read. The rows are found by the heads of the columns, so a table without heads is left to you.

`python -m paper_tray.evaluate` repeats the test, `python -m paper_tray.training` teaches the reader anew.

## How it works

1. OpenCV finds the sheet, flattens it and evens out the light. Tesseract reads it twice, once as scattered words and once as a block, because each way misses different things.
2. Everything that could be a date, an amount, a code or a name becomes a candidate.
3. A linear model scores each candidate by the words left of it and above it, cut into pieces of three and four letters so that "lnvoice" still looks like "invoice", and by place and size. It learned from 6,000 generated sheets. Its weights are one file of 140 KB, and nothing leaves your server.
4. Fields are chosen together. Net plus tax has to give the total, and one number cannot be both the invoice and the order. This is what finds a total called "Kindly remit".

## Try it

You need [Docker](https://www.docker.com/products/docker-desktop/).

```
git clone https://github.com/tahasinx/paper-tray
cd paper-tray
docker compose up --build
```

Open http://localhost:8000 and choose a role. Three papers are ready to be dropped into the tray, or use your own.

Without Docker, with Python 3.12 or newer, Node 22 and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html):

```
pip install -e .
cd web && npm install && npm run build && cd ..
uvicorn --factory paper_tray.app:create_app
```

## Run it for real

Put this in a file named `.env` next to `docker-compose.yml` and start it the same way:

```
DEMO=false
DATABASE_PASSWORD=...
ADMIN_EMAIL=you@example.com
ADMIN_PASSWORD=...
```

Put a proxy with HTTPS in front and back up the `database` volume. Papers are kept in the database, with the original file. For papers in Bangla or another language, add its Tesseract package in the `Dockerfile` and set `OCR_LANGUAGES`. The labels the reader knows are English.

## API

Make a key in the settings and send it as `Authorization: Bearer pt_...`. The details are at `/api/docs`.

| | |
|---|---|
| `POST /api/v1/documents` | `{"name": "bill.pdf", "data": "<Base64>"}` gives an `id` |
| `GET /api/v1/documents/{id}` | State and everything that was read |
| `GET /api/v1/documents?after=120` | Approved papers after that `id`, 100 at a time |

## Tests

```
pip install -e ".[dev]"
pytest
cd web && npm test && npx playwright install chromium && npm run e2e
```

## Licence

Copyright (c) 2026 Tahasin Islam. All rights reserved. See [LICENSE](LICENSE).
