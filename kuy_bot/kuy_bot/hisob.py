# -*- coding: utf-8 -*-
"""«Куй оптом» файлидан клиент ҳисобини ўқиш, расм (PNG) ва PDF ясаш."""
import os, shutil, tempfile, datetime as dt
import openpyxl
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import ParagraphStyle

PAPKA = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(PAPKA, "fonts", "DejaVuSans.ttf")
FONT_B = os.path.join(PAPKA, "fonts", "DejaVuSans-Bold.ttf")
pdfmetrics.registerFont(TTFont("DV", FONT))
pdfmetrics.registerFont(TTFont("DVB", FONT_B))

LISTLAR = ["Журнал", "Рейслар", "Тўловлар"]
OYLAR = ["", "январь", "февраль", "март", "апрель", "май", "июнь", "июль",
         "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]

_kesh = {"mtime": None, "rows": None}


def _son(x):
    if x is None or x == "":
        return 0
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0


def _sana(x):
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    if isinstance(x, (int, float)) and x > 30000:  # Excel сериал рақами
        return (dt.datetime(1899, 12, 30) + dt.timedelta(days=float(x))).date()
    if isinstance(x, str):
        for f in ("%d.%m.%Y", "%Y-%m-%d"):
            try:
                return dt.datetime.strptime(x.strip()[:10], f).date()
            except ValueError:
                pass
    return None


def oqi(excel_yol):
    """Ҳамма қаторларни қайтаради (файл ўзгармаган бўлса кешдан)."""
    mt = os.path.getmtime(excel_yol)
    if _kesh["mtime"] == mt:
        return _kesh["rows"]
    # Excel очиқ турса ҳам ўқиш учун нусхасини оламиз
    tmp = os.path.join(tempfile.gettempdir(), "kuy_bot_nusxa.xlsx")
    shutil.copy2(excel_yol, tmp)
    wb = openpyxl.load_workbook(tmp, data_only=True, read_only=True)
    rows = []
    for lst in LISTLAR:
        if lst not in wb.sheetnames:
            continue
        for r in wb[lst].iter_rows(min_row=2, max_col=11, values_only=True):
            r = list(r) + [None] * (11 - len(r))
            s, kl = _sana(r[0]), r[1]
            if not s or not kl or not str(kl).strip():
                continue
            rows.append({
                "sana": s, "klient": str(kl).strip(), "tovar": r[2] or "",
                "soni": _son(r[3]), "kg": _son(r[4]), "narx": _son(r[5]),
                "summa": _son(r[6]), "tolangan": _son(r[7]),
                "izoh": "" if r[8] is None else str(r[8]),
                "kalit": _son(r[10]),
            })
    wb.close()
    _kesh.update(mtime=mt, rows=rows)
    return rows


def klientlar(rows):
    return sorted({r["klient"] for r in rows}, key=str.lower)


def topish(rows, matn):
    """Ном бўйича клиент излаш: аниқ мос келса — битта, бўлмаса ўхшашлари."""
    m = matn.strip().lower()
    hammasi = klientlar(rows)
    aniq = [k for k in hammasi if k.lower() == m]
    if aniq:
        return aniq
    return [k for k in hammasi if m in k.lower()]


def hisob(rows, klient, oy_boshi=None):
    """oy_boshi — қайси ойдан (date). Қайтаради: dict."""
    if oy_boshi is None:
        b = dt.date.today()
        oy_boshi = b.replace(day=1)
    oy_oxiri = (oy_boshi.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    rs = sorted([r for r in rows if r["klient"].lower() == klient.lower()],
                key=lambda r: (r["sana"], r["kalit"]))
    qoldiq = sum(r["summa"] - r["tolangan"] for r in rs if r["sana"] < oy_boshi)
    qator, q = [], qoldiq
    for r in rs:
        if oy_boshi <= r["sana"] < oy_oxiri:
            q += r["summa"] - r["tolangan"]
            qator.append(dict(r, qarz=q))
    jami_qarz = sum(r["summa"] - r["tolangan"] for r in rs)
    return {
        "klient": klient, "oy_boshi": oy_boshi, "boshlangich": qoldiq,
        "qatorlar": qator, "oy_kg": sum(r["kg"] for r in qator),
        "oy_soni": sum(r["soni"] for r in qator),
        "oy_summa": sum(r["summa"] for r in qator),
        "oy_tolangan": sum(r["tolangan"] for r in qator),
        "qarz": jami_qarz,
    }


def f(x, kasr=0):
    if not x:
        return ""
    s = f"{x:,.{kasr}f}".replace(",", " ")
    return s


def _jadval(h):
    """Сарлавҳа + қаторлар (матн кўринишида)."""
    sar = ["Сана", "Товар номи", "Сони", "Олинган кг", "Нархи", "Суммаси",
           "Тўланган", "Қарздорлик", "Изох"]
    q = [["", "Ой бошига қолдиқ", "", "", "", "", "", f(h["boshlangich"]) or "0", ""]]
    for r in h["qatorlar"]:
        q.append([r["sana"].strftime("%d.%m.%Y"), str(r["tovar"]), f(r["soni"]),
                  f(r["kg"], 1), f(r["narx"]), f(r["summa"]), f(r["tolangan"]),
                  f(r["qarz"]) or "0", r["izoh"]])
    q.append(["Жами", "", f(h["oy_soni"]), f(h["oy_kg"], 1), "", f(h["oy_summa"]),
              f(h["oy_tolangan"]), f(h["qarz"]) or "0", ""])
    return sar, q


def _sarlavha(h):
    o = h["oy_boshi"]
    return f"{OYLAR[o.month]} {o.year}"


def rasm(h, chiqish):
    sar, q = _jadval(h)
    W = [118, 190, 60, 105, 90, 130, 130, 135, 150]
    fn = ImageFont.truetype(FONT, 16)
    fb = ImageFont.truetype(FONT_B, 16)
    fk = ImageFont.truetype(FONT_B, 24)
    rh, top, chap = 32, 140, 20
    w = sum(W) + 2 * chap
    hh = top + rh * (len(q) + 1) + 50
    im = Image.new("RGB", (w, hh), "white")
    d = ImageDraw.Draw(im)
    d.text((chap, 14), f"Клиент ҳисоби: {h['klient']}", font=fk, fill="black")
    d.text((w - chap, 20), f"{_sarlavha(h)}  ·  {dt.date.today():%d.%m.%Y}",
           font=fn, fill=(90, 90, 90), anchor="ra")
    d.text((chap, 56), f"Ҳозирги қарзи: {f(h['qarz']) or '0'} сўм", font=fk,
           fill=(200, 0, 0) if h["qarz"] > 0 else (0, 130, 0))
    d.text((chap, 100), f"Шу ой олгани: {f(h['oy_kg'],1) or '0'} кг   ·   "
           f"Шу ой тўлагани: {f(h['oy_tolangan']) or '0'} сўм", font=fn, fill="black")
    d.rectangle([chap, top, w - chap, top + rh], fill=(31, 73, 125))
    x = chap
    for i, t in enumerate(sar):
        d.text((x + W[i] / 2, top + rh / 2), t, font=fb, fill="white", anchor="mm")
        x += W[i]
    for j, l in enumerate(q):
        y = top + rh * (j + 1)
        oxirgi, birinchi = j == len(q) - 1, j == 0
        if birinchi or oxirgi:
            d.rectangle([chap, y, w - chap, y + rh], fill=(255, 242, 204))
        elif j % 2 == 0:
            d.rectangle([chap, y, w - chap, y + rh], fill=(243, 243, 243))
        shr = fb if (birinchi or oxirgi) else fn
        x = chap
        for i, t in enumerate(l):
            t = str(t)
            if i in (0, 1, 8):
                while d.textlength(t, font=shr) > W[i] - 10 and len(t) > 1:
                    t = t[:-1]
                d.text((x + 5, y + rh / 2), t, font=shr, fill="black", anchor="lm")
            else:
                d.text((x + W[i] - 6, y + rh / 2), t, font=shr, fill="black", anchor="rm")
            x += W[i]
        d.line([chap, y + rh, w - chap, y + rh], fill=(205, 205, 205))
    im.save(chiqish)
    return chiqish


def pdf(h, chiqish):
    sar, q = _jadval(h)
    doc = SimpleDocTemplate(chiqish, pagesize=landscape(A4), leftMargin=12 * mm,
                            rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Ҳисоб {h['klient']}")
    st1 = ParagraphStyle("s1", fontName="DVB", fontSize=16, leading=20)
    st2 = ParagraphStyle("s2", fontName="DVB", fontSize=14, leading=18,
                         textColor=colors.HexColor("#C00000" if h["qarz"] > 0 else "#008000"))
    st3 = ParagraphStyle("s3", fontName="DV", fontSize=10, leading=14)
    hc = ParagraphStyle("hc", fontName="DV", fontSize=8.5, leading=10)
    els = [Paragraph(f"Клиент ҳисоби: {h['klient']}", st1),
           Paragraph(f"{_sarlavha(h)} · тузилди {dt.date.today():%d.%m.%Y}", st3),
           Spacer(1, 3 * mm),
           Paragraph(f"Ҳозирги қарзи: {f(h['qarz']) or '0'} сўм", st2),
           Paragraph(f"Шу ой олгани: {f(h['oy_kg'],1) or '0'} кг · "
                     f"Шу ой тўлагани: {f(h['oy_tolangan']) or '0'} сўм", st3),
           Spacer(1, 4 * mm)]
    data = [sar] + [[c if i not in (1, 8) else Paragraph(str(c), hc)
                     for i, c in enumerate(r)] for r in q]
    cw = [24, 45, 14, 24, 22, 30, 30, 32, 52]
    t = Table(data, colWidths=[c * mm for c in cw], repeatRows=1)
    sty = [
        ("FONT", (0, 0), (-1, -1), "DV", 9),
        ("FONT", (0, 0), (-1, 0), "DVB", 9),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F497D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("ALIGN", (2, 1), (7, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#FFF2CC")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FFF2CC")),
        ("FONT", (0, 1), (-1, 1), "DVB", 9),
        ("FONT", (0, -1), (-1, -1), "DVB", 9),
    ]
    for i in range(2, len(data) - 1):
        if i % 2 == 1:
            sty.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F3F3F3")))
    t.setStyle(TableStyle(sty))
    els.append(t)
    doc.build(els)
    return chiqish
