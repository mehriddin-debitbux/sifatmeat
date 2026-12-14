"""Куй оптом — web дастур (Flask)."""
import datetime as dt
import functools
import io
import json
import os
import secrets
import uuid
from decimal import Decimal

from flask import (Flask, abort, flash, g, redirect, render_template, request, send_file,
                   session, url_for)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import db
import foydalanuvchi as fy
import importers as im

BASE = db.BASE
TMP = os.path.join(BASE, "yuklash_tmp")
os.makedirs(TMP, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
app.secret_key = db.cfg().get("web", "secret", fallback=None) or secrets.token_hex(16)
# Интернетга чиқарилганда (Cloudflare Tunnel / nginx орқали) хавфсизлик созламалари
from werkzeug.middleware.proxy_fix import ProxyFix  # noqa: E402
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(days=30))

# Паролни кўп марта нотўғри териш: 5 марта хато — 15 дақиқа блок
_urinish = {}
URINISH_MAX, BLOK_DAQIQA = 5, 15


def mijoz_ip():
    # ProxyFix X-Forwarded-For'dan (Caddy yoki cloudflared qo'shgan) haqiqiy IP'ni oladi.
    # Mijoz o'zi yuboradigan CF-Connecting-IP sarlavhasiga ishonilmaydi.
    return request.remote_addr or "?"

TOLOV_TURLARI = ["Банк", "Нахт", "Карта"]


# ---------------------------------------------------------------- фильтрлар
@app.template_filter("n")
def fmt_n(v, d=0):
    if v is None or v == "":
        return ""
    raw = v
    v = im.num(v)
    if v is None:
        return raw
    if d == 0:
        s = f"{round(v):,}"
    else:
        s = f"{v:,.{d}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
    return s.replace(",", " ")


@app.template_filter("d")
def fmt_d(v):
    return v.strftime("%d.%m.%Y") if v else ""


# ---------------------------------------------------------------- доллар курси
KURS_FAYL = os.path.join(BASE, "kurs.json")
_kurs = {"kun": None, "kurs": None, "sana": None, "manba": None, "urinish": None}


