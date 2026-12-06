"""Фавқулодда кириш: бот ишламаса ҳам сайтга кириш учун бир марталик ҳавола.
Фақат шу компьютерда ишга туширилади (9_favqulodda_kirish.bat)."""
import db
import foydalanuvchi as fy


def main():
    c = db.cfg()
    port = c.get("web", "port", fallback="5000")
    with db.connect() as con:
        fy.tayyorla(con)
        u = con.execute("SELECT * FROM foydalanuvchilar WHERE rol='admin' AND holat='faol' ORDER BY id LIMIT 1").fetchone()
        if not u:
            tellar = sorted(fy.admin_tellar(c))
            if not tellar:
                print("config.ini да [auth] admin_telefon ёзилмаган.")
                return
            u = con.execute("INSERT INTO foydalanuvchilar (telefon, rol, holat) VALUES (%s,'admin','faol') RETURNING *",
                            (tellar[0],)).fetchone()
            con.commit()
        token = fy.token_yarat(con, u["id"], daqiqa=10)
        fy.jurnal(con, u["id"], "Фавқулодда кириш ҳаволаси", "favqulodda_kirish.py")
        con.commit()
    print("\nБир марталик кириш ҳаволаси (10 дақиқа амал қилади):\n")
    print(f"  Шу компьютерда:  http://127.0.0.1:{port}/kirish/{token}")
    print(f"  Интернетдан:     https://sifatmeat.uz/kirish/{token}\n")
    print(f"Админ: {fy.nomi(u)}")


if __name__ == "__main__":
    main()
