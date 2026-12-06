"""Excel файлларни ўқиб, базага ёзиш.

Учта турдаги файл танилади:
  * рейс файли   — «Куй фура N кун» листлари ва «Збой» листи бор файл
  * касса файли  — «Банк» ва «Нахт» листлари (Сана, Клиент, Сумма, Изох)
  * «Куй оптом»  — эски асосий файл (Журнал, Рейслар, Тўловлар, Архив) — бошланғич юклаш учун
"""
import datetime as dt
import math
import re
import warnings
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

import openpyxl

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

NAXT_KLIENT = "naxtga"     # бу клиент қаторлари олинмайди
JAMI_SOZLAR = {"итого", "итог", "жами", "всего", "обш", "общ"}   # жами қатори — ундан кейин ўқилмайди


# ---------------------------------------------------------------- ёрдамчилар
def norm(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def low(v):
    return norm(v).lower()


def to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, (int, float)) and 30000 < v < 80000:
        return (dt.datetime(1899, 12, 30) + dt.timedelta(days=float(v))).date()
    if isinstance(v, str):
        s = v.strip()[:10]
        for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                return dt.datetime.strptime(s, fmt).date()
            except ValueError:
                pass
    return None


def num(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else float(v)
    s = str(v).replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def txt(v):
    s = norm(v)
    return s if s and s not in ("0", "None") else None


def find_header(rows, must, limit=20):
    """must — пастки регистрдаги устун номлари. Сарлавҳа қатори индекси ва {ном: устун} қайтаради."""
    for i, row in enumerate(rows[:limit]):
        names = {low(c): j for j, c in enumerate(row) if c is not None and norm(c)}
        if all(any(n == m or n.startswith(m) for n in names) for m in must):
            return i, names
    return None, None


def col(names, *variants):
    for v in variants:
        for n, j in names.items():
            if n == v:
                return j
    for v in variants:
        for n, j in names.items():
            if n.startswith(v):
                return j
    return None


def cell(row, j):
    return row[j] if j is not None and j < len(row) else None


def find_sana(rows, upto):
    """«Сана:» ёзилган катакнинг ўнг томонидаги санани топади."""
    for row in rows[: max(upto, 1)]:
        for j, c in enumerate(row):
            if low(c).rstrip(":") == "сана":
                for c2 in row[j + 1:]:
                    d = to_date(c2)
                    if d:
                        return d
    return None


def sheet_rows(ws):
    return [list(r) for r in ws.iter_rows(values_only=True)]


def open_wb(path):
    return openpyxl.load_workbook(path, data_only=True, read_only=True)


# ---------------------------------------------------------------- аниқлаш
RE_KUN = re.compile(r"^\s*(?:куй|қўй|qo'?y|kuy)\s*фура\s*(\d+)\s*кун", re.I)


def detect(wb):
    names = [s.strip() for s in wb.sheetnames]
    lows = [n.lower() for n in names]
    if "журнал" in lows and "рейслар" in lows:
        return "kuy_optom"
    if any(RE_KUN.match(n) for n in names):
        return "reys"
    if "банк" in lows or "нахт" in lows:
        return "kassa"
    return None


def parse_file(path, filename):
    wb = open_wb(path)
    try:
        kind = detect(wb)
        if kind == "reys":
            p = parse_reys(wb, filename)
        elif kind == "kassa":
            p = parse_kassa(wb)
        elif kind == "kuy_optom":
            p = parse_kuy_optom(wb)
        else:
            raise ValueError(
                "Файл тури танилмади. Рейс файли («Куй фура 1 кун» листлари), "
                "Касса файли («Банк», «Нахт» листлари) ёки «Куй оптом» файлини юкланг."
            )
    finally:
        wb.close()
    p["fayl"] = filename
    return p


def _empty(kind):
    return {"turi": kind, "yozuvlar": [], "reyslar": {}, "klientlar": [], "arxiv": [],
            "ogohlantirish": [], "otkazildi": Counter()}


def _row(**kw):
    base = dict(sana=None, klient=None, turi="Савдо", tovar=None, soni=None, tarozi_kg=None,
                kg=None, narx=None, summa=0.0, tolangan=0.0, tolov_turi=None, izoh=None,
                manba=None, manba_turi=None, reys=None, kun=None, tartib=0.5)
    base.update(kw)
    return base


# ---------------------------------------------------------------- рейс файли
def reys_raqami(wb, filename):
    for s in wb.sheetnames:
        m = re.match(r"^\s*(\d+)\s*(reys|рейс)", s, re.I)
        if m:
            return int(m.group(1))
    m = re.search(r"(\d+)\s*[_\- ]*\(?\s*(reys|рейс)", filename or "", re.I)
    if m:
        return int(m.group(1))
    return None


def parse_reys(wb, filename):
    p = _empty("reys")
    raqam = reys_raqami(wb, filename)
    if raqam is None:
        raise ValueError("Рейс рақами топилмади: файлда «122 reys» каби лист ёки файл номида рақам бўлсин.")
    p["reys_raqam"] = raqam

    days = []
    zboy = None
    for s in wb.sheetnames:
        m = RE_KUN.match(s.strip())
        if m:
            days.append((int(m.group(1)), s))
        elif s.strip().lower().startswith("збой"):
            zboy = s
    days.sort()

    seq = 0
    kun_sanalari = {}
    sotildi = {}
    for kun, sname in days:
        rows = sheet_rows(wb[sname])
        hi, names = find_header(rows, ["клиент"])
        if hi is None:
            p["ogohlantirish"].append(f"«{sname}»: «Клиент» сарлавҳаси топилмади, лист ўтказиб юборилди.")
            continue
        sana = find_sana(rows, hi + 1)
        if sana is None and kun_sanalari.get(1):
            sana = kun_sanalari[1] + dt.timedelta(days=kun - 1)
        kun_sanalari[kun] = sana
        c_kl = col(names, "клиент")
        c_tv = col(names, "товар номи")
        c_sn = col(names, "товар сони", "сони")
        c_tr = col(names, "обш олинган")
        c_nx = col(names, "нархи", "нарх")
        c_iz = col(names, "изох")
        c_sk = col(names, "скидкали гушт", "скидкали")
        for r in rows[hi + 1:]:
            kl = txt(cell(r, c_kl))
            if not kl:
                continue
            if kl.lower().rstrip(":") in JAMI_SOZLAR:
                break
            _sotildi(sotildi, txt(cell(r, c_tv)), num(cell(r, c_sn)), num(cell(r, c_tr)),
                     num(cell(r, c_sk)) if c_sk is not None else None, num(cell(r, c_nx)))
            if kl.lower() == NAXT_KLIENT:
                p["otkazildi"]["Naxtga"] += 1
                continue
            tarozi = num(cell(r, c_tr))
            kg = num(cell(r, c_sk)) if c_sk is not None else None
            if kg is None:
                kg = tarozi
            if not kg:
                p["otkazildi"]["кг ёзилмаган"] += 1
                continue
            narx = num(cell(r, c_nx))
            if narx is not None and 0 < narx < 1000:
                narx *= 1000
            if not narx:
                p["ogohlantirish"].append(f"{kun}-кун: {kl} — нарх ёзилмаган ({kg} кг), суммаси 0 бўлади.")
            seq += 1
            p["yozuvlar"].append(_row(
                sana=sana, klient=kl, turi="Савдо", tovar=txt(cell(r, c_tv)), soni=num(cell(r, c_sn)),
                tarozi_kg=tarozi, kg=kg, narx=narx, summa=(kg * narx if narx else 0.0),
                izoh=txt(cell(r, c_iz)), manba=f"{raqam} рейс {kun}-кун", manba_turi="рейс",
                reys=raqam, kun=kun, tartib=0.3 + seq * 1e-6))

    if not days:
        raise ValueError("«Куй фура N кун» листлари топилмади.")
    if any(d is None for d in kun_sanalari.values()):
        bad = [str(k) for k, d in kun_sanalari.items() if d is None]
        if any(r["sana"] is None for r in p["yozuvlar"]):
            raise ValueError(f"Сана топилмади ({', '.join(bad)}-кун). 1-кун листида «Сана:» ёнига сана ёзинг.")

    if zboy:
        rows = sheet_rows(wb[zboy])
        hi, names = find_header(rows, ["клиент"])
        if hi is not None:
            sana = find_sana(rows, hi + 1)
            c_sana = col(names, "сана")
            # Збой листида сана бўлмаса — савдо бўлган охирги кун санаси (бўш кун листлари ҳисобга олинмайди)
            last = max([r["sana"] for r in p["yozuvlar"] if r["sana"]], default=None) \
                or max([d for d in kun_sanalari.values() if d], default=None)
            c_kl = col(names, "клиент")
            c_tv = col(names, "товар номи")
            c_kg = col(names, "олинган кг", "кг")
            c_nx = col(names, "нархи", "нарх")
            c_iz = col(names, "изох")
            for r in rows[hi + 1:]:
                kl = txt(cell(r, c_kl))
                if not kl:
                    continue
                if kl.lower().rstrip(":") in JAMI_SOZLAR:
                    break
                if kl.lower() == NAXT_KLIENT:
                    p["otkazildi"]["Naxtga"] += 1
                    continue
                kg = num(cell(r, c_kg))
                if not kg:
                    continue
                narx = num(cell(r, c_nx))
                if narx is not None and 0 < narx < 1000:
                    narx *= 1000
                d = to_date(cell(r, c_sana)) if c_sana is not None else None
                seq += 1
                p["yozuvlar"].append(_row(
                    sana=d or sana or last, klient=kl, turi="Збой", tovar=txt(cell(r, c_tv)),
                    tarozi_kg=kg, kg=kg, narx=narx, summa=(kg * narx if narx else 0.0),
                    izoh=txt(cell(r, c_iz)), manba=f"{raqam} рейс Збой", manba_turi="рейс",
                    reys=raqam, kun=None, tartib=0.31 + seq * 1e-6))

    p["sverka"] = sverka(wb, sotildi)
    dates = [r["sana"] for r in p["yozuvlar"] if r["sana"]]
    p["reyslar"][raqam] = {"boshlanish": min(dates) if dates else None,
                           "tugash": max(dates) if dates else None, "fayl": filename}
    return p



# ---------------------------------------------------------------- сверка (келган / сотилган жонлик)
SVERKA_TURLARI = [   # (тартиб, келган тури, сотувдаги товар номи)
    (1, "Sovliq", "SOV (-1KG)"),
    (2, "Quchqor", "QO'CH (-1KG)"),
    (3, "Quzi", "QO'Z (-0,5KG)"),
    (4, "Quzi-Quchqor", "QO'Z-QO'CH (-1KG)"),
    (5, "Echki", "ECHKI (-0,5KG)"),
    (6, "Son", "SON"),
]


def _tur_kalit(s):
    """Харид листидаги тур номи ёки сотувдаги товар номини битта калитга келтиради."""
    t = re.sub(r"[^A-ZА-ЯЁЎҚҒҲ]", "", norm(s).upper().replace("ʻ", "").replace("‘", "").replace("’", ""))
    if not t:
        return None
    if ("QOZ" in t or "QUZI" in t or "KUZI" in t) and ("QOCH" in t or "QUCHQOR" in t or "KUCHKOR" in t):
        return "Quzi-Quchqor"
    if "QOZ" in t or "QUZI" in t or "KUZI" in t:
        return "Quzi"
    if "QOCH" in t or "QUCHQOR" in t or "KUCHKOR" in t:
        return "Quchqor"
    if t.startswith("SOV") or "SOVLIQ" in t:
        return "Sovliq"
    if "ECHKI" in t or "AXTA" in t:
        return "Echki"
    if t in ("SON", "СОН"):
        return "Son"
    return None


def _sotildi(acc, tovar, soni, tarozi, kg, narx):
    k = _tur_kalit(tovar)
    if not k or not soni:
        return
    a = acc.setdefault(k, {"soni": 0.0, "tarozi": 0.0, "kg": 0.0, "summa": 0.0})
    a["soni"] += soni
    a["tarozi"] += tarozi or 0
    a["kg"] += (kg if kg is not None else tarozi) or 0
    if narx and (kg or tarozi):
        a["summa"] += ((kg if kg is not None else tarozi) or 0) * (narx * 1000 if narx < 1000 else narx)


def _kelgan(wb):
    """«122 reys» листидан ҳар бир тур бўйича келган жонлик: сони, тарозида, тоза кг."""
    sheet = next((s for s in wb.sheetnames if re.match(r"^\s*\d+\s*(reys|рейс)", s, re.I)), None)
    if not sheet:
        return {}
    rows = sheet_rows(wb[sheet])
    # турлар ёзилган қатор ва «Qo'y soni» сарлавҳа қатори
    tr_i = next((i for i, r in enumerate(rows[:10]) if sum(1 for c in r if _tur_kalit(c)) >= 3), None)
    hd_i = next((i for i, r in enumerate(rows[:12]) if any(low(c).startswith("qo'y soni") or low(c).startswith("qoʻy soni") for c in r)), None)
    if tr_i is None or hd_i is None:
        return {}
    hdr = rows[hd_i]
    soni_cols = [j for j, c in enumerate(hdr) if low(c).replace("ʻ", "'").startswith("qo'y soni")]
    out = {}
    for j, c in enumerate(rows[tr_i]):
        k = _tur_kalit(c)
        if not k or k in out:
            continue
        q = max([x for x in soni_cols if x <= j], default=None)
        if q is None:
            continue
        cols = {low(hdr[x]).strip(): x for x in range(q, min(q + 6, len(hdr))) if hdr[x] is not None}
        c_tr = next((x for n, x in cols.items() if n.startswith("tarozida")), q + 1)
        c_tz = next((x for n, x in cols.items() if n.startswith("toza")), q + 4)
        a = {"soni": 0.0, "tarozi": 0.0, "kg": 0.0}
        for r in rows[hd_i + 1:]:
            lab = low(cell(r, q - 1))
            if lab.startswith("итого") or lab.startswith("жами"):
                # Excel'нинг ўз «итого» қатори бўлса, ўшани оламиз
                if num(cell(r, q)) is not None:
                    a = {"soni": num(cell(r, q)) or 0.0, "tarozi": num(cell(r, c_tr)) or 0.0,
                         "kg": num(cell(r, c_tz)) or 0.0}
                break
            v = num(cell(r, q))
            if v is None:
                continue
            a["soni"] += v
            a["tarozi"] += num(cell(r, c_tr)) or 0
            a["kg"] += num(cell(r, c_tz)) or 0
        out[k] = a
    return out


def sverka(wb, sotildi):
    kelgan = _kelgan(wb)
    res = []
    for tartib, tur, tovar in SVERKA_TURLARI:
        k, s = kelgan.get(tur), sotildi.get(tur)
        if not k and not s:
            continue
        k = k or {"soni": 0, "tarozi": 0, "kg": 0}
        s = s or {"soni": 0, "tarozi": 0, "kg": 0, "summa": 0}
        if not (k["soni"] or s["soni"]):
            continue
        res.append({"tartib": tartib, "tur": tur, "tovar": tovar,
                    "kelgan_soni": k["soni"], "kelgan_tarozi": k["tarozi"], "kelgan_kg": k["kg"],
                    "sotilgan_soni": s["soni"], "sotilgan_tarozi": s["tarozi"], "sotilgan_kg": s["kg"],
                    "sotilgan_summa": s["summa"]})
    return res


def save_sverka(cur, reys_id, rows):
    cur.execute("DELETE FROM reys_sverka WHERE reys_id=%s", (reys_id,))
    cur.executemany(
        "INSERT INTO reys_sverka (reys_id, tartib, tur, tovar, kelgan_soni, kelgan_tarozi, kelgan_kg, "
        "sotilgan_soni, sotilgan_tarozi, sotilgan_kg, sotilgan_summa) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        [(reys_id, r["tartib"], r["tur"], r["tovar"], D(r["kelgan_soni"], "0.01"), D(r["kelgan_tarozi"], "0.001"),
          D(r["kelgan_kg"], "0.001"), D(r["sotilgan_soni"], "0.01"), D(r["sotilgan_tarozi"], "0.001"),
          D(r["sotilgan_kg"], "0.001"), D(r["sotilgan_summa"], "0.01")) for r in rows])