def dollar_kursi():
    """1 $ неча сўм. config.ini [web] dollar_kursi ёзилган бўлса ўша, бўлмаса Марказий банк (кунига бир марта)."""
    qolda = im.num(db.cfg().get("web", "dollar_kursi", fallback=""))
    if qolda:
        return {"kurs": qolda, "sana": None, "manba": "қўлда"}
    bugun = dt.date.today()
    if _kurs["kun"] == bugun and _kurs["kurs"] and _kurs["manba"] == "МБ":
        return _kurs
    # интернет йўқ бўлса ҳар саҳифада кутиб қолмаслик учун — 10 дақиқада бир уриниш
    if _kurs["urinish"] and (dt.datetime.now() - _kurs["urinish"]).total_seconds() < 600:
        return _kurs
    _kurs["urinish"] = dt.datetime.now()
    try:
        import urllib.request
        req = urllib.request.Request("https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            d = json.loads(r.read().decode("utf-8"))[0]
        _kurs.update(kun=bugun, kurs=float(d["Rate"]), sana=d.get("Date"), manba="МБ")
        with open(KURS_FAYL, "w", encoding="utf-8") as f:
            json.dump({"kurs": _kurs["kurs"], "sana": _kurs["sana"]}, f)
    except Exception:  # noqa — интернет бўлмаса охирги сақланган курс
        try:
            with open(KURS_FAYL, encoding="utf-8") as f:
                d = json.load(f)
            _kurs.update(kun=bugun, kurs=float(d["kurs"]), sana=d.get("sana"), manba="МБ (охирги)")
        except Exception:  # noqa
            _kurs.update(kun=None, kurs=None, manba=None)
    return _kurs


@app.template_filter("usd")
def fmt_usd(v):
    k = dollar_kursi().get("kurs")
    if v is None or not k:
        return ""
    return "$" + f"{float(v) / k:,.0f}".replace(",", " ")


@app.context_processor
def ctx():
    return {"bugun": dt.date.today(), "TOLOV_TURLARI": TOLOV_TURLARI, "kurs": dollar_kursi()}


# ---------------------------------------------------------------- кириш (паролсиз, Telegram орқали)
OCHIQ = {"login", "static", "kirish_havola", "logout"}


def bot_username():
    c = db.cfg()
    u = c.get("auth", "bot_username", fallback="") if c.has_section("auth") else ""
    return u.strip().lstrip("@") or "kuy_optom_hisob_bot"


def joriy():
    return getattr(g, "user", None)


def huquq(rol):
    return fy.kerak((joriy() or {}).get("rol"), rol)


def kerak(rol):
    """@kerak('write') / @kerak('admin') — ҳуқуқ серверда текширилади."""
    def dek(fn):
        @functools.wraps(fn)
        def w(*a, **kw):
            if not huquq(rol):
                return render_template("ruxsat_yoq.html", kerakli=rol), 403
            return fn(*a, **kw)
        return w
    return dek


def jurnal(amal, tafsilot=None):
    try:
        with db.connect() as con:
            fy.jurnal(con, (joriy() or {}).get("id"), amal, tafsilot, mijoz_ip())
            con.commit()
    except Exception:  # noqa — журнал ёзилмаса ҳам иш тўхтамасин
        pass


@app.before_request
def check_login():
    g.user = None
    if request.endpoint in OCHIQ:
        return
    fid = session.get("uid")
    if fid:
        with db.connect() as con:
            u = fy.olish(con, fid)
        if u and u["holat"] == "faol":
            g.user = u
        else:
            session.clear()
    if not g.user:
        return redirect(url_for("login", next=request.full_path))
    # CSRF: ҳар бир POST формада сессиядаги калит бўлиши шарт
    if request.method == "POST":
        t = request.form.get("_csrf") or request.headers.get("X-CSRF", "")
        if not t or not secrets.compare_digest(t, session.get("csrf", "")):
            flash("Саҳифа эскирган — қайта уриниб кўринг.", "err")
            return redirect(request.referrer or url_for("index"))


@app.context_processor
def ctx_user():
    if session.get("uid") and not session.get("csrf"):
        session["csrf"] = secrets.token_urlsafe(24)
    u = joriy()
    return {"user": u, "user_nomi": fy.nomi(u), "ROL_NOMI": fy.ROL_NOMI,
            "can_write": huquq("write"), "is_admin": huquq("admin"), "csrf": session.get("csrf", "")}


def _xavfsiz_next(nxt):
    nxt = nxt or "/"
    return nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/"


def _kirit(u, usul):
    session.clear()
    session["uid"] = u["id"]
    session["csrf"] = secrets.token_urlsafe(24)
    session.permanent = True
    with db.connect() as con:
        fy.kirdi(con, u["id"], mijoz_ip(), usul)


def _blokda():
    ip, hozir = mijoz_ip(), dt.datetime.now()
    u = _urinish.get(ip)
    return bool(u and u["blok"] and u["blok"] > hozir)


def _xato_urinish():
    ip, hozir = mijoz_ip(), dt.datetime.now()
    u = _urinish.setdefault(ip, {"n": 0, "blok": None})
    u["n"] += 1
    if u["n"] >= URINISH_MAX:
        u.update(n=0, blok=hozir + dt.timedelta(minutes=BLOK_DAQIQA))


@app.route("/login")
def login():
    """Логин саҳифаси йўқ: кирган бўлса — ичкарига, бўлмаса «Сизда ҳуқуқ йўқ».
    Сайтга фақат ботдаги «🌐 Сайтга кириш» ҳаволаси орқали кирилади (сессия 30 кун сақланади)."""
    if session.get("uid"):
        return redirect(_xavfsiz_next(request.args.get("next")))
    return render_template("huquq_yoq.html", bot=bot_username()), 401


@app.route("/kirish/<token>")
def kirish_havola(token):
    """Ботдаги бир марталик ҳавола: босилса — дарров киради."""
    if _blokda():
        return render_template("huquq_yoq.html", bot=bot_username(),
                               xabar="Кўп марта нотўғри уринилди. 15 дақиқадан кейин қайта уриниб кўринг."), 429
    with db.connect() as con:
        u = fy.token_ishlat(con, token)
    if not u:
        _xato_urinish()
        return render_template("huquq_yoq.html", bot=bot_username(),
                               xabar="Ҳавола эскирган ёки аллақачон ишлатилган. Ботда «🌐 Сайтга кириш» ни қайта босинг."), 401
    _kirit(u, "Бот ҳаволаси")
    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/foydalanuvchilar")
@kerak("admin")
def foydalanuvchilar():
    with db.connect() as con:
        users = fy.royxat(con)
    jur = q("""SELECT j.*, f.ism, f.username, f.telefon, f.telegram_id, f.id fid
               FROM amallar_jurnali j LEFT JOIN foydalanuvchilar f ON f.id=j.foydalanuvchi_id
               ORDER BY j.vaqt DESC LIMIT 300""")
    return render_template("foydalanuvchilar.html", users=users, jur=jur, fy=fy, bot=bot_username())


# ---------------------------------------------------------------- ёрдамчилар
def q(sql, args=(), one=False):
    with db.connect() as con:
        cur = con.execute(sql, args)
        return cur.fetchone() if one else cur.fetchall()


def parse_d(s):
    return im.to_date(s) if s else None


def davr():
    """Сўровдан давр (dan, gacha) ни олади. Олдиндан танланганлар: 10, oy, otgan, hammasi."""
    t = dt.date.today()
    p = request.args.get("p")
    dan, gacha = parse_d(request.args.get("dan")), parse_d(request.args.get("gacha"))
    if p == "10":
        dan, gacha = t - dt.timedelta(days=9), t
    elif p == "oy":
        dan, gacha = t.replace(day=1), t
    elif p == "otgan":
        last = t.replace(day=1) - dt.timedelta(days=1)
        dan, gacha = last.replace(day=1), last
    elif p == "hammasi":
        dan, gacha = dt.date(2000, 1, 1), dt.date(2100, 1, 1)
    if not dan and not gacha:
        dan, gacha = t.replace(day=1), t
    return dan or dt.date(2000, 1, 1), gacha or dt.date(2100, 1, 1)


def klient_nomlari():
    return [r["nomi"] for r in q("SELECT nomi FROM klientlar ORDER BY lower(nomi)")]


def tovar_nomlari():
    return [r["tovar"] for r in q(
        "SELECT tovar FROM yozuvlar WHERE tovar IS NOT NULL AND turi IN ('Савдо','Збой') "
        "GROUP BY tovar ORDER BY COUNT(*) DESC LIMIT 40")]


def klient_id(nomi, yarat=False):
    nomi = im.norm(nomi)
    if not nomi:
        return None
    r = q("SELECT id FROM klientlar WHERE lower(nomi)=lower(%s)", (nomi,), one=True)
    if r:
        return r["id"]
    if yarat:
        with db.connect() as con:
            kid = con.execute("INSERT INTO klientlar (nomi) VALUES (%s) RETURNING id", (nomi,)).fetchone()["id"]
            con.commit()
            return kid
    return None


def fnum(s):
    return im.num(s)


# ---------------------------------------------------------------- бош саҳифа
@app.route("/")
def index():
    jami = q("""SELECT
          COALESCE(SUM(qarz) FILTER (WHERE holat='Актив'),0) aktiv,
          COALESCE(SUM(qarz),0) hammasi,
          COUNT(*) FILTER (WHERE holat='Актив') klientlar,
          COUNT(*) FILTER (WHERE holat='Актив' AND qarz > 0) qarzdorlar
        FROM klient_qarzlari""", one=True)
    t = dt.date.today()
    bugun = q("""SELECT COALESCE(SUM(summa),0) summa, COALESCE(SUM(tolangan),0) tolangan, COALESCE(SUM(kg),0) kg
                 FROM yozuvlar WHERE sana=%s""", (t,), one=True)
    oy = q("""SELECT COALESCE(SUM(summa),0) summa, COALESCE(SUM(tolangan),0) tolangan, COALESCE(SUM(kg),0) kg
              FROM yozuvlar WHERE sana >= %s AND turi <> 'Қолдиқ'""", (t.replace(day=1),), one=True)
    qarzdorlar = q("""SELECT * FROM klient_qarzlari WHERE holat='Актив' AND qarz > 0
                      ORDER BY qarz DESC LIMIT 15""")
    oylar = q("""SELECT date_trunc('month', sana)::date oy, SUM(kg) FILTER (WHERE turi IN ('Савдо','Збой')) kg,
                        SUM(summa) FILTER (WHERE turi <> 'Қолдиқ') summa, SUM(tolangan) tolangan
                 FROM yozuvlar WHERE sana >= %s GROUP BY 1 ORDER BY 1 DESC""",
              ((t.replace(day=1) - dt.timedelta(days=330)).replace(day=1),))
    reys = q("""SELECT r.*, COUNT(y.id) n, SUM(y.kg) kg, SUM(y.summa) summa FROM reyslar r
                LEFT JOIN yozuvlar y ON y.reys_id=r.id GROUP BY r.id ORDER BY r.raqam DESC LIMIT 6""")
    # диаграммалар учун
    d30 = t - dt.timedelta(days=29)
    kunlik = q("""SELECT d::date sana, COALESCE(SUM(y.summa) FILTER (WHERE y.turi<>'Қолдиқ'),0) summa,
                         COALESCE(SUM(y.tolangan),0) tolangan, COALESCE(SUM(y.kg) FILTER (WHERE y.turi IN ('Савдо','Збой')),0) kg
                  FROM generate_series(%s::date, %s::date, '1 day') d
                  LEFT JOIN yozuvlar y ON y.sana = d::date GROUP BY 1 ORDER BY 1""", (d30, t))
    d90 = t - dt.timedelta(days=119)
    dinamika = q("""WITH kun AS (
                      SELECT y.sana, SUM(y.summa - y.tolangan) s FROM yozuvlar y JOIN klientlar k ON k.id=y.klient_id
                      WHERE k.holat='Актив' AND y.sana BETWEEN %s AND %s GROUP BY 1),
                    base AS (
                      SELECT COALESCE(SUM(y.summa - y.tolangan),0) s FROM yozuvlar y JOIN klientlar k ON k.id=y.klient_id
                      WHERE k.holat='Актив' AND y.sana < %s)
                    SELECT d::date sana, (SELECT s FROM base) + SUM(COALESCE(kun.s,0)) OVER (ORDER BY d) qarz
                    FROM generate_series(%s::date, %s::date, '1 day') d LEFT JOIN kun ON kun.sana=d::date
                    ORDER BY 1""", (d90, t, d90, d90, t))
    tovarlar = q("""SELECT upper(trim(tovar)) tovar, SUM(kg) kg, SUM(summa) summa FROM yozuvlar
                    WHERE sana >= %s AND turi IN ('Савдо','Збой') AND kg IS NOT NULL AND tovar IS NOT NULL
                      AND tovar NOT ILIKE 'бошланғич%%'
                    GROUP BY 1 ORDER BY SUM(summa) DESC LIMIT 8""", (d30,))
    chart = {
        "oylar": {"labels": [r["oy"].strftime("%m.%y") for r in reversed(oylar)],
                  "summa": [float(r["summa"] or 0) for r in reversed(oylar)],
                  "tolangan": [float(r["tolangan"] or 0) for r in reversed(oylar)]},
        "kunlik": {"labels": [r["sana"].strftime("%d") for r in kunlik],
                   "titles": [r["sana"].strftime("%d.%m.%Y") for r in kunlik],
                   "summa": [float(r["summa"]) for r in kunlik], "tolangan": [float(r["tolangan"]) for r in kunlik]},
        "dinamika": [[r["sana"].isoformat(), float(r["qarz"])] for r in dinamika],
        "qarzdorlar": [{"label": r["nomi"], "value": float(r["qarz"]), "href": url_for("klient", kid=r["id"], p="10")}
                       for r in qarzdorlar[:10]],
        "tovarlar": [{"label": r["tovar"], "value": float(r["summa"] or 0),
                      "sub": fmt_n(r["kg"], 1) + " кг"} for r in tovarlar],
    }
    return render_template("index.html", jami=jami, bugun_s=bugun, oy=oy, qarzdorlar=qarzdorlar,
                           oylar=oylar, reyslar=reys, chart=chart)


# ---------------------------------------------------------------- клиентлар
@app.route("/klientlar")
def klientlar():
    holat = request.args.get("holat", "Актив")
    sql = "SELECT * FROM klient_qarzlari"
    args = ()
    if holat in ("Актив", "Архив"):
        sql += " WHERE holat=%s"
        args = (holat,)
    rows = q(sql + " ORDER BY lower(nomi)", args)
    jami = {k: sum(float(r[k] or 0) for r in rows) for k in ("kg", "summa", "tolangan", "qarz")}
    return render_template("klientlar.html", rows=rows, jami=jami, holat=holat)


@app.route("/klient/yangi", methods=["POST"])
@kerak("write")
def klient_yangi():
    nomi = im.norm(request.form.get("nomi"))
    if not nomi:
        flash("Клиент номини ёзинг", "err")
    elif klient_id(nomi):
        flash(f"«{nomi}» аллақачон бор", "err")
    else:
        with db.connect() as con:
            con.execute("INSERT INTO klientlar (nomi, telefon) VALUES (%s,%s)",
                        (nomi, im.txt(request.form.get("telefon"))))
            con.commit()
        jurnal("Клиент қўшилди", nomi)
        flash(f"«{nomi}» қўшилди", "ok")
    return redirect(url_for("klientlar"))


_BOT = {"mtime": None, "ulangan": set(), "nasiya": False}


def bot_holati():
    """Telegram bot ma'lumoti (kuy_bot/baza.json): botga ulangan klientlar va NASIYA guruhi bormi."""
    yol = os.path.join(os.path.dirname(BASE), "kuy_bot", "baza.json")
    try:
        mt = os.path.getmtime(yol)
        if mt != _BOT["mtime"]:
            with open(yol, encoding="utf-8") as f:
                b = json.load(f)
            _BOT.update(mtime=mt, nasiya=bool(b.get("nasiya_guruh")),
                        ulangan={(v.get("klient") or "").strip().lower() for v in b.get("klientlar", {}).values()
                                 if v.get("klient") and not v.get("bosqich")})
    except (OSError, ValueError):
        pass
    return _BOT


@app.route("/klient/<int:kid>/yubor", methods=["POST"])
@kerak("write")
def klient_yubor(kid):
    k = q("SELECT id, nomi, holat FROM klientlar WHERE id=%s", (kid,), one=True) or abort(404)
    qayerga = request.form.get("qayerga")
    bh = bot_holati()
    args = {x: request.form.get(x) for x in ("dan", "gacha") if request.form.get(x)}
    if qayerga == "klient" and k["nomi"].strip().lower() not in bh["ulangan"]:
        flash("Бу клиент Telegram ботга уланмаган — юбориб бўлмайди.", "err")
    elif qayerga == "nasiya" and (not bh["nasiya"] or k["holat"] == "Архив"):
        flash("NASIYA гуруҳига юбориб бўлмайди (гуруҳ уланмаган ёки клиент архивда).", "err")
    elif qayerga in ("klient", "nasiya"):
        def sana(x):
            try:
                return dt.date.fromisoformat(args.get(x, ""))
            except ValueError:
                return None
        with db.connect() as con:
            con.execute("INSERT INTO yuborish_navbati (klient_id, klient_nomi, qayerga, dan, gacha, foydalanuvchi_id) "
                        "VALUES (%s,%s,%s,%s,%s,%s)", (kid, k["nomi"], qayerga, sana("dan"), sana("gacha"), joriy()["id"]))
            con.commit()
        jurnal("Ҳисоб юборилди (сайт)", f"{k['nomi']} → {'клиентга' if qayerga == 'klient' else 'NASIYA гуруҳига'}")
        flash("Ҳисоб бот орқали юборилмоқда — бир неча сонияда пастда натижаси чиқади.", "ok")
    return redirect(url_for("klient", kid=kid, **args))


@app.route("/klient/<int:kid>")
def klient(kid):
    k = q("SELECT * FROM klient_qarzlari WHERE id=%s", (kid,), one=True) or abort(404)
    dan, gacha = davr()
    bosh = q("SELECT COALESCE(SUM(summa - tolangan),0) s FROM yozuvlar WHERE klient_id=%s AND sana < %s",
             (kid, dan), one=True)["s"]
    rows = q("""SELECT * FROM (
                  SELECT y.*, SUM(summa - tolangan) OVER (ORDER BY sana, tartib, id) AS qoldiq
                  FROM yozuvlar y WHERE klient_id=%s) t
                WHERE sana BETWEEN %s AND %s ORDER BY sana, tartib, id""", (kid, dan, gacha))
    jami = {k2: sum(float(r[k2] or 0) for r in rows) for k2 in ("soni", "kg", "summa", "tolangan")}
    oxiri = float(bosh) + jami["summa"] - jami["tolangan"]
    # қарз ўзгариши (кун охиридаги қолдиқ)
    nuqta = {}
    for r in rows:
        nuqta[r["sana"]] = float(r["qoldiq"])
    hammasi = dan.year == 2000
    boshi = (rows[0]["sana"] if rows else dt.date.today()) if hammasi else dan
    points = ([] if hammasi else [[boshi.isoformat(), float(bosh)]]) + [[d.isoformat(), v] for d, v in nuqta.items()]
    t = dt.date.today()
    oylik = q("""SELECT date_trunc('month', sana)::date oy, SUM(summa) FILTER (WHERE turi<>'Қолдиқ') summa,
                        SUM(tolangan) tolangan, SUM(kg) FILTER (WHERE turi IN ('Савдо','Збой')) kg
                 FROM yozuvlar WHERE klient_id=%s AND sana >= %s GROUP BY 1 ORDER BY 1""",
              (kid, (t.replace(day=1) - dt.timedelta(days=330)).replace(day=1)))
    chart = {"qoldiq": points, "oxiri": min(gacha, t).isoformat(),
             "oylar": {"labels": [r["oy"].strftime("%m.%y") for r in oylik],
                       "summa": [float(r["summa"] or 0) for r in oylik],
                       "tolangan": [float(r["tolangan"] or 0) for r in oylik],
                       "kg": [float(r["kg"] or 0) for r in oylik]}}
    bh = bot_holati()
    yuborish = {"klient": k["nomi"].strip().lower() in bh["ulangan"],
                "nasiya": bh["nasiya"] and k["holat"] != "Архив",
                "args": {x: request.args[x] for x in ("dan", "gacha") if request.args.get(x)},
                "oxirgi": q("""SELECT n.*, f.ism, f.username, f.telefon FROM yuborish_navbati n
                              LEFT JOIN foydalanuvchilar f ON f.id = n.foydalanuvchi_id
                              WHERE n.klient_id=%s AND n.vaqt > now() - interval '3 days'
                              ORDER BY n.id DESC LIMIT 5""", (kid,))}
    return render_template("klient.html", k=k, rows=rows, bosh=bosh, jami=jami, oxiri=oxiri,
                           dan=dan, gacha=gacha, hammasi=hammasi, chart=chart, yub=yuborish)


@app.route("/klient/<int:kid>/tahrir", methods=["GET", "POST"])
@kerak("write")
def klient_tahrir(kid):
    k = q("SELECT * FROM klientlar WHERE id=%s", (kid,), one=True) or abort(404)
    if request.method == "POST":
        nomi = im.norm(request.form.get("nomi")) or k["nomi"]
        holat = request.form.get("holat") if request.form.get("holat") in ("Актив", "Архив") else k["holat"]
        with db.connect() as con:
            other = con.execute("SELECT id, nomi FROM klientlar WHERE lower(nomi)=lower(%s) AND id<>%s",
                                (nomi, kid)).fetchone()
            if other:
                if request.form.get("birlashtir") != "1":
                    flash(f"«{nomi}» номли клиент бор. Бирлаштириш учун белгини қўйинг.", "err")
                    return redirect(url_for("klient_tahrir", kid=kid))
                n = con.execute("UPDATE yozuvlar SET klient_id=%s WHERE klient_id=%s", (other["id"], kid)).rowcount
                con.execute("DELETE FROM klientlar WHERE id=%s", (kid,))
                con.commit()
                jurnal("Клиентлар бирлаштирилди", f"{k['nomi']} → {other['nomi']} ({n} та ёзув)")
                flash(f"«{k['nomi']}» → «{other['nomi']}» га бирлаштирилди ({n} та ёзув)", "ok")
                return redirect(url_for("klient", kid=other["id"]))
            con.execute("UPDATE klientlar SET nomi=%s, holat=%s, telefon=%s, izoh=%s WHERE id=%s",
                        (nomi, holat, im.txt(request.form.get("telefon")), im.txt(request.form.get("izoh")), kid))
            con.commit()
        jurnal("Клиент таҳрирланди", k["nomi"] + (f" → {nomi}" if nomi != k["nomi"] else "") + f", {holat}")
        flash("Сақланди", "ok")
        return redirect(url_for("klient", kid=kid))
    n = q("SELECT COUNT(*) n FROM yozuvlar WHERE klient_id=%s", (kid,), one=True)["n"]
    return render_template("klient_tahrir.html", k=k, n=n, nomlar=klient_nomlari())


@app.route("/klient/<int:kid>/ochir", methods=["POST"])
@kerak("admin")
def klient_ochir(kid):
    n = q("SELECT COUNT(*) n FROM yozuvlar WHERE klient_id=%s", (kid,), one=True)["n"]
    if n:
        flash("Бу клиентда ёзувлар бор — ўчириб бўлмайди. Архивга ўтказинг ёки бошқа клиентга бирлаштиринг.", "err")
        return redirect(url_for("klient_tahrir", kid=kid))
    with db.connect() as con:
        con.execute("DELETE FROM klientlar WHERE id=%s", (kid,))
        con.commit()
    jurnal("Клиент ўчирилди", f"#{kid}")
    flash("Клиент ўчирилди", "ok")
    return redirect(url_for("klientlar"))


# ---------------------------------------------------------------- рейслар
@app.route("/reyslar")
def reyslar():
    rows = q("""SELECT r.*, COUNT(y.id) n, SUM(y.soni) soni, SUM(y.kg) FILTER (WHERE y.turi='Савдо') kg,
                       SUM(y.kg) FILTER (WHERE y.turi='Збой') zboy_kg, SUM(y.summa) summa,
                       COUNT(DISTINCT y.klient_id) klientlar
                FROM reyslar r LEFT JOIN yozuvlar y ON y.reys_id=r.id
                GROUP BY r.id ORDER BY r.raqam DESC""")
    return render_template("reyslar.html", rows=rows)


@app.route("/reys/<int:raqam>")
def reys(raqam):
    r = q("SELECT * FROM reyslar WHERE raqam=%s", (raqam,), one=True) or abort(404)
    rows = q("""SELECT y.*, k.nomi klient FROM yozuvlar y JOIN klientlar k ON k.id=y.klient_id
                WHERE reys_id=%s ORDER BY (y.turi='Збой'), y.kun, y.tartib, y.id""", (r["id"],))
    kunlar = {}
    for x in rows:
        key = "Збой" if x["turi"] == "Збой" else f"{x['kun'] or '?'}-кун"
        g = kunlar.setdefault(key, {"rows": [], "soni": 0.0, "kg": 0.0, "summa": 0.0})
        g["rows"].append(x)
        for k2 in ("soni", "kg", "summa"):
            g[k2] += float(x[k2] or 0)
    tovarlar = q("""SELECT COALESCE(tovar,'—') tovar, SUM(soni) soni, SUM(kg) kg, SUM(summa) summa,
                           CASE WHEN SUM(kg)>0 THEN SUM(summa)/SUM(kg) END ortacha
                    FROM yozuvlar WHERE reys_id=%s GROUP BY 1 ORDER BY SUM(summa) DESC""", (r["id"],))
    jami = {k2: sum(float(x[k2] or 0) for x in rows) for k2 in ("soni", "tarozi_kg", "kg", "summa")}
    sv = q("SELECT * FROM reys_sverka WHERE reys_id=%s ORDER BY tartib", (r["id"],))
    return render_template("reys.html", r=r, kunlar=kunlar, tovarlar=tovarlar, jami=jami, sv=sv)


@app.route("/sverka")
def sverka():
    rows = q("""SELECT r.raqam, r.boshlanish, r.tugash, SUM(s.kelgan_soni) kelgan, SUM(s.sotilgan_soni) sotilgan,
                       json_agg(json_build_object('tur', s.tur, 'f', s.kelgan_soni - s.sotilgan_soni) ORDER BY s.tartib)
                         FILTER (WHERE s.id IS NOT NULL) turlar
                FROM reyslar r LEFT JOIN reys_sverka s ON s.reys_id=r.id
                GROUP BY r.id ORDER BY r.raqam DESC""")
    ch = [x for x in reversed(rows) if x["kelgan"] is not None]
    chart = {"labels": [str(x["raqam"]) for x in ch], "titles": [f"{x['raqam']}-рейс" for x in ch],
             "kelgan": [float(x["kelgan"]) for x in ch], "sotilgan": [float(x["sotilgan"]) for x in ch]}
    return render_template("sverka.html", rows=rows, chart=chart)


@app.route("/reys/<int:raqam>/ochir", methods=["POST"])
@kerak("admin")
def reys_ochir(raqam):
    with db.connect() as con:
        n = con.execute("SELECT COUNT(*) n FROM yozuvlar y JOIN reyslar r ON r.id=y.reys_id WHERE r.raqam=%s",
                        (raqam,)).fetchone()["n"]
        con.execute("DELETE FROM reyslar WHERE raqam=%s", (raqam,))
        con.commit()
    jurnal("Рейс ўчирилди", f"{raqam}-рейс ({n} та ёзув)")
    flash(f"{raqam}-рейс ва унинг ҳамма савдолари ўчирилди", "ok")
    return redirect(url_for("reyslar"))


# ---------------------------------------------------------------- тўловлар
@app.route("/tolovlar")
def tolovlar():
    dan, gacha = davr()
    tur = request.args.get("tur", "")
    kl = im.norm(request.args.get("klient"))
    sql = """SELECT y.*, k.nomi klient FROM yozuvlar y JOIN klientlar k ON k.id=y.klient_id
             WHERE y.tolangan <> 0 AND y.sana BETWEEN %s AND %s"""
    args = [dan, gacha]
    if tur:
        sql += " AND y.tolov_turi=%s"
        args.append(tur)
    if kl:
        sql += " AND lower(k.nomi)=lower(%s)"
        args.append(kl)
    rows = q(sql + " ORDER BY y.sana DESC, y.tartib DESC, y.id DESC LIMIT 3000", args)
    jami = {}
    for r in rows:
        jami[r["tolov_turi"] or "Бошқа"] = jami.get(r["tolov_turi"] or "Бошқа", 0) + float(r["tolangan"])
    return render_template("tolovlar.html", rows=rows, jami=jami, dan=dan, gacha=gacha, tur=tur, kl=kl,
                           nomlar=klient_nomlari(), hammasi=dan.year == 2000)


# ---------------------------------------------------------------- қўлда ёзиш / таҳрир
def _form_yozuv(f):
    turi = f.get("turi", "Савдо")
    sana = parse_d(f.get("sana"))
    kl = im.norm(f.get("klient"))
    if not sana:
        raise ValueError("Санани ёзинг")
    kid = klient_id(kl, yarat=f.get("yangi_klient") == "1")
    if not kid:
        raise ValueError(f"«{kl}» клиенти рўйхатда йўқ. Янги клиент бўлса, «Янги клиент сифатида қўш» белгисини қўйинг.")
    d = dict(sana=sana, klient_id=kid, turi=turi, izoh=im.txt(f.get("izoh")), tovar=None, soni=None,
             kg=None, narx=None, summa=Decimal(0), tolangan=Decimal(0), tolov_turi=None)
    if turi == "Тўлов":
        sm = fnum(f.get("tolangan"))
        if not sm:
            raise ValueError("Тўлов суммасини ёзинг")
        d.update(tolangan=im.D(sm, "0.01"), tolov_turi=f.get("tolov_turi") or "Нахт")
        d["tovar"] = f"Тўлов ({d['tolov_turi']})"
    else:
        kg, narx = fnum(f.get("kg")), fnum(f.get("narx"))
        sm = fnum(f.get("summa"))
        if narx is not None and 0 < narx < 1000:
            narx *= 1000
        if kg and narx:
            sm = kg * narx
        if not sm and turi != "Савдо":
            raise ValueError("Суммани ёзинг")
        d.update(tovar=im.txt(f.get("tovar")), soni=im.D(fnum(f.get("soni")), "0.01"), kg=im.D(kg, "0.001"),
                 narx=im.D(narx, "0.01"), summa=im.D(sm or 0, "0.01"),
                 tolangan=im.D(fnum(f.get("tolangan_savdo")) or 0, "0.01"))
    return d


def _yozuv_tavsif(d):
    s = f"{d['sana']:%d.%m.%Y}, {d.get('turi')}"
    nom = q("SELECT nomi FROM klientlar WHERE id=%s", (d["klient_id"],), one=True)
    s += f", {nom['nomi'] if nom else d['klient_id']}"
    if d.get("tolangan") and float(d["tolangan"]):
        s += ", тўлов " + f"{float(d['tolangan']):,.0f}".replace(",", " ")
    if d.get("summa") and float(d["summa"]):
        s += ", сумма " + f"{float(d['summa']):,.0f}".replace(",", " ")
    return s


@app.route("/yangi", methods=["GET", "POST"])
@kerak("write")
def yangi():
    if request.method == "POST":
        try:
            d = _form_yozuv(request.form)
        except ValueError as e:
            flash(str(e), "err")
            return render_template("yozuv.html", f=request.form, nomlar=klient_nomlari(),
                                   tovarlar=tovar_nomlari(), yozuv=None)
        with db.connect() as con:
            con.execute("""INSERT INTO yozuvlar (sana, klient_id, turi, tovar, soni, kg, narx, summa, tolangan,
                           tolov_turi, izoh, manba, manba_turi, tartib, kiritgan_id)
                           VALUES (%(sana)s,%(klient_id)s,%(turi)s,%(tovar)s,%(soni)s,%(kg)s,%(narx)s,%(summa)s,
                           %(tolangan)s,%(tolov_turi)s,%(izoh)s,'Қўлда','қўлда',%(tartib)s,%(kim)s)""",
                        {**d, "tartib": 0.75 if d["turi"] == "Тўлов" else 0.55, "kim": joriy()["id"]})
            con.commit()
        jurnal(f"{d['turi']} ёзилди", _yozuv_tavsif(d))
        flash("Ёзилди", "ok")
        if request.form.get("keyingi") == "1":
            return redirect(url_for("yangi", turi=d["turi"], sana=d["sana"].isoformat()))
        return redirect(url_for("klient", kid=d["klient_id"], p="oy"))
    f = {"turi": request.args.get("turi", "Савдо"), "sana": request.args.get("sana", dt.date.today().isoformat()),
         "klient": request.args.get("klient", "")}
    return render_template("yozuv.html", f=f, nomlar=klient_nomlari(), tovarlar=tovar_nomlari(), yozuv=None)


@app.route("/yozuv/<int:yid>/tahrir", methods=["GET", "POST"])
@kerak("write")
def yozuv_tahrir(yid):
    y = q("SELECT y.*, k.nomi klient FROM yozuvlar y JOIN klientlar k ON k.id=y.klient_id WHERE y.id=%s",
          (yid,), one=True) or abort(404)
    if request.method == "POST":
        try:
            d = _form_yozuv(request.form)
        except ValueError as e:
            flash(str(e), "err")
            return redirect(url_for("yozuv_tahrir", yid=yid))
        with db.connect() as con:
            con.execute("""UPDATE yozuvlar SET sana=%(sana)s, klient_id=%(klient_id)s, turi=%(turi)s, tovar=%(tovar)s,
                           soni=%(soni)s, kg=%(kg)s, narx=%(narx)s, summa=%(summa)s, tolangan=%(tolangan)s,
                           tolov_turi=%(tolov_turi)s, izoh=%(izoh)s, ozgartirgan_id=%(kim)s, ozgartirilgan=now()
                           WHERE id=%(id)s""", {**d, "id": yid, "kim": joriy()["id"]})
            con.commit()
        jurnal("Ёзув ўзгартирилди", f"#{yid}: {_yozuv_tavsif(y)} → {_yozuv_tavsif(d)}")
        flash("Ўзгартирилди", "ok")
        return redirect(url_for("klient", kid=d["klient_id"], dan=d["sana"].replace(day=1).isoformat(),
                                gacha=max(d["sana"], dt.date.today()).isoformat()))
    f = dict(y)
    f["sana"] = y["sana"].isoformat()
    with db.connect() as con:
        kim = {"kiritgan": fy.nomi(fy.olish(con, y["kiritgan_id"])) if y.get("kiritgan_id") else None,
               "ozgartirgan": fy.nomi(fy.olish(con, y["ozgartirgan_id"])) if y.get("ozgartirgan_id") else None}
    if y["turi"] != "Тўлов":
        f["tolangan_savdo"] = y["tolangan"]
    return render_template("yozuv.html", f=f, nomlar=klient_nomlari(), tovarlar=tovar_nomlari(), yozuv=y, kim=kim)


@app.route("/yozuv/<int:yid>/ochir", methods=["POST"])
@kerak("write")
def yozuv_ochir(yid):
    y = q("SELECT * FROM yozuvlar WHERE id=%s", (yid,), one=True) or abort(404)
    with db.connect() as con:
        con.execute("DELETE FROM yozuvlar WHERE id=%s", (yid,))
        con.commit()
    jurnal("Ёзув ўчирилди", f"#{yid}: {_yozuv_tavsif(y)}")
    flash("Ёзув ўчирилди", "ok")
    return redirect(_xavfsiz_next(request.form.get("qaytish") or url_for("klient", kid=y["klient_id"])))


# ---------------------------------------------------------------- Excel юклаш
@app.route("/yuklash", methods=["GET", "POST"])
@kerak("write")
def yuklash():
    if request.method == "POST":
        f = request.files.get("fayl")
        if not f or not f.filename:
            flash("Файлни танланг", "err")
            return redirect(url_for("yuklash"))
        if not f.filename.lower().endswith((".xlsx", ".xlsm")):
            flash("Фақат .xlsx файл юкланг", "err")
            return redirect(url_for("yuklash"))
        token = uuid.uuid4().hex
        path = os.path.join(TMP, token + ".xlsx")
        f.save(path)
        try:
            p = im.parse_file(path, f.filename)
            with db.connect() as con:
                natija = im.apply(con, p, dry_run=True)
        except ValueError as e:
            flash(str(e), "err")
            return redirect(url_for("yuklash"))
        except Exception as e:  # noqa
            flash(f"Файлни ўқишда хато: {e}", "err")
            return redirect(url_for("yuklash"))
        finally:
            if os.path.exists(path):
                os.remove(path)
        with open(os.path.join(TMP, token + ".json"), "w", encoding="utf-8") as fh:
            json.dump(im.to_json(p), fh, ensure_ascii=False)
        return render_template("yuklash_korish.html", p=p, natija=natija, token=token,
                               namuna=p["yozuvlar"][:400])
    log = q("SELECT * FROM yuklashlar WHERE qoshildi IS NOT NULL ORDER BY id DESC LIMIT 30")
    return render_template("yuklash.html", log=log)


@app.route("/yuklash/tasdiq", methods=["POST"])
@kerak("write")
def yuklash_tasdiq():
    token = request.form.get("token", "")
    if not token.isalnum():
        abort(400)
    path = os.path.join(TMP, token + ".json")
    if not os.path.exists(path):
        flash("Вақт ўтиб кетди, файлни қайта юкланг", "err")
        return redirect(url_for("yuklash"))
    with open(path, encoding="utf-8") as fh:
        p = json.load(fh)
    with db.connect() as con:
        natija = im.apply(con, p, user_id=joriy()["id"])
    os.remove(path)
    jurnal("Excel юкланди", f"{p.get('fayl') or p['turi']}: {natija['qoshildi']} та ёзув"
           + (f", {natija['ochirildi']} та эски алмаштирилди" if natija.get("ochirildi") else ""))
    msg = f"Базага ёзилди: {natija['qoshildi']} та ёзув."
    if natija["bor_edi"]:
        msg += f" {natija['bor_edi']} таси аввал ёзилган экан — қайта ёзилмади."
    if natija["yangi_klientlar"]:
        msg += " Янги клиентлар: " + ", ".join(natija["yangi_klientlar"])
    flash(msg, "ok")
    if p["turi"] == "reys":
        return redirect(url_for("reys", raqam=p["reys_raqam"]))
    return redirect(url_for("index"))


# ---------------------------------------------------------------- Excel юклаб олиш
THIN = Side(style="thin", color="BBBBBB")
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")


def _xlsx(title, subtitle, headers, rows, widths, numfmt):
    wb = Workbook()
    ws = wb.active
    ws.title = "".join(ch for ch in title if ch not in '[]:*?/\\')[:31] or "Лист1"
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=14)
    r0 = 2
    for s in subtitle:
        ws.cell(r0, 1, s)
        r0 += 1
    r0 += 1
    for j, h in enumerate(headers, 1):
        c = ws.cell(r0, j, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, row in enumerate(rows, r0 + 1):
        for j, v in enumerate(row, 1):
            if isinstance(v, Decimal):
                v = float(v)
            c = ws.cell(i, j, v)
            c.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
            if j - 1 in numfmt:
                c.number_format = numfmt[j - 1]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = ws.cell(r0 + 1, 1)
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio


def _send(bio, name):
    return send_file(bio, as_attachment=True, download_name=name,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/eksport/klientlar")
def eksport_klientlar():
    rows = q("SELECT * FROM klient_qarzlari ORDER BY holat, lower(nomi)")
    data = [(i, r["nomi"], r["holat"], r["telefon"], r["kg"], r["summa"], r["tolangan"], r["qarz"], r["oxirgi_sana"])
            for i, r in enumerate(rows, 1)]
    bio = _xlsx("Клиентлар бўйича қарзлар", [f"Сана: {dt.date.today():%d.%m.%Y}"],
                ["№", "Клиент", "Ҳолат", "Телефон", "Олинган кг", "Суммаси", "Тўланган", "Қарз", "Охирги сана"],
                data, [5, 28, 9, 16, 14, 18, 18, 18, 12],
                {4: "#,##0.0", 5: "#,##0", 6: "#,##0", 7: "#,##0", 8: "DD.MM.YYYY"})
    return _send(bio, f"Klientlar_{dt.date.today():%d.%m.%Y}.xlsx")


@app.route("/eksport/klient/<int:kid>")
def eksport_klient(kid):
    k = q("SELECT * FROM klientlar WHERE id=%s", (kid,), one=True) or abort(404)
    dan, gacha = davr()
    bosh = q("SELECT COALESCE(SUM(summa - tolangan),0) s FROM yozuvlar WHERE klient_id=%s AND sana < %s",
             (kid, dan), one=True)["s"]
    rows = q("""SELECT * FROM (SELECT y.*, SUM(summa - tolangan) OVER (ORDER BY sana, tartib, id) qoldiq
                FROM yozuvlar y WHERE klient_id=%s) t WHERE sana BETWEEN %s AND %s ORDER BY sana, tartib, id""",
             (kid, dan, gacha))
    data = [(r["sana"], r["tovar"], r["soni"], r["kg"], r["narx"], r["summa"], r["tolangan"], r["qoldiq"],
             r["izoh"], r["manba"]) for r in rows]
    davr_s = "Ҳамма давр" if dan.year == 2000 else f"Давр: {dan:%d.%m.%Y} — {min(gacha, dt.date.today()):%d.%m.%Y}"
    bio = _xlsx(f"Клиент ҳисоби: {k['nomi']}", [davr_s, f"Давр бошидаги қарз: {float(bosh):,.0f}".replace(",", " ")],
                ["Сана", "Товар номи", "Сони", "Олинган кг", "Нархи", "Суммаси", "Тўланган", "Қарздорлик",
                 "Изох", "Манба"], data, [12, 22, 7, 12, 11, 16, 16, 16, 30, 18],
                {0: "DD.MM.YYYY", 3: "#,##0.0", 4: "#,##0", 5: "#,##0", 6: "#,##0", 7: "#,##0"})
    safe = "".join(ch for ch in k["nomi"] if ch.isalnum() or ch in " _-").strip() or "klient"
    return _send(bio, f"{safe}.xlsx")


@app.route("/eksport/yozuvlar")
def eksport_yozuvlar():
    dan, gacha = davr()
    rows = q("""SELECT y.*, k.nomi klient FROM yozuvlar y JOIN klientlar k ON k.id=y.klient_id
                WHERE sana BETWEEN %s AND %s ORDER BY sana, tartib, y.id""", (dan, gacha))
    data = [(r["sana"], r["klient"], r["turi"], r["tovar"], r["soni"], r["kg"], r["narx"], r["summa"],
             r["tolangan"], r["tolov_turi"], r["izoh"], r["manba"]) for r in rows]
    bio = _xlsx("Ҳамма ёзувлар", [f"Давр: {dan:%d.%m.%Y} — {gacha:%d.%m.%Y}"],
                ["Сана", "Клиент", "Тури", "Товар номи", "Сони", "Олинган кг", "Нархи", "Суммаси", "Тўланган",
                 "Тўлов тури", "Изох", "Манба"], data, [12, 24, 9, 22, 7, 12, 11, 16, 16, 10, 30, 18],
                {0: "DD.MM.YYYY", 5: "#,##0.0", 6: "#,##0", 7: "#,##0", 8: "#,##0"})
    return _send(bio, f"Yozuvlar_{dan:%d.%m.%Y}-{gacha:%d.%m.%Y}.xlsx")


if __name__ == "__main__":
    app.run(debug=True, port=5000)
