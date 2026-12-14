# -*- coding: utf-8 -*-
"""Клиент ҳисобини «Куй оптом» базасидан (PostgreSQL) ёки Excel файлдан ўқиш, расм (PNG) ва PDF ясаш."""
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


# ---------------- PostgreSQL база (kuy_baza) ----------------
# Маълумот энди аввал «Куй оптом» базасидан (Desktop\claude\kuy_baza) олинади.
# База топилмаса ёки уланиб бўлмаса — эскидек Excel файлдан ўқилади.
BAZA_CONFIG = os.path.join(os.path.dirname(PAPKA), "kuy_baza", "config.ini")
BAZA_KESH_SONIYA = 15          # база шунча сонияда бир янгидан ўқилади
_bkesh = {"vaqt": 0, "rows": None}
MANBA = "?"                     # охирги марта қаердан ўқилди: "база" ёки "Excel"


def _baza_ulanish():
    import configparser
    import psycopg
    c = configparser.ConfigParser()
    c.read(BAZA_CONFIG, encoding="utf-8")
    p = c["postgres"]
    return psycopg.connect(host=p.get("host", "localhost"), port=p.getint("port", 5432),
                           user=p.get("user", "postgres"), password=p.get("password", ""),
                           dbname=p.get("dbname", "kuy_optom"), connect_timeout=5)


def oqi_bazadan():
    import time
    if _bkesh["rows"] is not None and time.time() - _bkesh["vaqt"] < BAZA_KESH_SONIYA:
        return _bkesh["rows"]
    with _baza_ulanish() as con:
        cur = con.execute(
            "SELECT y.sana, k.nomi, y.tovar, y.soni, y.kg, y.narx, y.summa, y.tolangan, y.izoh "
            "FROM yozuvlar y JOIN klientlar k ON k.id = y.klient_id "
            "ORDER BY y.sana, y.tartib, y.id")
        rows = []
        for i, (s, kl, tv, sn, kg, nx, sm, tl, iz) in enumerate(cur):
            rows.append({
                "sana": s, "klient": kl.strip(), "tovar": tv or "",
                "soni": _son(sn), "kg": _son(kg), "narx": _son(nx),
                "summa": _son(sm), "tolangan": _son(tl),
                "izoh": iz or "", "kalit": float(i),
            })
    _bkesh.update(vaqt=time.time(), rows=rows)
    return rows


def oqi(excel_yol):
    """Ҳамма қаторларни қайтаради: аввал базадан, бўлмаса Excel'дан."""
    global MANBA
    if os.path.exists(BAZA_CONFIG):
        try:
            rows = oqi_bazadan()
            MANBA = "база"
            return rows
        except Exception as e:  # noqa
            print("⚠️ Базадан ўқиб бўлмади, Excel ишлатилади:", e)
    MANBA = "Excel"
    return oqi_excel(excel_yol)


def oqi_excel(excel_yol):
    """Ҳамма қаторларни Excel'дан қайтаради (файл ўзгармаган бўлса кешдан)."""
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


KUN = 10  # олдиндан неча кунлик ҳисоб кўрсатилади


def sanalarni_top(matn):
    """Матндан саналарни топади: «01.10.26 - 28.11.26» → (date, date). Топилмаса None."""
    import re
    s = []
    for d, m, y in re.findall(r"(\d{1,2})[./,-](\d{1,2})[./,-](\d{2,4})", matn or ""):
        y = int(y)
        if y < 100:
            y += 2000
        try:
            s.append(dt.date(y, int(m), int(d)))
        except ValueError:
            return None
    if not s:
        return None
    dan = s[0]
    gacha = s[1] if len(s) > 1 else dt.date.today()
    if gacha < dan:
        dan, gacha = gacha, dan
    return dan, gacha


OXIRGI_N = 10   # охирги KUN кунда бундан кам ҳаракат бўлса — охирги шунча ҳаракат кўрсатилади


def hisob(rows, klient, dan=None, gacha=None):
    """dan..gacha (иккаласи ҳам киради) давр учун ҳисоб. Олдиндан — охирги KUN кун;
    шу кунларда OXIRGI_N тадан кам ҳаракат бўлса — охирги OXIRGI_N та ҳаракат."""
    bugun = dt.date.today()
    if gacha is None:
        gacha = bugun
    avto = dan is None
    if dan is None:
        dan = gacha - dt.timedelta(days=KUN - 1)
    rs = sorted([r for r in rows if r["klient"].lower() == klient.lower()],
                key=lambda r: (r["sana"], r["kalit"]))
    tanlov = [r for r in rs if dan <= r["sana"] <= gacha]
    oldingi = [r for r in rs if r["sana"] < dan]
    if avto and len(tanlov) < OXIRGI_N and oldingi:
        kerak = OXIRGI_N - len(tanlov)          # етмаганини олдинги ҳаракатлардан тўлдирамиз
        tanlov = oldingi[-kerak:] + tanlov
        oldingi = oldingi[:-kerak]
        dan = tanlov[0]["sana"]
    qoldiq = sum(r["summa"] - r["tolangan"] for r in oldingi)
    qator, q = [], qoldiq
    for r in tanlov:
        q += r["summa"] - r["tolangan"]
        qator.append(dict(r, qarz=q))
    jami_qarz = sum(r["summa"] - r["tolangan"] for r in rs)
    return {
        "klient": klient, "dan": dan, "gacha": gacha, "oy_boshi": dan,
        "boshlangich": qoldiq, "oxirgi": q,
        "qatorlar": qator, "oy_kg": sum(r["kg"] for r in qator),
        "oy_soni": sum(r["soni"] for r in qator),
        "oy_summa": sum(r["summa"] for r in qator),
        "oy_tolangan": sum(r["tolangan"] for r in qator),
        "qarz": jami_qarz,
    }


def davr(h):
    return f"{h['dan']:%d.%m.%Y} – {h['gacha']:%d.%m.%Y}"


def f(x, kasr=0):
    if not x:
        return ""
    s = f"{x:,.{kasr}f}".replace(",", " ")
    return s


def _jadval(h):
    """Сарлавҳа + қаторлар (матн кўринишида)."""
    sar = ["Сана", "Товар номи", "Сони", "Олинган кг", "Нархи", "Суммаси",
           "Тўланган", "Қарздорлик", "Изох"]
    q = [["", "Бошланғич қолдиқ", "", "", "", "", "", f(h["boshlangich"]) or "0", ""]]
    for r in h["qatorlar"]:
        q.append([r["sana"].strftime("%d.%m.%Y"), str(r["tovar"]), f(r["soni"]),
                  f(r["kg"], 1), f(r["narx"]), f(r["summa"]), f(r["tolangan"]),
                  f(r["qarz"]) or "0", r["izoh"]])
    q.append(["Жами", "", f(h["oy_soni"]), f(h["oy_kg"], 1), "", f(h["oy_summa"]),
              f(h["oy_tolangan"]), f(h["oxirgi"]) or "0", ""])
    return sar, q


def _sarlavha(h):
    return davr(h)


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
    d.text((chap, 100), f"Шу даврда олгани: {f(h['oy_kg'],1) or '0'} кг   ·   "
           f"Шу даврда тўлагани: {f(h['oy_tolangan']) or '0'} сўм", font=fn, fill="black")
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
           Paragraph(f"Шу даврда олгани: {f(h['oy_kg'],1) or '0'} кг · "
                     f"Шу даврда тўлагани: {f(h['oy_tolangan']) or '0'} сўм", st3),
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