def sverka_papkadan(con, papka):
    """Рейслар папкасидаги файллардан сверкаси йўқ рейслар учун фақат сверкани ҳисоблайди (ёзувларга тегмайди)."""
    import glob
    import os
    n = 0
    if not papka or not os.path.isdir(papka):
        return 0
    yoq = {r["raqam"]: r["id"] for r in con.execute(
        "SELECT r.id, r.raqam FROM reyslar r WHERE NOT EXISTS (SELECT 1 FROM reys_sverka s WHERE s.reys_id=r.id)")}
    for path in sorted(glob.glob(os.path.join(papka, "*.xls*"))):
        if os.path.basename(path).startswith("~$") or not yoq:
            continue
        try:
            wb = open_wb(path)
            try:
                if detect(wb) != "reys":
                    continue
                raqam = reys_raqami(wb, os.path.basename(path))
                if raqam not in yoq:
                    continue
                p = parse_reys(wb, os.path.basename(path))
            finally:
                wb.close()
            save_sverka(con.cursor(), yoq.pop(raqam), p.get("sverka", []))
            n += 1
        except Exception:  # noqa
            continue
    con.commit()
    return n

# ---------------------------------------------------------------- касса файли
def parse_kassa(wb):
    p = _empty("kassa")
    seq = 0
    for s in wb.sheetnames:
        name = s.strip()
        if name.lower() in ("клиентлар", "клиент"):
            continue
        rows = sheet_rows(wb[s])
        hi, names = find_header(rows, ["сана", "клиент", "сумма"])
        if hi is None:
            continue
        c_sa, c_kl = col(names, "сана"), col(names, "клиент")
        c_sm, c_iz = col(names, "сумма"), col(names, "изох")
        for i, r in enumerate(rows[hi + 1:], start=hi + 2):
            kl = txt(cell(r, c_kl))
            sm = num(cell(r, c_sm))
            if not kl or not sm:
                continue
            d = to_date(cell(r, c_sa))
            if d is None:
                p["ogohlantirish"].append(f"«{name}» {i}-қатор: {kl} {sm:,.0f} — сана йўқ, олинмади.")
                continue
            seq += 1
            p["yozuvlar"].append(_row(
                sana=d, klient=kl, turi="Тўлов", tovar=f"Тўлов ({name})", tolangan=sm,
                tolov_turi=name, izoh=txt(cell(r, c_iz)), manba=name, manba_turi="касса",
                tartib=0.7 + seq * 1e-6))
    if not p["yozuvlar"]:
        raise ValueError("Касса файлида тўлов топилмади (Сана, Клиент, Сумма устунлари керак).")
    return p


