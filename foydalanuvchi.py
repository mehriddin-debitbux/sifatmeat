"""Фойдаланувчилар ва ҳуқуқлар (сайт ҳам, Telegram бот ҳам шу модулни ишлатади).

Роллар:  read  — кўриш ва Excel'га экспорт
         write — + клиент, савдо, тўлов, Excel юклаш
         admin — + фойдаланувчиларни бошқариш, клиент/рейсни ўчириш, амаллар журнали
Админ фақат config.ini [auth] admin_telefon орқали бўлади (бот орқали админ қилиб бўлмайди).
"""
import datetime as dt
import hashlib
import re
import secrets

from psycopg.rows import dict_row

ROLLAR = ("read", "write", "admin")
DARAJA = {"read": 1, "write": 2, "admin": 3}
ROL_NOMI = {"read": "👁 Read", "write": "✍️ Write", "admin": "👑 Admin"}
TOKEN_DAQIQA = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS foydalanuvchilar (
    id             serial PRIMARY KEY,
    telegram_id    bigint,
    telefon        text,
    ism            text,
    username       text,
    rol            text NOT NULL DEFAULT 'read' CHECK (rol IN ('read','write','admin')),
    holat          text NOT NULL DEFAULT 'faol' CHECK (holat IN ('faol','kutilmoqda','ochirilgan')),
    qoshgan_id     integer REFERENCES foydalanuvchilar(id),
    qoshilgan      timestamptz NOT NULL DEFAULT now(),
    oxirgi_kirish  timestamptz,
    ochirilgan     timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS foydalanuvchilar_tg_uq ON foydalanuvchilar (telegram_id)
    WHERE holat <> 'ochirilgan' AND telegram_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS foydalanuvchilar_tel_uq ON foydalanuvchilar (telefon)
    WHERE holat = 'kutilmoqda';

CREATE TABLE IF NOT EXISTS kirish_tokenlari (
    xesh             text PRIMARY KEY,
    foydalanuvchi_id integer NOT NULL REFERENCES foydalanuvchilar(id) ON DELETE CASCADE,
    muddati          timestamptz NOT NULL,
    ishlatildi       timestamptz
);

CREATE TABLE IF NOT EXISTS amallar_jurnali (
    id               bigserial PRIMARY KEY,
    vaqt             timestamptz NOT NULL DEFAULT now(),
    foydalanuvchi_id integer REFERENCES foydalanuvchilar(id),
    amal             text NOT NULL,
    tafsilot         text,
    ip               text
);
CREATE INDEX IF NOT EXISTS amallar_jurnali_vaqt_ix ON amallar_jurnali (vaqt DESC);

ALTER TABLE yozuvlar   ADD COLUMN IF NOT EXISTS kiritgan_id    integer REFERENCES foydalanuvchilar(id);
ALTER TABLE yozuvlar   ADD COLUMN IF NOT EXISTS ozgartirgan_id integer REFERENCES foydalanuvchilar(id);
ALTER TABLE yozuvlar   ADD COLUMN IF NOT EXISTS ozgartirilgan  timestamptz;
ALTER TABLE yuklashlar ADD COLUMN IF NOT EXISTS foydalanuvchi_id integer REFERENCES foydalanuvchilar(id);

-- Saytdan «Клиентга юбориш» / «NASIYA гуруҳига» — navbatga yoziladi, Telegram bot o'zi yuboradi
CREATE TABLE IF NOT EXISTS yuborish_navbati (
    id               serial PRIMARY KEY,
    vaqt             timestamptz NOT NULL DEFAULT now(),
    klient_id        integer REFERENCES klientlar(id) ON DELETE CASCADE,
    klient_nomi      text NOT NULL,
    qayerga          text NOT NULL CHECK (qayerga IN ('klient','nasiya')),
    dan              date,
    gacha            date,
    foydalanuvchi_id integer REFERENCES foydalanuvchilar(id),
    holat            text NOT NULL DEFAULT 'kutilmoqda' CHECK (holat IN ('kutilmoqda','yuborildi','xato')),
    xabar            text,
    tugadi           timestamptz
);
CREATE INDEX IF NOT EXISTS yuborish_navbati_holat_ix ON yuborish_navbati (holat, id);
"""


def tayyorla(con):
    """Жадвалларни яратади (бор бўлса тегмайди)."""
    con.execute(SCHEMA)
    con.commit()


def _cur(con):
    return con.cursor(row_factory=dict_row)


def tel_norm(s):
    """'+998 90 123-45-67', '901234567' → '998901234567'. Нотўғри бўлса None."""
    r = re.sub(r"\D", "", str(s or ""))
    if len(r) == 9:
        r = "998" + r
    return r if 9 <= len(r) <= 15 else None


def tel_chiroy(t):
    t = t or ""
    if len(t) == 12 and t.startswith("998"):
        return f"+998 {t[3:5]} {t[5:8]} {t[8:10]} {t[10:]}"
    return ("+" + t) if t else ""


def admin_tellar(cfg):
    """config.ini [auth] admin_telefon — вергул билан бир нечта ёзса бўлади."""
    s = cfg.get("auth", "admin_telefon", fallback="") if cfg.has_section("auth") else ""
    return {t for t in (tel_norm(x) for x in s.split(",")) if t}


def kerak(rol, kerakli):
    return DARAJA.get(rol or "", 0) >= DARAJA[kerakli]


def nomi(u):
    if not u:
        return "—"
    return u.get("ism") or (("@" + u["username"]) if u.get("username") else None) \
        or tel_chiroy(u.get("telefon")) or str(u.get("telegram_id") or u["id"])


# ---------------------------------------------------------------- ўқиш
def olish(con, fid):
    return _cur(con).execute("SELECT * FROM foydalanuvchilar WHERE id=%s", (fid,)).fetchone()


def faol_tg(con, telegram_id):
    return _cur(con).execute(
        "SELECT * FROM foydalanuvchilar WHERE telegram_id=%s AND holat='faol'", (int(telegram_id),)).fetchone()


def royxat(con):
    return _cur(con).execute(
        "SELECT * FROM foydalanuvchilar WHERE holat<>'ochirilgan' "
        "ORDER BY CASE rol WHEN 'admin' THEN 0 WHEN 'write' THEN 1 ELSE 2 END, holat, lower(coalesce(ism,'')), id"
    ).fetchall()


def rollar_xaritasi(con):
    """{telegram_id: rol} — фақат фаоллар (бот кеши учун)."""
    return {r["telegram_id"]: r["rol"] for r in _cur(con).execute(
        "SELECT telegram_id, rol FROM foydalanuvchilar WHERE holat='faol' AND telegram_id IS NOT NULL")}


# ---------------------------------------------------------------- журнал
def jurnal(con, fid, amal, tafsilot=None, ip=None):
    con.execute("INSERT INTO amallar_jurnali (foydalanuvchi_id, amal, tafsilot, ip) VALUES (%s,%s,%s,%s)",
                (fid, amal, tafsilot, ip))


# ---------------------------------------------------------------- қўшиш / ўчириш
class Xato(Exception):
    pass


def qoshish_id(con, telegram_id, rol, qoshgan):
    """Telegram ID орқали — дарров фаол."""
    if rol not in ("read", "write"):
        raise Xato("Рол фақат Read ёки Write бўлади.")
    telegram_id = int(telegram_id)
    bor = faol_tg(con, telegram_id)
    if bor:
        raise Xato(f"Бу ID аллақачон рўйхатда: {nomi(bor)} ({ROL_NOMI[bor['rol']]}).")
    u = _cur(con).execute(
        "INSERT INTO foydalanuvchilar (telegram_id, rol, holat, qoshgan_id) VALUES (%s,%s,'faol',%s) RETURNING *",
        (telegram_id, rol, qoshgan)).fetchone()
    jurnal(con, qoshgan, "Фойдаланувчи қўшилди", f"ID {telegram_id}, {rol}")
    con.commit()
    return u


def qoshish_tel(con, telefon, rol, qoshgan):
    """Телефон орқали — у ботга рақамини юборгунча «кутилмоқда»."""
    if rol not in ("read", "write"):
        raise Xato("Рол фақат Read ёки Write бўлади.")
    t = tel_norm(telefon)
    if not t:
        raise Xato("Телефон рақам нотўғри. Масалан: 998 90 123 45 67")
    c = _cur(con)
    bor = c.execute("SELECT * FROM foydalanuvchilar WHERE telefon=%s AND holat<>'ochirilgan'", (t,)).fetchone()
    if bor:
        raise Xato(f"Бу рақам аллақачон рўйхатда: {nomi(bor)} ({ROL_NOMI[bor['rol']]}"
                   f"{', кутилмоқда' if bor['holat'] == 'kutilmoqda' else ''}).")
    u = c.execute("INSERT INTO foydalanuvchilar (telefon, rol, holat, qoshgan_id) "
                  "VALUES (%s,%s,'kutilmoqda',%s) RETURNING *", (t, rol, qoshgan)).fetchone()
    jurnal(con, qoshgan, "Фойдаланувчи қўшилди", f"тел {t}, {rol} (кутилмоқда)")
    con.commit()
    return u


def kontakt(con, telegram_id, telefon, ism=None, username=None, adminlar=()):
    """Одам ботга ЎЗ рақамини юборди. Админ рақами ёки кутилаётган таклиф бўлса — фаоллаштиради.
    Қайтаради: (фойдаланувчи, 'admin'|'faollashdi'|'bor') ёки (None, None)."""
    t = tel_norm(telefon)
    telegram_id = int(telegram_id)
    c = _cur(con)
    bor = faol_tg(con, telegram_id)
    if t and t in set(adminlar):
        if bor:
            u = c.execute("UPDATE foydalanuvchilar SET rol='admin', telefon=%s, ism=coalesce(%s, ism), "
                          "username=coalesce(%s, username) WHERE id=%s RETURNING *",
                          (t, ism, username, bor["id"])).fetchone()
            holat = "bor" if bor["rol"] == "admin" else "admin"
        else:
            # favqulodda_kirish.py олдин telegram_id сиз админ яратган бўлиши мумкин
            eski = c.execute("SELECT * FROM foydalanuvchilar WHERE telefon=%s AND rol='admin' "
                             "AND holat='faol' AND telegram_id IS NULL", (t,)).fetchone()
            if eski:
                u = c.execute("UPDATE foydalanuvchilar SET telegram_id=%s, ism=%s, username=%s WHERE id=%s "
                              "RETURNING *", (telegram_id, ism, username, eski["id"])).fetchone()
            else:
                u = c.execute("INSERT INTO foydalanuvchilar (telegram_id, telefon, ism, username, rol, holat) "
                              "VALUES (%s,%s,%s,%s,'admin','faol') RETURNING *",
                              (telegram_id, t, ism, username)).fetchone()
            holat = "admin"
        # шу рақамга кутилаётган таклиф бўлса — кераксиз
        c.execute("UPDATE foydalanuvchilar SET holat='ochirilgan', ochirilgan=now() "
                  "WHERE telefon=%s AND holat='kutilmoqda'", (t,))
        if holat == "admin":
            jurnal(con, u["id"], "Админ бўлди", f"тел {t}")
        con.commit()
        return u, holat
    if bor:
        if t and bor.get("telefon") != t:
            c.execute("UPDATE foydalanuvchilar SET telefon=%s WHERE id=%s", (t, bor["id"]))
            con.commit()
        return bor, "bor"
    if not t:
        return None, None
    kut = c.execute("SELECT * FROM foydalanuvchilar WHERE telefon=%s AND holat='kutilmoqda'", (t,)).fetchone()
    if not kut:
        return None, None
    u = c.execute("UPDATE foydalanuvchilar SET telegram_id=%s, ism=%s, username=%s, holat='faol' "
                  "WHERE id=%s RETURNING *", (telegram_id, ism, username, kut["id"])).fetchone()
    jurnal(con, u["id"], "Таклиф фаоллашди", f"тел {t}, ID {telegram_id}, {u['rol']}")
    con.commit()
    return u, "faollashdi"


def malumot_yangila(con, fid, ism, username):
    con.execute("UPDATE foydalanuvchilar SET ism=coalesce(%s, ism), username=coalesce(%s, username) WHERE id=%s",
                (ism, username, fid))
    con.commit()


def ochirish(con, fid, kim):
    u = olish(con, fid)
    if not u or u["holat"] == "ochirilgan":
        raise Xato("Бу фойдаланувчи топилмади (аллақачон ўчирилган).")
    if u["rol"] == "admin":
        raise Xato("Админни бот орқали ўчириб бўлмайди (у config.ini даги рақам орқали админ).")
    con.execute("UPDATE foydalanuvchilar SET holat='ochirilgan', ochirilgan=now() WHERE id=%s", (fid,))
    con.execute("DELETE FROM kirish_tokenlari WHERE foydalanuvchi_id=%s AND ishlatildi IS NULL", (fid,))
    jurnal(con, kim, "Фойдаланувчи ўчирилди", f"{nomi(u)} ({u['rol']})")
    con.commit()
    return u


def rol_almashtir(con, fid, kim):
    """Read ↔ Write."""
    u = olish(con, fid)
    if not u or u["holat"] == "ochirilgan":
        raise Xato("Бу фойдаланувчи топилмади.")
    if u["rol"] == "admin":
        raise Xato("Админнинг ролини ўзгартириб бўлмайди.")
    yangi = "read" if u["rol"] == "write" else "write"
    u = _cur(con).execute("UPDATE foydalanuvchilar SET rol=%s WHERE id=%s RETURNING *", (yangi, fid)).fetchone()
    jurnal(con, kim, "Рол ўзгарди", f"{nomi(u)}: {yangi}")
    con.commit()
    return u


# ---------------------------------------------------------------- бир марталик кириш ҳаволаси
def _xesh(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_yarat(con, fid, daqiqa=TOKEN_DAQIQA):
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM kirish_tokenlari WHERE muddati < now() - interval '1 day'")
    con.execute("INSERT INTO kirish_tokenlari (xesh, foydalanuvchi_id, muddati) VALUES (%s,%s,%s)",
                (_xesh(token), fid, dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=daqiqa)))
    con.commit()
    return token


def token_tekshir(con, token):
    """Ишлатмасдан текширади (тасдиқлаш саҳифаси учун)."""
    if not token or len(token) > 100:
        return None
    return _cur(con).execute(
        "SELECT f.* FROM kirish_tokenlari t JOIN foydalanuvchilar f ON f.id=t.foydalanuvchi_id "
        "WHERE t.xesh=%s AND t.ishlatildi IS NULL AND t.muddati > now() AND f.holat='faol'",
        (_xesh(token),)).fetchone()


def token_ishlat(con, token):
    """Бир марта: ишлатилгач қайта ишламайди."""
    if not token or len(token) > 100:
        return None
    r = con.execute("UPDATE kirish_tokenlari SET ishlatildi=now() WHERE xesh=%s AND ishlatildi IS NULL "
                    "AND muddati > now() RETURNING foydalanuvchi_id", (_xesh(token),)).fetchone()
    con.commit()
    if not r:
        return None
    u = olish(con, r[0] if not isinstance(r, dict) else r["foydalanuvchi_id"])
    return u if u and u["holat"] == "faol" else None


def kirdi(con, fid, ip=None, usul=""):
    con.execute("UPDATE foydalanuvchilar SET oxirgi_kirish=now() WHERE id=%s", (fid,))
    jurnal(con, fid, "Сайтга кирди", usul, ip)
    con.commit()
