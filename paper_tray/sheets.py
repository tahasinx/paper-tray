"""
Invents invoices and delivery notes, with the right answers.

The reader learns from the bare words of these sheets and is tested on pictures of others. The test sheets use
layouts of their own and labels that never appear while learning, because the next supplier will do the same.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

W, H = 595.0, 842.0

# For each field: labels to learn from, and labels that only the test uses.
LABELS: dict[str, tuple[list[str], list[str]]] = {
    "number": (
        ["Invoice No.", "Invoice Number", "Invoice #", "Bill No.", "Inv. No.", "Tax Invoice No.", "Invoice", "Invoice no"],
        ["Invoice ID", "Bill Number", "Our Invoice", "Invoice Ref."],
    ),
    "note": (
        ["Delivery Note No.", "Challan No.", "DN No.", "Delivery No.", "Dispatch Note No.", "Delivery Note", "Packing Slip No."],
        ["Delivery Challan No.", "Consignment No.", "Shipping Note No."],
    ),
    "date": (["Date", "Invoice Date", "Dated", "Date of Issue", "Bill Date", "Issued on"], ["Issue Date", "Document Date", "Dt."]),
    "due": (["Due Date", "Payment Due", "Pay By", "Due", "Due by"], ["Payable By", "Due On"]),
    "po": (
        ["PO No.", "Purchase Order", "Order No.", "Your Order", "P.O. Number", "Customer PO", "PO"],
        ["Order Ref.", "Your PO", "Buyer Order No."],
    ),
    "net": (
        ["Subtotal", "Sub Total", "Net Amount", "Net", "Total excl. VAT", "Sub-total"],
        ["Amount before VAT", "Net Total", "Goods Total"],
    ),
    "tax": (["VAT {r}%", "VAT", "Tax", "Sales Tax", "VAT ({r}%)", "Tax {r}%"], ["VAT Amount", "GST {r}%"]),
    "total": (
        ["Total", "Grand Total", "Total Due", "Amount Due", "Total incl. VAT", "TOTAL"],
        ["Amount Payable", "Balance Due", "Invoice Total", "To Pay"],
    ),
}
COLUMNS: dict[str, tuple[list[str], list[str]]] = {
    "text": (["Description", "Item", "Particulars", "Product", "Goods"], ["Article", "Details"]),
    "quantity": (["Qty", "Quantity", "Pcs", "Qty."], ["Units", "Delivered"]),
    "price": (["Unit Price", "Rate", "Price", "Unit price"], ["Price each", "Unit Cost"]),
    "amount": (["Amount", "Total", "Line Total", "Value"], ["Net amount", "Sum"]),
}
TITLES = {
    "invoice": (["INVOICE", "Invoice", "TAX INVOICE", "BILL", "Tax Invoice"], ["COMMERCIAL INVOICE", "Sales Invoice"]),
    "note": (["DELIVERY NOTE", "Delivery Note", "CHALLAN", "DELIVERY CHALLAN", "Packing Slip"], ["DISPATCH NOTE", "Goods Delivery Note"]),
}
FIRST = "Rupsha Padma Meghna Karnaphuli Surma Teesta Aurora Nordlys Baltic Harju Tamme Kuusi Lakeside Granite Copperfield Northgate".split()
FIRST_TEST = "Jamuna Dhaleswari Halti Saarema Pirita Elmwood Riverton Brightwell Kalevi Marram".split()
SECOND = "Packaging Tools Metals Textiles Chemicals Fasteners Paper Electric Hydraulics Timber Plastics Supplies Trading Bearings".split()
SECOND_TEST = "Coatings Instruments Threads Castings Foods Industries".split()
ENDS = ["Ltd.", "Limited", "Ltd", "GmbH", "Oy", "AS", "Inc.", "OÜ", "LLC", "& Sons", "B.V.", ""]
GOODS = (
    "Corrugated box 40x30x20 cm|Stretch film 23 micron|Hex bolt M8x40 zinc|Ball bearing 6205-2RS|Sewing thread 40/2 white|Cotton fabric 180 gsm|"
    "Hydraulic oil ISO 46 20 L|Safety gloves size 10|Copper wire 2.5 mm|LED panel 60x60 40 W|PVC pipe 50 mm 3 m|Adhesive tape 48 mm|Steel sheet 2 mm|"
    "Wooden pallet 1200x800|Printing ink cyan 5 kg|Cable tie 200 mm black|V-belt SPA 1250|Air filter G4|Label roll 100x150|Solder wire 0.8 mm|"
    "Machine needle DBx1|Zipper 18 cm navy|Polyester button 4 hole|Paper bag 5 kg brown|Rubber seal 30x47x7|Cutting disc 125 mm|Epoxy primer grey|Bubble wrap 50 m"
).split("|")
STREETS = "Harbour Road|Mill Lane|Station Street|Tejgaon Industrial Area|Tartu mnt|Main Street|Factory Road|Lake View".split("|")
TOWNS = "Dhaka 1208|Chattogram 4100|Tallinn 10115|Tampere 33100|Narayanganj 1400|Tartu 51004|Leeds LS1 4AP|Bremen 28195".split("|")


@dataclass
class Item:
    text: str
    x: float
    y: float
    size: float = 9.5
    bold: bool = False
    right: bool = False  # x is the right edge


@dataclass
class Sheet:
    kind: str
    truth: dict[str, str | float | None]
    rows: list[dict]
    items: list[Item] = field(default_factory=list)
    rules: list[tuple[float, float, float, float]] = field(default_factory=list)
    font: int = 0

    def put(self, text: str, x: float, y: float, size: float = 9.5, bold: bool = False, right: bool = False) -> None:
        self.items.append(Item(text, x, y, size, bold, right))


def _word(rng: np.random.Generator) -> str:
    return "".join(
        "bdfghjklmnprstv"[int(rng.integers(15))] + "aeiou"[int(rng.integers(5))] for _ in range(int(rng.integers(2, 5)))
    ).capitalize()


def make(rng: np.random.Generator, test: bool = False, kind: str | None = None, company: str | None = None, **given: object) -> Sheet:
    def one(options):  # type: ignore[no-untyped-def]
        return options[int(rng.integers(len(options)))]

    def label(name: str, table: dict = LABELS) -> str:
        known, new = table[name]
        return one(new if test and rng.random() < 0.5 else known)

    def name() -> str:
        first, second = (FIRST_TEST, SECOND_TEST) if test else (FIRST, SECOND)
        if not test and rng.random() < 0.7:
            # Made-up words, so that the reader learns where a name stands and not which names there are.
            first, second = ([_word(rng)], [_word(rng), one(SECOND)])
        return f"{one(first)} {one(second)} {one(ENDS)}".strip()

    kind = kind or ("note" if rng.random() < 0.35 else "invoice")
    invoice = kind == "invoice"
    supplier = company or name()
    buyer = str(given.get("buyer") or name())
    currency, sign, rates = one(
        [
            ("BDT", "Tk", (15, 7.5, 5)),
            ("BDT", "BDT", (15, 5)),
            ("EUR", "€", (24, 22, 19)),
            ("EUR", "EUR", (24, 20)),
            ("USD", "$", (8, 6)),
            ("GBP", "£", (20,)),
        ]
    )
    if "currency" in given:
        currency, sign, rates = given["currency"], given["currency"], (15,)  # type: ignore[assignment]
    style = one(["comma", "comma", "indian", "dot", "space"] if currency != "USD" else ["comma"])
    if currency == "EUR":
        style = one(["comma", "dot", "space"])
    if "style" in given:
        style = str(given["style"])

    def money(value: float, whole: bool = False) -> str:
        number = f"{value:,.0f}" if whole else f"{value:,.2f}"
        if style == "indian" and value >= 100_000:
            head, tail = f"{value:.2f}".split(".")
            parts = [head[-3:]]
            head = head[:-3]
            while head:
                parts.insert(0, head[-2:])
                head = head[:-2]
            number = ",".join(parts) + ("" if whole else f".{tail}")
        if style in ("dot", "space"):
            number = number.replace(",", "§").replace(".", ",").replace("§", "." if style == "dot" else " ")
        return number

    day = given.get("day") or date(2024, 1, 1) + timedelta(days=int(rng.integers(0, 1400)))
    assert isinstance(day, date)
    pattern = one(["%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d-%m-%Y", "%d %B %Y", "%b %d, %Y", "%d-%b-%Y"])
    code = one(
        [
            lambda: f"{one(['INV', 'BL', 'SI', 'TI'] if invoice else ['DN', 'CH', 'DC'])}-{rng.integers(100, 99999)}",
            lambda: f"{rng.integers(1000, 999999)}",
            lambda: f"{day:%Y}/{rng.integers(10, 9999):04d}",
            lambda: f"{one('ABKRST')}{rng.integers(10000, 999999)}",
            lambda: f"{day:%y}-{rng.integers(100, 9999):05d}",
        ]
    )()
    order = one(
        [
            lambda: f"PO-{rng.integers(100, 99999)}",
            lambda: f"{rng.integers(4_500_000, 4_599_999)}",
            lambda: f"PO{rng.integers(1000, 99999)}",
        ]
    )()
    code, order = str(given.get("number") or code), str(given.get("po") or order)
    has_order = "po" in given or rng.random() < 0.75

    rows = given.get("rows")
    if rows is None:
        rows = []
        for goods in rng.permutation(len(GOODS))[: int(rng.integers(1, 9))]:
            quantity = float(one([rng.integers(1, 30), rng.integers(10, 900), rng.integers(1, 50) * 10]))
            price = round(float(rng.lognormal(3.2, 1.4)) + 0.05, 2)
            rows.append({"text": GOODS[goods], "quantity": quantity, "price": price})
    rows = [{**r, "amount": round(r["quantity"] * r["price"], 2)} for r in rows]  # type: ignore[union-attr]
    net = round(sum(r["amount"] for r in rows), 2)
    freight = round(float(rng.uniform(5, 200)), 2) if invoice and "rows" not in given and rng.random() < 0.15 else 0.0
    net = round(net + freight, 2)
    rate = one(rates) if rng.random() < 0.85 or "rows" in given else 0
    tax = round(net * rate / 100, 2)
    total = round(net + tax, 2)
    due = day + timedelta(days=int(one([7, 14, 30, 45, 60])))
    has_due = invoice and rng.random() < 0.6

    s = Sheet(
        kind,
        {
            "supplier": supplier,
            "number": code,
            "date": day.isoformat(),
            "due": due.isoformat() if has_due else None,
            "po": order if has_order else None,
            "net": net if invoice and rate else None,
            "tax": tax if invoice and rate else None,
            "total": total if invoice else None,
            "currency": currency if invoice else None,
        },
        rows if invoice else [{"text": r["text"], "quantity": r["quantity"]} for r in rows],
        font=int(rng.integers(0, 6)),
    )
    left, right = float(rng.uniform(32, 55)), W - float(rng.uniform(32, 55))
    base = float(rng.uniform(8.6, 10.5))
    y = float(rng.uniform(38, 60))

    # Letterhead: the supplier, somewhere at the top, usually larger than the rest.
    title = one(TITLES[kind][1] if test and rng.random() < 0.5 else TITLES[kind][0])
    big = float(rng.uniform(12, 20))
    head = one(["left", "right", "middle"])
    name_x = {"left": left, "right": right, "middle": W / 2 - len(supplier) * big * 0.27}[head]
    title_first = rng.random() < 0.3
    if title_first:
        s.put(title, left if head != "left" else right, y, big * 1.1, True, right=head == "left")
    s.put(supplier, name_x, y, big, rng.random() < 0.8, right=head == "right")
    y += big * 1.3
    for line in (
        f"{rng.integers(1, 300)} {one(STREETS)}, {one(TOWNS)}",
        f"{one(['Tel', 'Phone', 'T'])}: +{rng.integers(100, 900)} {rng.integers(100, 999)} {rng.integers(1000, 9999)}",
        f"{one(['VAT Reg. No.', 'BIN', 'Reg. No.', 'VAT ID'])} {rng.integers(10**8, 10**10)}",
    )[: int(rng.integers(1, 4))]:
        s.put(line, name_x if head != "middle" else W / 2 - len(line) * 2.1, y, base * 0.9, right=head == "right")
        y += base * 1.35
    y += float(rng.uniform(8, 26))
    if not title_first:
        where = one(["left", "middle", "right"])
        s.put(
            title,
            {"left": left, "middle": W / 2 - len(title) * 5, "right": right}[where],
            y,
            float(rng.uniform(13, 22)),
            True,
            right=where == "right",
        )
        y += float(rng.uniform(24, 34))

    # Who it is for, and the details beside it, below it or in a row of boxes.
    facts = [(label("number" if invoice else "note"), code), (label("date"), day.strftime(pattern))]
    if has_order:
        facts.append((label("po"), order))
    if has_due:
        facts.append((label("due"), due.strftime(pattern)))
    extra = [
        ("Customer No.", str(rng.integers(1000, 99999))),
        ("Delivery Date", (day + timedelta(days=1)).strftime(pattern)),
        ("Vehicle No.", f"DM-{rng.integers(11, 19)}-{rng.integers(1000, 9999)}"),
        ("Terms", one(["Net 30", "30 days", "Cash on delivery"])),
        ("Salesperson", one(["R. Karim", "M. Tamm", "J. Smith"])),
        ("Page", "1 of 1"),
        ("Our Ref.", f"R{rng.integers(100, 9999)}"),
    ]
    facts += [extra[i] for i in rng.permutation(len(extra))[: int(rng.integers(0, 3))]]
    if rng.random() < 0.5:
        facts = [facts[i] for i in rng.permutation(len(facts))]
    to = [one(["Bill To", "Customer", "Sold To", "Buyer", "To", "Deliver To"]), buyer, f"{rng.integers(1, 200)} {one(STREETS)}", one(TOWNS)]
    shape = one(["beside", "beside", "below", "boxes"])
    colon = one([":", ":", "", " :"])
    block_y = y
    to_right = shape == "beside" and rng.random() < 0.4
    for i, line in enumerate(to):
        s.put(line, right - 175 if to_right else left, y + i * base * 1.45, base if i != 1 else base * 1.08, i == 0 or rng.random() < 0.2)
    below = y + len(to) * base * 1.45
    if shape == "beside":
        x = left if to_right else float(rng.uniform(320, 370))
        gap = float(rng.uniform(82, 120))
        joined, far = rng.random() < 0.35, rng.random() < 0.3
        for i, (a, b) in enumerate(facts):
            at = block_y + i * base * 1.55
            if joined:
                s.put(f"{a}{colon} {b}", x, at, base)
            else:
                s.put(f"{a}{colon}", x, at, base, rng.random() < 0.5)
                s.put(b, x + 190 if far else x + gap, at, base, right=far)
        y = max(below, block_y + len(facts) * base * 1.55) + 16
    elif shape == "below":
        y = below + 12
        for i, (a, b) in enumerate(facts):
            s.put(f"{a}{colon} {b}", left + (i % 2) * 260, y + (i // 2) * base * 1.6, base)
        y += ((len(facts) + 1) // 2) * base * 1.6 + 14
    else:
        y = below + 16
        facts = facts[:5]
        step = (right - left) / len(facts)
        for i, (a, b) in enumerate(facts):
            s.put(a, left + i * step + 4, y, base * 0.88, rng.random() < 0.6)
            s.put(b, left + i * step + 4, y + base * 1.5, base)
        s.rules += [(left, y - 5, right, y - 5), (left, y + base * 2.9, right, y + base * 2.9)]
        y += base * 3.2 + 16

    # The table.
    wanted = ["text", "quantity", "price", "amount"] if invoice else ["text", "quantity"]
    units = rng.random() < 0.35
    numbered = rng.random() < 0.4
    ends = {"quantity": right - 170, "price": right - 92, "amount": right} if invoice else {"quantity": right - (60 if units else 0)}
    start = left + (26 if numbered else 0)
    if numbered:
        s.put(one(["#", "No", "SL"]), left, y, base, True)
    for c in wanted:
        s.put(label(c, COLUMNS), start if c == "text" else ends[c], y, base, True, right=c != "text")
    unit_x = right - 162 if invoice else right - 50
    if units:
        s.put("Unit", unit_x, y, base, True)
    s.rules.append((left, y + base * 1.45, right, y + base * 1.45))
    y += base * 2.0
    lead = float(rng.uniform(1.5, 2.2)) * base
    if len(rows) > 6:
        lead = min(lead, 1.6 * base)
    for i, r in enumerate(rows):
        if numbered:
            s.put(str(i + 1), left, y, base)
        s.put(r["text"], start, y, base)
        s.put(f"{r['quantity']:.0f}", ends["quantity"], y, base, right=True)
        if units:
            s.put(one(["pcs", "box", "kg", "roll"]), unit_x, y, base)
        if invoice:
            s.put(money(r["price"]), ends["price"], y, base, right=True)
            s.put(money(r["amount"]), ends["amount"], y, base, right=True)
        y += lead
    s.rules.append((left, y, right, y))
    y += 8

    if invoice:
        lines = []
        if freight:
            lines.append((one(["Freight", "Delivery charge"]), freight, ""))
        if rate:
            lines += [(label("net"), net, "net"), (label("tax").format(r=f"{rate:g}"), tax, "tax")]
        lines.append((label("total"), total, "total"))
        if rng.random() < 0.12:
            lines.append(("Paid", 0.0, ""))
        total_x = right - float(rng.uniform(150, 210))
        marked = one(["none", "total", "all"])
        for a, value, what in lines:
            strong = what == "total" and rng.random() < 0.8
            shown = money(value)
            if marked == "all" or (marked == "total" and what == "total"):
                shown = f"{sign}{shown}" if len(sign) == 1 else (f"{sign} {shown}" if style == "comma" else f"{shown} {sign}")
            s.put(a + one(["", ":"]), total_x, y, base * (1.12 if strong else 1), strong)
            s.put(shown, right, y, base * (1.12 if strong else 1), strong, right=True)
            y += base * 1.75
        if marked == "none":
            s.put(one([f"All amounts in {currency}", f"Currency: {currency}"]), left, y - base * 2, base * 0.9)
        y += 10
        s.put(
            one(
                [
                    f"IBAN EE38 2200 {rng.integers(1000, 9999)} {rng.integers(1000, 9999)}",
                    f"Account No. {rng.integers(10**9, 10**10)}",
                    "Thank you for your business",
                ]
            ),
            left,
            y,
            base * 0.9,
        )
    else:
        y += 26
        s.put(one(["Received by", "Received in good condition", "Checked by"]), left, y + 20, base)
        s.put(one(["Authorised signature", "Driver"]), right - 130, y + 20, base)
    return s