# ---------------------------------------------------------------- «Куй оптом» (бошланғич)
def _frac(v, default):
    v = num(v)
    if v is None:
        return default
    return v - math.floor(v)


def parse_kuy_optom(wb):
    p = _empty("kuy_optom")
    lows = {s.strip().lower(): s for s in wb.sheetnames}

    if "клиентлар" in lows:
        rows = sheet_rows(wb[lows["клиентлар"]])
        hi, names = find_header(rows, ["№", "клиент"])
        if hi is not None:
            c = col(names, "клиент")
            for r in rows[hi + 1:]:
                n = txt(cell(r, c))
                if n:
                    p["klientlar"].append(n)
    if "архив" in lows:
        for r in sheet_rows(wb[lows["архив"]])[1:]:
            n = txt(r[0] if r else None)
            if n:
                p["arxiv"].append(n)

    def read(sheet, kind):
        rows = sheet_rows(wb[lows[sheet]])
        hi, names = find_header(rows, ["сана", "клиент"])
        if hi is None:
            return
        c = {k: col(names, k) for k in ["сана", "клиент", "товар номи", "сони", "олинган кг",
                                         "нархи", "суммаси", "тўланган", "изох", "манба", "калит"]}
        for i, r in enumerate(rows[hi + 1:], start=hi + 2):
            kl = txt(cell(r, c["клиент"]))
            if not kl:
                continue
            d = to_date(cell(r, c["сана"]))
            if d is None:
                p["ogohlantirish"].append(f"«{sheet}» {i}-қатор: {kl} — сана йўқ, олинмади.")
                continue
            summa = num(cell(r, c["суммаси"])) or 0.0
            tol = num(cell(r, c["тўланган"])) or 0.0
            kg = num(cell(r, c["олинган кг"]))
            narx = num(cell(r, c["нархи"]))
            if not summa and kg and narx:
                summa = kg * narx
            if not summa and not tol and not kg:
                p["otkazildi"][f"{sheet}: бўш қатор"] += 1
                continue
            tovar = txt(cell(r, c["товар номи"]))
            manba = txt(cell(r, c["манба"]))
            row = _row(sana=d, klient=kl, tovar=tovar, soni=num(cell(r, c["сони"])), kg=kg or None,
                       narx=narx or None, summa=summa, tolangan=tol, izoh=txt(cell(r, c["изох"])),
                       manba=manba)
            if kind == "журнал":
                row["manba_turi"] = "журнал"
                row["manba"] = manba or "Журнал (қўлда)"
                row["tartib"] = _frac(cell(r, c["калит"]), 0.5)
                if tovar and tovar.lower().startswith("бошланғич"):
                    row["turi"] = "Қолдиқ"
                elif summa:
                    row["turi"] = "Савдо"
                else:
                    row["turi"] = "Тўлов"
            elif kind == "рейс":
                m = re.search(r"(\d+)\s*рейс", manba or "")
                if not m:
                    p["ogohlantirish"].append(f"«Рейслар» {i}-қатор: манбада рейс рақами йўқ ({manba}).")
                    continue
                rq = int(m.group(1))
                km = re.search(r"(\d+)\s*-\s*кун", manba or "")
                row.update(manba_turi="рейс", reys=rq, kun=int(km.group(1)) if km else None,
                           turi="Збой" if "збой" in (manba or "").lower() else "Савдо",
                           tarozi_kg=None, tartib=_frac(cell(r, c["калит"]), 0.3))
                rr = p["reyslar"].setdefault(rq, {"boshlanish": d, "tugash": d, "fayl": "Куй оптом: Рейслар"})
                rr["boshlanish"] = min(rr["boshlanish"], d)
                rr["tugash"] = max(rr["tugash"], d)
            else:  # тўлов
                row.update(manba_turi="касса", turi="Тўлов", tolov_turi=manba or "Банк",
                           summa=0.0, tovar=tovar or f"Тўлов ({manba})",
                           tartib=_frac(cell(r, c["калит"]), 0.7))
            p["yozuvlar"].append(row)

    for sheet, kind in (("журнал", "журнал"), ("рейслар", "рейс"), ("тўловлар", "тўлов")):
        if sheet in lows:
            read(sheet, kind)
    return p


