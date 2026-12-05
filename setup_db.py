"""Базани яратади ва биринчи марта эски Excel файллардан маълумотни юклайди.

  python setup_db.py           — база йўқ бўлса яратади; бўш бўлса бошланғич юклашни қилади
  python setup_db.py --qayta   — бошланғич юклашни қайта қилади (Журнал алмаштирилади, касса фақат янгилари)
"""
import configparser
import glob
import os
import secrets
import sys

import db
import importers as im


def ensure_secret():
    c = configparser.ConfigParser()
    c.read(db.CONFIG_PATH, encoding="utf-8")
    if not c.get("web", "secret", fallback="").strip():
        c.set("web", "secret", secrets.token_hex(24))
        with open(db.CONFIG_PATH, "w", encoding="utf-8") as f:
            c.write(f)


def yukla(path):
    name = os.path.basename(path)
    try:
        p = im.parse_file(path, name)
        with db.connect() as con:
            r = im.apply(con, p)
        extra = f", avval bor edi: {r['bor_edi']}" if r["bor_edi"] else ""
        print(f"  OK  {name}: {r['qoshildi']} ta yozuv{extra}")
        if r["yangi_klientlar"]:
            print("      yangi klientlar:", ", ".join(r["yangi_klientlar"]))
        for w in p["ogohlantirish"][:10]:
            print("      !", w)
    except Exception as e:  # noqa
        print(f"  XATO {name}: {e}")


def main():
    ensure_secret()
    db.create_database()
    with db.connect() as con:
        n = con.execute("SELECT COUNT(*) n FROM yozuvlar").fetchone()["n"]
    if n and "--qayta" not in sys.argv:
        print(f"Bazada {n} ta yozuv bor — boshlang'ich yuklash kerak emas.")
        return
    b = db.cfg()["boshlangich"] if db.cfg().has_section("boshlangich") else {}
    print("Boshlang'ich yuklash...")
    for key in ("kuy_optom", "kassa"):
        path = b.get(key, "")
        if path and os.path.exists(path):
            yukla(path)
        else:
            print(f"  -   {key}: fayl topilmadi ({path}) — keyin saytdan yuklashingiz mumkin")
    papka = b.get("reyslar_papka", "")
    if papka and os.path.isdir(papka):
        for path in sorted(glob.glob(os.path.join(papka, "*.xls*"))):
            if not os.path.basename(path).startswith("~$"):
                yukla(path)
    with db.connect() as con:
        r = con.execute("SELECT COUNT(*) k, COALESCE(SUM(qarz) FILTER (WHERE holat='Актив'),0) q "
                        "FROM klient_qarzlari").fetchone()
    qarz = f"{float(r['q']):,.0f}".replace(",", " ")
    print(f"Tayyor. Klientlar: {r['k']}, jami qarz (aktiv): {qarz}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa
        print("\nXATO:", e)
        print("PostgreSQL yoqilganini va config.ini dagi [postgres] parol to'g'riligini tekshiring.")
        sys.exit(1)
