"""Web серверни ишга туширади: http://localhost:5000 (шу тармоқдаги телефондан ҳам кириш мумкин)."""
import datetime as dt
import logging
import os
import socket
import sys
import threading
import traceback
import webbrowser

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.log")
logging.basicConfig(filename=LOG, level=logging.WARNING, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(message)s")


def xato(matn):
    """Хатони экранга ва server.log га ёзади."""
    print(matn)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"\n===== {dt.datetime.now():%d.%m.%Y %H:%M:%S}\n{matn}\n")


def kut():
    """Oyna ochiq bo'lsa (kompyuterda) — Enter kutadi; serverda (systemd) — kutmaydi."""
    if sys.stdin and sys.stdin.isatty():
        input("Enter bosing...")


def quickedit_ochir():
    """Windows: konsol oynasiga sichqoncha bilan bosilsa (QuickEdit «belgilash» rejimi) dastur
    ekranga yozolmay to'xtab qoladi. Shu rejimni o'chiramiz."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)
    except Exception:  # noqa
        pass


def local_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def main():
    quickedit_ochir()
    import db
    import importers as im
    from app import app
    from waitress import serve

    port = db.cfg().getint("web", "port", fallback=5000)
    try:
        with db.connect() as con:
            con.execute("SELECT 1")
    except Exception as e:  # noqa
        xato(f"PostgreSQL bilan ulanib bo'lmadi: {e}\n"
             "config.ini dagi [postgres] parolini va PostgreSQL xizmati yoqilganini tekshiring.")
        kut()
        sys.exit(1)
    try:
        db.init_schema()   # янги жадваллар (масалан, сверка) бўлса қўшилади
    except Exception:  # noqa
        xato("Jadvallarni yangilashda xato:\n" + traceback.format_exc())
    try:
        papka = db.cfg().get("boshlangich", "reyslar_papka", fallback="")
        with db.connect() as con:
            n = im.sverka_papkadan(con, papka)
        if n:
            print(f"Sverka hisoblandi: {n} ta reys")
    except Exception:  # noqa
        xato("Sverka hisoblashda xato:\n" + traceback.format_exc())

    print("=" * 60)
    print(f" Kuy optom bazasi ishlayapti:  http://localhost:{port}")
    for ip in local_ips():
        print(f" Telefondan (shu Wi-Fi):       http://{ip}:{port}")
    print(" Bu oynani yopsangiz, sayt ham to'xtaydi.")
    print("=" * 60)
    if "--brauzer" in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    host = db.cfg().get("web", "host", fallback="").strip()
    if host:   # serverda: faqat 127.0.0.1 — tashqaridan faqat Cloudflare tunnel orqali
        listen = f"{host}:{port}"
    else:
        # IPv4 ва IPv6 (::1) — Cloudflare tunnel «localhost» ни ::1 деб очса ҳам ишлайди
        listen = f"0.0.0.0:{port}"
        try:
            socket.socket(socket.AF_INET6, socket.SOCK_STREAM).close()
            listen += f" [::]:{port}"
        except OSError:
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            xato(f"{port}-port band: sayt allaqachon ishlab turibdi (eski oyna yoki avtomatik ishga tushgan nusxa).\n"
                 "SAYT_kuy_baza.bat / 2_ishga_tushir.bat eskisini o'zi to'xtatadi — o'shalardan birini oching.")
            kut()
            sys.exit(1)
    serve(app, listen=listen, threads=8)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # noqa
        xato("Server ishga tushmadi:\n" + traceback.format_exc())
        kut()