# ---------------------------------------------------------------- базага ёзиш
def D(v, q):
    if v is None:
        return None
    return Decimal(str(v)).quantize(Decimal(q), rounding=ROUND_HALF_UP)


def _date(v):
    if v is None or isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(v)


def _klient_map(cur):
    return {r["nomi"].lower(): r["id"] for r in cur.execute("SELECT id, nomi FROM klientlar").fetchall()}


def _kassa_key(tolov_turi, sana, klient_id, tolangan, izoh):
    return (tolov_turi or "", _date(sana), klient_id, D(tolangan, "0.01"), (izoh or "").strip().lower())


def apply(con, p, dry_run=False, user_id=None):
    """Таҳлил қилинган файлни базага ёзади. dry_run=True бўлса, ҳеч нарса сақланмайди — фақат натижа."""
    res = {"yangi_klientlar": [], "qoshildi": 0, "bor_edi": 0, "ochirildi": 0,
           "almashtirilgan_reyslar": [], "summa": 0.0, "tolangan": 0.0, "kg": 0.0}
    cur = con.cursor()
    try:
        yid = cur.execute(
            "INSERT INTO yuklashlar (turi, fayl_nomi, foydalanuvchi_id) VALUES (%s, %s, %s) RETURNING id",
            (p["turi"], p.get("fayl"), user_id)).fetchone()["id"]

        kmap = _klient_map(cur)
        arxiv = {a.lower() for a in p.get("arxiv", [])}
        for n in list(p.get("klientlar", [])) + list(p.get("arxiv", [])) + [r["klient"] for r in p["yozuvlar"]]:
            if n.lower() not in kmap:
                kid = cur.execute(
                    "INSERT INTO klientlar (nomi, holat) VALUES (%s, %s) RETURNING id",
                    (n, "Архив" if n.lower() in arxiv else "Актив")).fetchone()["id"]
                kmap[n.lower()] = kid
                if p["turi"] != "kuy_optom" or n.lower() not in {x.lower() for x in p.get("klientlar", [])} | arxiv:
                    res["yangi_klientlar"].append(n)
        if arxiv:
            cur.execute("UPDATE klientlar SET holat='Архив' WHERE lower(nomi) = ANY(%s)", (list(arxiv),))

        # рейслар: ўша рақамли эски ёзувлар ўчирилиб, янгиси ёзилади
        reys_ids = {}
        for raqam, info in p.get("reyslar", {}).items():
            raqam = int(raqam)
            old = cur.execute(
                "SELECT r.id, COUNT(y.id) n, COALESCE(SUM(y.summa),0) s FROM reyslar r "
                "LEFT JOIN yozuvlar y ON y.reys_id=r.id WHERE r.raqam=%s GROUP BY r.id", (raqam,)).fetchone()
            if old:
                if old["n"]:
                    res["almashtirilgan_reyslar"].append({"raqam": raqam, "qatorlar": old["n"], "summa": float(old["s"])})
                res["ochirildi"] += old["n"]
                cur.execute("DELETE FROM yozuvlar WHERE reys_id=%s", (old["id"],))
                cur.execute("UPDATE reyslar SET boshlanish=%s, tugash=%s, fayl_nomi=%s, yuklangan=now() WHERE id=%s",
                            (_date(info["boshlanish"]), _date(info["tugash"]), info.get("fayl"), old["id"]))
                reys_ids[raqam] = old["id"]
            else:
                reys_ids[raqam] = cur.execute(
                    "INSERT INTO reyslar (raqam, boshlanish, tugash, fayl_nomi) VALUES (%s,%s,%s,%s) RETURNING id",
                    (raqam, _date(info["boshlanish"]), _date(info["tugash"]), info.get("fayl"))).fetchone()["id"]

        if p["turi"] == "reys" and p.get("sverka") is not None:
            save_sverka(cur, reys_ids[int(p["reys_raqam"])], p["sverka"])

        if p["turi"] == "kuy_optom":
            n = cur.execute("DELETE FROM yozuvlar WHERE manba_turi='журнал'").rowcount
            res["ochirildi"] += n

        # касса тўловлари: базада бор бўлганлари қайта ёзилмайди
        bor = Counter()
        if any(r["manba_turi"] == "касса" for r in p["yozuvlar"]):
            for r in cur.execute(
                    "SELECT tolov_turi, sana, klient_id, tolangan, izoh FROM yozuvlar WHERE manba_turi='касса'"):
                bor[_kassa_key(r["tolov_turi"], r["sana"], r["klient_id"], r["tolangan"], r["izoh"])] += 1

        batch = []
        for r in p["yozuvlar"]:
            kid = kmap[r["klient"].lower()]
            if r["manba_turi"] == "касса":
                k = _kassa_key(r["tolov_turi"], r["sana"], kid, r["tolangan"], r["izoh"])
                if bor[k] > 0:
                    bor[k] -= 1
                    res["bor_edi"] += 1
                    continue
            batch.append((
                _date(r["sana"]), kid, r["turi"], r["tovar"], D(r["soni"], "0.01"), D(r["tarozi_kg"], "0.001"),
                D(r["kg"], "0.001"), D(r["narx"], "0.01"), D(r["summa"] or 0, "0.01"), D(r["tolangan"] or 0, "0.01"),
                r["tolov_turi"], r["izoh"], r["manba"], r["manba_turi"],
                reys_ids.get(int(r["reys"])) if r.get("reys") is not None else None,
                r.get("kun"), r.get("tartib") or 0.5, yid, user_id))
            res["summa"] += r["summa"] or 0
            res["tolangan"] += r["tolangan"] or 0
            res["kg"] += r["kg"] or 0
        cur.executemany(
            "INSERT INTO yozuvlar (sana, klient_id, turi, tovar, soni, tarozi_kg, kg, narx, summa, tolangan, "
            "tolov_turi, izoh, manba, manba_turi, reys_id, kun, tartib, yuklash_id, kiritgan_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", batch)
        res["qoshildi"] = len(batch)
        cur.execute("UPDATE yuklashlar SET qoshildi=%s, otkazildi=%s, ochirildi=%s, izoh=%s WHERE id=%s",
                    (res["qoshildi"], res["bor_edi"], res["ochirildi"],
                     ", ".join(f"{r['raqam']}-рейс алмаштирилди" for r in res["almashtirilgan_reyslar"]) or None, yid))
    except Exception:
        con.rollback()
        raise
    if dry_run:
        con.rollback()
    else:
        con.commit()
    return res


# ---------------------------------------------------------------- JSON учун
def to_json(p):
    out = dict(p)
    out["otkazildi"] = dict(p["otkazildi"])
    out["yozuvlar"] = [{k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in r.items()} for r in p["yozuvlar"]]
    out["reyslar"] = {str(k): {kk: (vv.isoformat() if isinstance(vv, dt.date) else vv) for kk, vv in v.items()}
                      for k, v in p["reyslar"].items()}
    return out
