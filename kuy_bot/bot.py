# -*- coding: utf-8 -*-
"""Куй оптом — клиентларга ҳисобини (расм + PDF) юборадиган Telegram бот."""
import os, json, time, threading, tempfile, configparser, datetime as dt, traceback
import requests
import telebot
from telebot import types
import hisob

PAPKA = os.path.dirname(os.path.abspath(__file__))
cfg = configparser.ConfigParser()
cfg.read(os.path.join(PAPKA, "config.ini"), encoding="utf-8")
CFG_YOL = os.path.join(PAPKA, "config.ini")
TOKEN = cfg.get("bot", "TOKEN").strip()
if ":" not in TOKEN:  # токен ҳали қўйилмаган — бир марта сўраймиз
    TOKEN = input("BotFather берган токенни шу ерга қўйиб (Ctrl+V), Enter босинг:\n> ").strip()
    cfg.set("bot", "TOKEN", TOKEN)
    with open(CFG_YOL, "w", encoding="utf-8") as fl:
        cfg.write(fl)
EXCEL = cfg.get("bot", "EXCEL_FAYL").strip()
if not os.path.exists(EXCEL):  # номи бошқача бўлса, ўша папкадан «Куй оптом*.xlsx» ни излаймиз
    import glob
    topilgan = sorted(glob.glob(os.path.join(os.path.dirname(EXCEL) or PAPKA, "Куй оптом*.xlsx")),
                      key=os.path.getmtime, reverse=True)
    if topilgan:
        EXCEL = topilgan[0]
AVTO = cfg.get("bot", "AVTO_VAQT", fallback="").strip()
AVTO_KIMGA = cfg.get("bot", "AVTO_KIMGA", fallback="qarzdorlar").strip().lower()

BAZA = os.path.join(PAPKA, "baza.json")
lock = threading.RLock()
bot = telebot.TeleBot(TOKEN, parse_mode=None)

# ---- лог файл (bot_log.txt): ишга тушиш, келган хабарлар, хатолар ----
import logging, sys
LOG_YOL = os.path.join(PAPKA, "bot_log.txt")
_lh = logging.FileHandler(LOG_YOL, encoding="utf-8")
_lh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
telebot.logger.addHandler(_lh)
LOG = logging.getLogger("kuybot")
LOG.addHandler(_lh)
LOG.setLevel(logging.INFO)


def _log_xato(tur, qiymat, tb):
    LOG.error("XATO: %s", "".join(traceback.format_exception(tur, qiymat, tb)))
    sys.__excepthook__(tur, qiymat, tb)


sys.excepthook = _log_xato
threading.excepthook = lambda a: LOG.error("THREAD XATO: %s", "".join(
    traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))


def _kelgan(xabarlar):  # telebot бу ерга фақат хабарларни беради
    for u in xabarlar:
        try:
            LOG.info("XABAR %s: %s", u.from_user.id, (u.text or u.content_type)[:60])
        except Exception:
            pass


bot.set_update_listener(_kelgan)

BTN_10 = "📄 Охирги 10 кун"
BTN_SHU = "📅 Шу ой"
BTN_TANLA = "🗓 Санани танлаш"
BTN_IZOH = "✍️ Изоҳ ёзиш"
BTN_ESKI = ("📄 Шу ой ҳисобим", "📅 Ўтган ой")  # эски тугмалар
SANA_NAMUNA = ("Қайси санадан қайси санагача? Шундай ёзинг:\n"
               "01.10.26 - 28.11.26\n\n(Битта сана ёзсангиз — ўша санадан бугунгача.)")
A_HAMMA = "📤 Ҳаммага юбориш"
A_QARZ = "📤 Қарздорларга юбориш"
A_ULANGAN = "👥 Уланган клиентлар"
A_YORDAM = "❓ Ёрдам"
A_SOROV = "⏳ Сўровлар"
A_CHIQAR = "🗑 Клиентни чиқариш"
A_KLIENT = "🔎 Клиент қарзи"
A_TOLOV = "💰 Тўлов қўшиш"
A_SAYT = "🌐 Сайтга кириш"
A_FOYD = "👥 Фойдаланувчилар"

# ---------------- фойдаланувчилар ва ҳуқуқлар (kuy_baza PostgreSQL) ----------------
# Роллар: read — клиент қарзини кўриш; write — + тўлов, клиентлар билан ишлаш; admin — + фойдаланувчилар.
KUY_BAZA = os.path.join(os.path.dirname(PAPKA), "kuy_baza")
if KUY_BAZA not in sys.path:
    sys.path.insert(0, KUY_BAZA)
try:
    import foydalanuvchi as fy
except Exception:  # noqa
    fy = None
    LOG.error("foydalanuvchi.py топилмади: %s", traceback.format_exc())


def baza_cfg():
    c = configparser.ConfigParser()
    c.read(hisob.BAZA_CONFIG, encoding="utf-8")
    return c


def sayt_url():
    return baza_cfg().get("auth", "sayt_url", fallback="https://sifatmeat.uz").rstrip("/")


def _bdb():
    return hisob._baza_ulanish()


_ROL = {"vaqt": 0.0, "map": {}}


def rollar(yangila=False):
    """{telegram_id: rol} — 10 сония кешланади."""
    if fy and (yangila or time.time() - _ROL["vaqt"] > 10):
        try:
            with _bdb() as con:
                _ROL["map"] = fy.rollar_xaritasi(con)
        except Exception:
            LOG.error("Роллар ўқилмади: %s", traceback.format_exc())
        _ROL["vaqt"] = time.time()
    return _ROL["map"]


def rol(uid):
    try:
        return rollar().get(int(uid))
    except (TypeError, ValueError):
        return None


def xodim(uid):
    """Ҳар қандай рухсати бор (read/write/admin)."""
    return rol(uid) is not None


def admin(uid):
    """Бошқарувчи: write ёки admin (клиентлар, тўловлар, ҳисоб юбориш)."""
    return rol(uid) in ("write", "admin")


def bosh_admin(uid):
    return rol(uid) == "admin"


def boshqaruvchilar():
    return [t for t, r in rollar().items() if r in ("write", "admin")]


def bosh_adminlar():
    return [t for t, r in rollar().items() if r == "admin"]


def fy_id(uid):
    """Telegram ID → foydalanuvchilar.id"""
    try:
        with _bdb() as con:
            u = fy.faol_tg(con, uid)
        return u["id"] if u else None
    except Exception:
        return None


# ---------------- база ----------------
def baza_oqi():
    if os.path.exists(BAZA):
        with open(BAZA, encoding="utf-8") as fl:
            return json.load(fl)
    return {"adminlar": [], "klientlar": {}, "kutish": {}, "oxirgi_avto": ""}


def baza_yoz(b):
    tmp = BAZA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fl:
        json.dump(b, fl, ensure_ascii=False, indent=1)
    os.replace(tmp, BAZA)


B = baza_oqi()


def rows():
    with lock:
        return hisob.oqi(EXCEL)


# ---------------- клавиатуралар ----------------
def kl_klient():
    k = types.ReplyKeyboardMarkup(resize_keyboard=True)
    k.row(BTN_10, BTN_SHU)
    k.row(BTN_TANLA, BTN_IZOH)
    return k


def kl_admin(uid=None):
    """Ролга қараб меню. uid берилмаса — write менюси."""
    k = types.ReplyKeyboardMarkup(resize_keyboard=True)
    r = rol(uid) if uid is not None else "write"
    if r == "read":
        k.row(A_KLIENT, A_SAYT)
        k.row(A_YORDAM)
        return k
    k.row(A_HAMMA, A_QARZ)
    k.row(A_SOROV, A_CHIQAR)
    k.row(A_ULANGAN, A_YORDAM)
    k.row(A_KLIENT, A_TOLOV)
    if r == "admin":
        k.row(A_SAYT, A_FOYD)
    else:
        k.row(A_SAYT)
    return k


def kl_tel():
    k = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    k.add(types.KeyboardButton("📱 Телефон рақамни юбориш", request_contact=True))
    return k


# ---------------- ҳисоб юбориш ----------------
def oy_boshi():
    return dt.date.today().replace(day=1)


_oxirgi_yuborish = {}
_yub_lock = threading.Lock()


def xato_sababi(e):
    """Хатонинг қисқа, тушунарли сабаби."""
    if isinstance(e, telebot.apihelper.ApiTelegramException):
        return f"Telegram: {e.description}"
    if isinstance(e, (requests.exceptions.ConnectionError, ConnectionResetError)):
        return "интернет узилди"
    if isinstance(e, requests.exceptions.Timeout):
        return "Telegram жавоб бермади"
    return f"{type(e).__name__}: {str(e)[:80]}"


def tg(fn, chat_id, *a, **kw):
    """Telegram'га юбориш: гуруҳга ҳар хабар орасида ≥3.5 сония; «Too Many Requests» бўлса кутиб, қайта уринади."""
    guruh = isinstance(chat_id, int) and chat_id < 0
    for urinish in range(6):
        if guruh:
            with _yub_lock:
                kut = _oxirgi_yuborish.get(chat_id, 0) + 3.5 - time.time()
                if kut > 0:
                    time.sleep(kut)
                _oxirgi_yuborish[chat_id] = time.time()
        for x in a:  # файл бўлса — бошидан ўқиймиз
            if hasattr(x, "seek"):
                x.seek(0)
        try:
            return fn(chat_id, *a, **kw)
        except (requests.exceptions.ConnectionError, ConnectionResetError) as e:
            # интернет бир лаҳза узилди (10054) — бир оз кутиб, қайта уринамиз
            if urinish < 5:
                LOG.warning("Юбориш: уланиш узилди (%s), %d-марта қайта уринилади", type(e).__name__, urinish + 1)
                time.sleep(3 * (urinish + 1))
                continue
            raise
        except telebot.apihelper.ApiTelegramException as e:
            if e.error_code == 429 and urinish < 5:
                try:
                    sek = int(e.result_json.get("parameters", {}).get("retry_after", 20))
                except Exception:
                    sek = 20
                print(f"Telegram «кут» деди: {sek} сония кутиб, қайта юбораман...")
                time.sleep(sek + 2)
                continue
            raise


def hisob_yubor(chat_id, klient, dan=None, gacha=None, izoh="", tugma=None, pdf_ham=True):
    h = hisob.hisob(rows(), klient, dan, gacha)
    papka = tempfile.mkdtemp(prefix="kuybot_")
    nom = "".join(c for c in klient if c.isalnum() or c in " -_").strip() or "klient"
    oy = f"{h['dan']:%d.%m.%Y}-{h['gacha']:%d.%m.%Y}"
    png = hisob.rasm(h, os.path.join(papka, f"{nom} {oy}.png"))
    pdf = hisob.pdf(h, os.path.join(papka, f"{nom} {oy}.pdf"))
    qatr = (f"Ҳозирги қарзи: {hisob.f(h['qarz']) or '0'} сўм" if h['qarz'] > -1
            else f"🟢 Биз клиентга қарзмиз: {hisob.f(-h['qarz'])} сўм")
    caption = (f"{izoh}{h['klient']}\n{qatr}\n"
               f"Давр: {hisob.davr(h)}")
    from PIL import Image
    with Image.open(png) as im:
        katta = im.height > 9000 or im.height / im.width > 19
    rm = None if pdf_ham else tugma  # PDF бўлмаса, тугмалар расмнинг тагига
    with open(png, "rb") as fl:
        if katta:
            tg(bot.send_document, chat_id, fl, caption=caption, reply_markup=rm)
        else:
            tg(bot.send_photo, chat_id, fl, caption=caption, reply_markup=rm)
    if pdf_ham:
        with open(pdf, "rb") as fl:
            tg(bot.send_document, chat_id, fl, reply_markup=tugma)
    for x in (png, pdf):
        try:
            os.remove(x)
        except OSError:
            pass
    return h


def yuboriladiganlar(faqat_qarzdor):
    """Юбориладиган клиентлар рўйхати: [[chat_id, клиент], ...] ва қарзи йўқлар сони."""
    with lock:
        ulanganlar = dict(B["klientlar"])
    rs = rows()
    royxat, otkaz = [], 0
    for cid, m in ulanganlar.items():
        k = m.get("klient")
        if not k:
            continue
        if faqat_qarzdor:
            q = sum(r["summa"] - r["tolangan"] for r in rs if r["klient"].lower() == k.lower())
            if abs(q) < 1:  # қарз ҳам, ҳақимиз ҳам йўқ
                otkaz += 1
                continue
        royxat.append([cid, k])
    # ботга уланмаган қарздорлар — NASIYA гуруҳига («G»)
    ulangan = {m.get("klient", "").lower() for m in ulanganlar.values() if m.get("klient")}
    arxiv = arxivdagilar()
    for k in hisob.klientlar(rs):
        if k.lower() in ulangan or k.lower() in arxiv:   # архивдагилар гуруҳга ташланмайди
            continue
        if abs(sum(r["summa"] - r["tolangan"] for r in rs if r["klient"].lower() == k.lower())) >= 1:
            royxat.append(["G", k])
    return royxat, otkaz


def adminlarga(matn, kimga=None, **kw):
    """Бошқарувчиларга (write/admin). reply_markup="MENU" — ҳар бирига ўз менюси."""
    for a in ([kimga] if kimga else boshqaruvchilar()):
        try:
            k2 = dict(kw)
            if k2.get("reply_markup") == "MENU":
                k2["reply_markup"] = kl_admin(a)
            bot.send_message(a, matn, **k2)
        except Exception:
            pass


def tekshiruv(faqat_qarzdor, kimga=None):
    """Аввал ҳар бир клиентнинг ҳисобини АДМИНГА юборади. Клиентларга фақат админ тасдиқлагач кетади."""
    royxat, otkaz = yuboriladiganlar(faqat_qarzdor)
    guruhsiz = 0
    if not B.get("nasiya_guruh"):
        guruhsiz = sum(1 for x in royxat if x[0] == "G")
        royxat = [x for x in royxat if x[0] != "G"]
        if guruhsiz:
            adminlarga(f"⚠️ Ботга уланмаган {guruhsiz} та қарздор бор, лекин бот NASIYA гуруҳига ҳали уланмаган.\n"
                       f"Ботни гуруҳга қўшиб, админ қилинг — кейинги сафар уларнинг ҳисоби гуруҳга тушади.", kimga)
    if not royxat:
        adminlarga("Юборадиган клиент йўқ." + (f"\nҚарзи йўқлар: {otkaz}" if faqat_qarzdor else ""), kimga)
        return
    nid = str(int(time.time()))
    with lock:
        B.setdefault("navbat", {})[nid] = {"royxat": royxat, "holat": {}}
        baza_yoz(B)
    n = len(royxat)
    ng = sum(1 for x in royxat if x[0] == "G")
    adminlarga(f"👁 ТЕКШИРИШ: {n} та клиент{' (қарздорлар)' if faqat_qarzdor else ''}.\n"
               f"Ботга: {n - ng} та · Фақат 👥 NASIYA гуруҳига (уланмаганлар): {ng} та\n"
               f"(Уланган қарздорлар ҳам гуруҳга тушади.)\n"
               f"Клиентларга ҳали ҲЕЧ НАРСА юборилмади — аввал ўзингиз кўриб чиқинг."
               + (f"\nҚарзи йўқлиги учун ўтказилди: {otkaz}" if faqat_qarzdor else ""), kimga)
    xatolar = []
    for i, (cid, k) in enumerate(royxat):
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("✅ Шу клиентга юбор", callback_data=f"n1:{nid}:{i}"),
               types.InlineKeyboardButton("⏭ Юборма", callback_data=f"n0:{nid}:{i}"))
        if cid == "G":
            belgi = f"👁 ТЕКШИРИШ {i + 1}/{n} — 👥 NASIYA гуруҳига (ботга уланмаган, ҳали юборилмади)\n"
        else:
            gr = " + 👥 NASIYA гуруҳига" if B.get("nasiya_guruh") and nasiyaga_boradi(k) else ""
            belgi = f"👁 ТЕКШИРИШ {i + 1}/{n} — ботга{gr} (ҳали юборилмади)\n"
        for a in ([kimga] if kimga else boshqaruvchilar()):
            try:
                hisob_yubor(a, k, izoh=belgi, tugma=kb, pdf_ham=cid != "G")
            except Exception as e:
                xatolar.append(f"{k}: {str(e)[:60]}")
        time.sleep(0.4)
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ Қолганларини клиентларга юбориш", callback_data=f"na:{nid}"))
    kb.add(types.InlineKeyboardButton("❌ Бекор қилиш", callback_data=f"nx:{nid}"))
    matn = (f"Юқорида {n} та клиентнинг ҳисоби.\n\n"
            f"• Хато бўлса — ўша клиент тагидаги «⏭ Юборма»ни босинг.\n"
            f"• Ҳаммаси тўғри бўлса — «✅ Қолганларини клиентларга юбориш».\n"
            f"• Excel'ни тузатиш керак бўлса — «❌ Бекор қилиш», тузатиб, қайтадан юборинг.")
    if xatolar:
        matn += "\n\n⚠️ Тайёрлаб бўлмаганлар:\n" + "\n".join(xatolar[:20])
    adminlarga(matn, kimga, reply_markup=kb)


def qarzi(k):
    return sum(r["summa"] - r["tolangan"] for r in rows() if r["klient"].lower() == k.lower())


_ARX = {"vaqt": 0.0, "set": set()}


def arxivdagilar():
    """Базада «Архив» ҳолатидаги клиентлар (кичик ҳарфда). 15 сония кешланади."""
    if time.time() - _ARX["vaqt"] > 15:
        try:
            with _bdb() as con:
                _ARX["set"] = {r[0].strip().lower() for r in
                               con.execute("SELECT nomi FROM klientlar WHERE holat='Архив'")}
        except Exception:
            LOG.error("Архив рўйхати ўқилмади: %s", traceback.format_exc())
        _ARX["vaqt"] = time.time()
    return _ARX["set"]


def nasiyaga_boradi(k):
    """NASIYA гуруҳига: архивда эмас ва қарзи бор — клиент бизга ёки биз клиентга."""
    return k.lower() not in arxivdagilar() and abs(qarzi(k)) >= 1


def klientga_haqiqiy(nid, i):
    """Навбатдаги i-клиентга ҳисобини юборади. True/False/None (аллақачон ҳал бўлган)."""
    nv = B.get("navbat", {}).get(nid)
    if not nv or i >= len(nv["royxat"]) or str(i) in nv["holat"]:
        return None
    cid, k = nv["royxat"][i]
    natija = "ok"
    try:
        if cid == "G":
            if not B.get("nasiya_guruh"):
                raise RuntimeError("NASIYA гуруҳи уланмаган")
            if k.lower() in arxivdagilar():   # текширувдан кейин архивга ўтказилган бўлса — ташланмайди
                natija = "skip"
            else:
                hisob_yubor(B["nasiya_guruh"], k, pdf_ham=False)
        else:
            hisob_yubor(int(cid), k)
            # уланган қарздор — гуруҳга ҳам
            if B.get("nasiya_guruh") and nasiyaga_boradi(k):
                try:
                    hisob_yubor(B["nasiya_guruh"], k, pdf_ham=False)
                except Exception:
                    traceback.print_exc()
    except Exception as e:
        LOG.error("Ҳисоб юборилмади (%s): %s", k, traceback.format_exc())
        nv.setdefault("sabab", {})[str(i)] = xato_sababi(e)
        natija = "xato"
    with lock:
        nv["holat"][str(i)] = natija
        baza_yoz(B)
    return None if natija == "skip" else natija == "ok"


def qolganini_yubor(nid, kimdan):
    nv = B.get("navbat", {}).get(nid)
    if not nv:
        adminlarga("Бу рўйхат эскирган ёки аллақачон юборилган.", kimdan)
        return
    ok = xato = 0
    xatolar, xato_royxat = [], []
    adminlarga(f"⏳ Юбориляпти... Гуруҳга Telegram чеклови туфайли ҳар 3–4 сонияда биттадан кетади.", kimdan)
    for i in range(len(nv["royxat"])):
        r = klientga_haqiqiy(nid, i)
        if r is None:
            continue
        if r:
            ok += 1
        else:
            xato += 1
            sabab = nv.get("sabab", {}).get(str(i))
            xatolar.append(nv["royxat"][i][1] + (f" — {sabab}" if sabab else ""))
            xato_royxat.append(nv["royxat"][i])
        time.sleep(0.3)
    otk = sum(1 for v in nv["holat"].values() if v == "skip")
    oldin = sum(1 for v in nv["holat"].values() if v == "ok") - ok
    with lock:
        B["navbat"].pop(nid, None)
        baza_yoz(B)
    gr = sum(1 for j, v in nv["holat"].items() if v == "ok" and nv["royxat"][int(j)][0] == "G")
    matn = f"Тайёр ✅\nЮборилди: {ok}" + (f" (+{oldin} та олдинроқ)" if oldin else "")
    matn += f"\n  шундан фақат гуруҳга (уланмаганлар): {gr}\n  Уланган қарздорлар гуруҳга ҳам ташланди."
    matn += f"\nЮборилмади («⏭ Юборма»): {otk}\nХато: {xato}"
    kb = None
    if xato_royxat:
        matn += "\n\n" + "\n".join(xatolar[:150])
        nid2 = str(int(time.time())) + "q"
        with lock:
            B.setdefault("navbat", {})[nid2] = {"royxat": xato_royxat, "holat": {}}
            baza_yoz(B)
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(f"🔁 Хатоларни қайта юбориш ({len(xato_royxat)} та)", callback_data=f"na:{nid2}"))
        kb.add(types.InlineKeyboardButton("❌ Керак эмас", callback_data=f"nx:{nid2}"))
    adminlarga(matn, kimdan, reply_markup=kb)


def boglash(cid, klient, admin_id=None):
    with lock:
        m = B["klientlar"].get(str(cid), {})
        m["klient"] = klient
        m.pop("bosqich", None)
        for mid in [x for x, v in B["kutish"].items() if str(v) == str(cid)]:
            B["kutish"].pop(mid, None)
        B["klientlar"][str(cid)] = m
        baza_yoz(B)
    try:
        bot.send_message(int(cid), f"✅ Сиз «{klient}» ҳисобига уландингиз.\n"
                         f"Ҳисобингизни кўриш учун пастдаги тугмани босинг.",
                         reply_markup=kl_klient())
        hisob_yubor(int(cid), klient)
    except Exception as e:
        if admin_id:
            bot.send_message(admin_id, f"Клиентга юбориб бўлмади: {e}")
    if admin_id:
        bot.send_message(admin_id, f"✅ {m.get('ism','')} {m.get('tel','')} → «{klient}» га уланди.")


def tanlov_tugmalari(nomlar, prefiks):
    hammasi = hisob.klientlar(rows())
    k = types.InlineKeyboardMarkup()
    for n in nomlar[:12]:
        k.add(types.InlineKeyboardButton(n, callback_data=f"{prefiks}:{hammasi.index(n)}"))
    return k


# ---------------- NASIYA гуруҳи ----------------
def guruh_saqla(chat):
    with lock:
        if B.get("nasiya_guruh") == chat.id:
            return False
        B["nasiya_guruh"] = chat.id
        B["nasiya_nomi"] = chat.title or ""
        baza_yoz(B)
    adminlarga(f"✅ Бот «{chat.title}» гуруҳига уланди.\n"
               f"Энди ботга уланмаган қарздорлар ҳисоби (тасдиқлаганингиздан кейин) шу гуруҳга ташланади.")
    return True


@bot.my_chat_member_handler()
def guruhga_qoshildi(u):
    try:
        if u.chat.type in ("group", "supergroup") and u.new_chat_member.status in ("member", "administrator"):
            if "nasiya" in (u.chat.title or "").lower() or admin(u.from_user.id):
                guruh_saqla(u.chat)
    except Exception:
        traceback.print_exc()


@bot.message_handler(func=lambda m: m.chat.type != "private",
                     content_types=telebot.util.content_type_media + telebot.util.content_type_service)
def guruh_xabar(m):
    """Гуруҳдаги хабарларга бот жавоб бермайди — фақат гуруҳни танийди."""
    try:
        if m.content_type == "migrate_to_chat_id" and B.get("nasiya_guruh") == m.chat.id:
            with lock:
                B["nasiya_guruh"] = m.migrate_to_chat_id
                baza_yoz(B)
            return
        if (m.text or "").startswith("/guruh") and admin(m.from_user.id):
            if not guruh_saqla(m.chat):
                bot.reply_to(m, "✅ Бу гуруҳ аллақачон уланган.")
            return
        if not B.get("nasiya_guruh") and "nasiya" in (m.chat.title or "").lower():
            guruh_saqla(m.chat)
    except Exception:
        traceback.print_exc()


# ---------------- буйруқлар ----------------
@bot.message_handler(commands=["start"])
def start(m):
    uid = m.from_user.id
    tolov_va_foyd_tozala(uid)
    if xodim(uid):
        try:  # исм ва username сайтда кўриниши учун
            with _bdb() as con:
                u = fy.faol_tg(con, uid)
                fy.malumot_yangila(con, u["id"], " ".join(x for x in [m.from_user.first_name, m.from_user.last_name]
                                                          if x) or None, m.from_user.username)
        except Exception:
            pass
        if "kirish" in (m.text or ""):
            sayt_havola(m)
            return
        bot.send_message(uid, f"{fy.ROL_NOMI.get(rol(uid), '')} менюси. Клиент номини ёзсангиз, унинг ҳисобини "
                              f"ўзингизга юбораман.", reply_markup=kl_admin(uid))
        return
    if "kirish" in (m.text or ""):
        bot.send_message(uid, f"Сизга ҳали сайтга рухсат берилмаган.\nTelegram ID'ингиз: {uid}\n\n"
                              f"Админ сизни телефон рақамингиз билан қўшган бўлса, пастдаги тугма орқали рақамингизни юборинг.",
                         reply_markup=kl_tel())
        return
    k = B["klientlar"].get(str(uid), {}).get("klient")
    if k:
        bot.send_message(uid, f"Ассалому алайкум! Сиз «{k}» ҳисобига уланган.",
                         reply_markup=kl_klient())
    elif B["klientlar"].get(str(uid), {}).get("bosqich") == "rad":
        qayta_sorov(uid)
    elif B["klientlar"].get(str(uid), {}).get("bosqich") == "kutish":
        bot.send_message(uid, "⏳ Сўровингиз админ тасдиқлашини кутяпти.", reply_markup=types.ReplyKeyboardRemove())
    elif B["klientlar"].get(str(uid), {}).get("bosqich") == "ism":
        bot.send_message(uid, "Ассалому алайкум! ✍️ Исмингизни ёзиб юборинг (масалан: Abbos):",
                         reply_markup=types.ReplyKeyboardRemove())
    else:
        bot.send_message(uid, "Ассалому алайкум! Ҳисобингизни кўриш учун телефон рақамингизни юборинг.",
                         reply_markup=kl_tel())


@bot.message_handler(commands=["admin"])
def admin_kirish(m):
    """Эски «/admin парол» буйруғи — энди админлик телефон рақам орқали."""
    if xodim(m.from_user.id):
        bot.send_message(m.chat.id, f"Сиз: {fy.ROL_NOMI.get(rol(m.from_user.id))}", reply_markup=kl_admin(m.from_user.id))
    else:
        bot.send_message(m.chat.id, "Энди админлик парол билан эмас. Админ бўлсангиз, пастдаги тугма орқали "
                                    "телефон рақамингизни юборинг.", reply_markup=kl_tel())


@bot.message_handler(commands=["id"])
def mening_id(m):
    bot.send_message(m.chat.id, f"Сизнинг Telegram ID: {m.from_user.id}\n(Админга юборинг — шу ID билан қўшади.)")


@bot.message_handler(content_types=["contact"])
def kontakt(m):
    uid = m.from_user.id
    c = m.contact
    if bosh_admin(uid) and FOYD.get(uid, {}).get("qadam") == "kim":   # админ янги фойдаланувчи контактини юборди
        foyd_kim_qabul(uid, kontakt=c)
        return
    if c.user_id and c.user_id == uid and xodim_kontakt(m):
        return
    if c.user_id and c.user_id != uid:
        bot.send_message(uid, "Илтимос, ўзингизнинг рақамингизни тугма орқали юборинг.", reply_markup=kl_tel())
        return
    ism = " ".join(x for x in [m.from_user.first_name, m.from_user.last_name] if x)
    user = f"@{m.from_user.username}" if m.from_user.username else ""
    if B["klientlar"].get(str(uid), {}).get("bosqich") == "kutish":
        bot.send_message(uid, "⏳ Сўровингиз админ тасдиқлашини кутяпти.", reply_markup=types.ReplyKeyboardRemove())
        return
    with lock:
        info = B["klientlar"].get(str(uid), {})
        info.update(ism=ism, tel=c.phone_number, user=user)
        if not info.get("klient"):
            info["bosqich"] = "ism"  # кейинги хабари — исми
        B["klientlar"][str(uid)] = info
        baza_yoz(B)
    if info.get("klient"):
        bot.send_message(uid, "Сиз аллақачон уланган.", reply_markup=kl_klient())
        return
    bot.send_message(uid, "Раҳмат! ✅\n\n✍️ Энди исмингизни ёзиб юборинг (масалан: Abbos):",
                     reply_markup=types.ReplyKeyboardRemove())


def ism_qabul(m):
    """Клиент исмини ёзди — шу исм билан клиент бўлиб қўшилади."""
    uid = m.from_user.id
    nom = " ".join((m.text or "").split())
    if len(nom) < 2 or len(nom) > 60 or nom.startswith("/") or not any(ch.isalpha() for ch in nom):
        bot.send_message(uid, "Илтимос, исмингизни ҳарф билан ёзинг (масалан: Abbos):")
        return
    with lock:
        info = B["klientlar"].get(str(uid), {})
        info["bosqich"] = "kutish"  # админ тасдиқлашини кутяпти
        info["yozgan_ism"] = nom
        B["klientlar"][str(uid)] = info
        baza_yoz(B)
    bot.send_message(uid, "✅ Раҳмат! Сўровингиз юборилди.\nАдмин тасдиқлагандан кейин ҳисобингиз шу ерга келади.",
                     reply_markup=types.ReplyKeyboardRemove())
    sorov_adminga(uid)


_LOT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                ["a","b","v","g","d","e","yo","j","z","i","y","k","l","m","n","o","p","r","s","t","u","f",
                 "x","s","ch","sh","sh","","i","","e","yu","ya","o","q","g","h"]))


def _norm(s):
    s = (s or "").lower().replace("ı", "i")
    s = "".join(_LOT.get(ch, ch) for ch in s)
    for ch in "ʻʼ'`‘’\"«»":
        s = s.replace(ch, "")
    return " ".join(s.split())


def oxshash_top(nom, hammasi, soni=5):
    """Клиент ёзган исмга энг ўхшаш листларни топади (Javoh 728 → Jovoh 728)."""
    import difflib, re
    n = _norm(nom)
    if not n:
        return []
    n_raq = re.findall(r"\d+", n)
    ballar = []
    for x in hammasi:
        xn = _norm(x)
        b = difflib.SequenceMatcher(None, n, xn).ratio()
        if n in xn or xn in n:
            b = max(b, 0.8)
        x_raq = re.findall(r"\d+", xn)
        if n_raq and x_raq:
            b += 0.15 if set(n_raq) & set(x_raq) else -0.2
        # фақат биринчи сўзни солиштириш (масалан «Javoh» ↔ «Jovoh 728»)
        b = max(b, difflib.SequenceMatcher(None, n.split()[0], xn.split()[0]).ratio() - 0.1)
        if b >= 0.6:
            ballar.append((b, x))
    ballar.sort(key=lambda t: -t[0])
    return [x for _, x in ballar[:soni]]


def sorov_matn_tugma(uid):
    """Админ учун: янги клиент сўрови матни ва Қўшиш / Рад этиш тугмалари."""
    info = B["klientlar"].get(str(uid), {})
    nom = info.get("yozgan_ism", "")
    try:
        hammasi = hisob.klientlar(rows())
    except Exception:
        traceback.print_exc()
        hammasi = []
    k = types.InlineKeyboardMarkup()
    aniq = [x for x in hammasi if nom and _norm(x) == _norm(nom)]
    if aniq:
        holat = f"✅ Excel'да «{aniq[0]}» листи бор."
        k.add(types.InlineKeyboardButton(f"✅ Қўшиш ({aniq[0]})", callback_data=f"q:{uid}"))
    else:
        oxshash = oxshash_top(nom, hammasi)
        if nom:
            holat = f"⚠️ Excel'да «{nom}» деган лист йўқ."
        else:
            holat = "⚠️ Исмини ёзмаган."
        if oxshash:
            holat += f"\n\n❓ Листдаги «{oxshash[0]}» ми? Тасдиқлайсизми ёки рад этасизми?"
            if len(oxshash) > 1:
                holat += "\n(Бошқа ўхшашлари ҳам пастда.)"
            for j, x in enumerate(oxshash):
                yozuv = f"✅ Ҳа, тасдиқлаш — «{x}»" if j == 0 else f"✅ «{x}»"
                k.add(types.InlineKeyboardButton(yozuv, callback_data=f"b{uid}:{hammasi.index(x)}"))
        if nom:
            k.add(types.InlineKeyboardButton(f"➕ «{nom}» номи билан қўшиш", callback_data=f"q:{uid}"))
        holat += "\n👉 Ёки шу хабарга ЖАВОБ (reply) қилиб Excel'даги номини ёзинг."
    k.add(types.InlineKeyboardButton("❌ Рад этиш", callback_data=f"r:{uid}"))
    matn = (f"🆕 Клиент қўшилмоқчи: {nom or '—'}\n{info.get('ism','')} {info.get('user','')}\n"
            f"📱 {info.get('tel','')}\nID: {uid}\n\n{holat}")
    return matn, k


QAYTA_VAQT = {}


def qayta_sorov(uid):
    """Рад этилган / чиқарилган клиент Start босса — сўровини дарров админга қайта юборади."""
    if time.time() - QAYTA_VAQT.get(uid, 0) < 30:
        bot.send_message(uid, "⏳ Сўровингиз юборилган, админ жавобини кутинг.")
        return
    QAYTA_VAQT[uid] = time.time()
    with lock:
        info = B["klientlar"].get(str(uid), {})
        info["bosqich"] = "kutish" if info.get("yozgan_ism") else "ism"
        B["klientlar"][str(uid)] = info
        baza_yoz(B)
    if info["bosqich"] == "ism":
        bot.send_message(uid, "✍️ Исмингизни ёзиб юборинг (масалан: Abbos):", reply_markup=types.ReplyKeyboardRemove())
        return
    bot.send_message(uid, "✅ Сўровингиз админга қайта юборилди. Тасдиқлангач ҳисобингиз келади.",
                     reply_markup=types.ReplyKeyboardRemove())
    sorov_adminga(uid, qayta=True)


def sorov_adminga(uid, kimga=None, qayta=False):
    matn, k = sorov_matn_tugma(uid)
    if qayta:
        matn = "🔁 ҚАЙТА СЎРОВ (аввал рад этилган/чиқарилган)\n" + matn
    for a in ([kimga] if kimga else boshqaruvchilar()):
        try:
            x = bot.send_message(a, matn, reply_markup=k)
            with lock:
                B["kutish"][str(x.message_id)] = uid
                baza_yoz(B)
        except Exception:
            pass


def klientni_ochir(cid, xabar=None):
    """Клиентни ботдан бутунлай чиқаради (базадан ўчиради)."""
    cid = str(cid)
    with lock:
        info = B["klientlar"].pop(cid, None)
        if info is not None and info.get("tel"):
            # рақами ва исми сақланади — Start босса, сўрови дарров қайта келади
            B["klientlar"][cid] = {x: info[x] for x in ("ism", "tel", "user", "yozgan_ism") if info.get(x)}
            B["klientlar"][cid]["bosqich"] = "rad"
        for d in ("kutish", "izoh"):
            for mid in [x for x, v in B.get(d, {}).items() if str(v) == cid]:
                B[d].pop(mid, None)
        baza_yoz(B)
    IZOH_REJIM.discard(int(cid))
    if info is not None and xabar:
        try:
            bot.send_message(int(cid), xabar, reply_markup=types.ReplyKeyboardRemove())
        except Exception:
            pass
    return info


@bot.message_handler(commands=["boglash"])
def boglash_cmd(m):
    if not admin(m.from_user.id):
        return
    q = m.text.split(maxsplit=2)
    if len(q) < 3:
        bot.send_message(m.chat.id, "Ёзилиши: /boglash ID Клиент номи")
        return
    t = hisob.topish(rows(), q[2])
    if len(t) == 1:
        boglash(q[1], t[0], m.chat.id)
    elif t:
        bot.send_message(m.chat.id, "Қайси бири?", reply_markup=tanlov_tugmalari(t, f"b{q[1]}"))
    else:
        bot.send_message(m.chat.id, "Бундай клиент топилмади.")


@bot.message_handler(commands=["ochir"])
def ochir(m):
    if not admin(m.from_user.id):
        return
    q = m.text.split()
    if len(q) == 2 and q[1] in B["klientlar"]:
        with lock:
            B["klientlar"].pop(q[1])
            baza_yoz(B)
        bot.send_message(m.chat.id, "Ўчирилди.")
    else:
        bot.send_message(m.chat.id, "Ёзилиши: /ochir ID  (ID ни «Уланган клиентлар»дан олинг)")


@bot.message_handler(commands=["yubor"])
def yubor_bitta(m):
    """/yubor Клиент номи — шу клиентга ҳисобини юбориш."""
    if not admin(m.from_user.id):
        return
    q = m.text.split(maxsplit=1)
    if len(q) < 2:
        bot.send_message(m.chat.id, "Ёзилиши: /yubor Клиент номи")
        return
    t = hisob.topish(rows(), q[1])
    if len(t) != 1:
        bot.send_message(m.chat.id, "Аниқ номини ёзинг." if t else "Топилмади.")
        return
    cidlar = [c for c, v in B["klientlar"].items() if v.get("klient") == t[0]]
    if not cidlar:
        bot.send_message(m.chat.id, f"«{t[0]}» ботга уланмаган.")
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ Клиентга юбор", callback_data=f"y:{hisob.klientlar(rows()).index(t[0])}"),
           types.InlineKeyboardButton("❌ Юборма", callback_data="yx:0"))
    yubor_xavfsiz_t(m.chat.id, t[0], kb)


def yubor_xavfsiz_t(chat_id, k, kb):
    try:
        hisob_yubor(chat_id, k, izoh="👁 ТЕКШИРИШ (клиентга ҳали юборилмади)\n", tugma=kb)
    except Exception:
        traceback.print_exc()
        bot.send_message(chat_id, "Ҳозир ҳисобни олиб бўлмади, бироздан кейин уриниб кўринг.")


# ---------------- изоҳлар ----------------
IZOH_FAYL = os.path.join(PAPKA, "izohlar.csv")
IZOH_REJIM = set()  # «Изоҳ ёзиш» ни босган клиентлар — кейинги хабари албатта изоҳ


def faqat_sana(matn):
    """Хабар фақат саналардан иборат бўлса True (масалан «01.10.26 - 28.11.26»)."""
    import re
    qolgan = re.sub(r"\d{1,2}[./,-]\d{1,2}[./,-]\d{2,4}", "", matn or "")
    qolgan = re.sub(r"(дан|гача|gacha|dan|до|с|по)", "", qolgan, flags=re.I)
    return not re.search(r"[^\s\-–—.,:]", qolgan)


def izoh_qabul(m, klient):
    """Клиент изоҳини админларга юборади ва izohlar.csv га ёзади."""
    uid = m.from_user.id
    info = B["klientlar"].get(str(uid), {})
    vaqt = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    try:
        yangi = not os.path.exists(IZOH_FAYL)
        with open(IZOH_FAYL, "a", encoding="utf-8-sig") as fl:
            if yangi:
                fl.write("Сана;Клиент;Исм;Телефон;Изоҳ\n")
            fl.write(";".join([vaqt, klient, info.get("ism", ""), info.get("tel", ""),
                               m.text.replace(";", ",").replace("\n", " ")]) + "\n")
    except Exception:
        traceback.print_exc()
    yuborildi = False
    for a in boshqaruvchilar():
        try:
            x = bot.send_message(a, f"✍️ Изоҳ — {klient}\n" + ", ".join(x for x in [info.get('ism',''), info.get('tel',''), vaqt] if x) + "\n\n"
                                    f"{m.text}\n\n👉 Жавоб бериш учун шу хабарга ЖАВОБ (reply) қилинг.")
            with lock:
                B.setdefault("izoh", {})[str(x.message_id)] = uid
                baza_yoz(B)
            yuborildi = True
        except Exception:
            pass
    bot.send_message(uid, "✅ Изоҳингиз юборилди. Жавоб шу ерга келади." if yuborildi
                     else "Ҳозир юбориб бўлмади, бироздан кейин уриниб кўринг.", reply_markup=kl_klient())


# ---------------- тугмалар ----------------
@bot.message_handler(func=lambda m: m.text in (BTN_10, BTN_SHU, BTN_TANLA, BTN_IZOH) + BTN_ESKI)
def klient_tugma(m):
    k = B["klientlar"].get(str(m.from_user.id), {}).get("klient")
    if not k and B["klientlar"].get(str(m.from_user.id), {}).get("bosqich") == "rad":
        qayta_sorov(m.from_user.id)
        return
    if not k and B["klientlar"].get(str(m.from_user.id), {}).get("bosqich") == "kutish":
        bot.send_message(m.chat.id, "⏳ Сўровингиз админ тасдиқлашини кутяпти.")
        return
    if not k and not admin(m.from_user.id):
        bot.send_message(m.chat.id, "Сиз ҳали тасдиқланмагансиз. Телефон рақамингизни юборинг.",
                         reply_markup=kl_tel())
        return
    if m.text == BTN_TANLA:
        bot.send_message(m.chat.id, SANA_NAMUNA)
        return
    if m.text == BTN_IZOH:
        IZOH_REJIM.add(m.from_user.id)
        bot.send_message(m.chat.id, "Изоҳингизни ёзиб юборинг. Масалан:\n"
                                    "«Охирги олган қўйим 115 000 дан эди»")
        return
    if not k:
        bot.send_message(m.chat.id, "Клиент номини ёзинг, масалан: Abbos 01.10.26 - 28.11.26")
        return
    yubor_xavfsiz(m.chat.id, k, oy_boshi() if m.text in (BTN_SHU,) + BTN_ESKI else None, None)


def yubor_xavfsiz(chat_id, k, dan, gacha):
    bot.send_chat_action(chat_id, "upload_photo")
    try:
        hisob_yubor(chat_id, k, dan, gacha)
    except Exception:
        traceback.print_exc()
        bot.send_message(chat_id, "Ҳозир ҳисобни олиб бўлмади, бироздан кейин уриниб кўринг.")


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text in (A_HAMMA, A_QARZ))
def tarqat_sorov(m):
    qarz = m.text == A_QARZ
    soni = sum(1 for v in B["klientlar"].values() if v.get("klient"))
    k = types.InlineKeyboardMarkup()
    k.add(types.InlineKeyboardButton("✅ Ҳа, юбор", callback_data="t:q" if qarz else "t:h"),
          types.InlineKeyboardButton("❌ Йўқ", callback_data="t:x"))
    bot.send_message(m.chat.id, f"{'Қарздор' if qarz else 'Ҳамма'} уланган клиентларга "
                                f"(жами уланган: {soni}) охирги 10 кунлик ҳисобини юборайми?\n\n"
                                f"👁 Аввал ҳаммасини СИЗГА юбораман — текшириб, кейин клиентларга жўнатасиз.\n"
                                f"👥 Ҳамма қарздорлар (уланган ва уланмаган) — NASIYA гуруҳига ҳам.",
                     reply_markup=k)


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text == A_ULANGAN)
def ulanganlar(m):
    q = []
    for cid, v in B["klientlar"].items():
        if v.get("bosqich") == "rad":
            continue
        q.append(f"{v.get('klient') or '⏳ тасдиқланмаган'} — {v.get('ism','')} {v.get('tel','')} (ID {cid})")
    matn = "\n".join(sorted(q, key=str.lower)) or "Ҳали ҳеч ким уланмаган."
    if q:
        matn = f"👥 Ботга қўшилганлар: {len(q)} та\n\n" + matn
    for i in range(0, len(matn), 3800):
        bot.send_message(m.chat.id, matn[i:i + 3800])
    if q:
        chiqar_royxat(m)


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text == A_SOROV)
def sorovlar(m):
    kutayotgan = [cid for cid, v in B["klientlar"].items() if not v.get("klient") and v.get("bosqich") != "rad"]
    if not kutayotgan:
        bot.send_message(m.chat.id, "Ҳозир кутаётган сўров йўқ ✅")
        return
    bot.send_message(m.chat.id, f"⏳ Кутаётган сўровлар: {len(kutayotgan)} та")
    for cid in kutayotgan:
        sorov_adminga(cid, m.chat.id)


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text == A_CHIQAR)
def chiqar_royxat(m):
    q = sorted([x for x in B["klientlar"].items() if x[1].get("bosqich") != "rad"],
               key=lambda x: (x[1].get("klient") or "~").lower())
    if not q:
        bot.send_message(m.chat.id, "Ботда ҳали ҳеч ким йўқ.")
        return
    k = types.InlineKeyboardMarkup()
    for cid, v in q[:90]:
        nom = v.get("klient") or ("⏳ " + (v.get("yozgan_ism") or v.get("ism") or cid))
        k.add(types.InlineKeyboardButton(f"❌ {nom} — {v.get('tel','')}", callback_data=f"o:{cid}"))
    bot.send_message(m.chat.id, "Кимни ботдан чиқарасиз? Номини босинг:", reply_markup=k)


@bot.message_handler(func=lambda m: xodim(m.from_user.id) and m.text == A_KLIENT)
def klient_qarzi_royxat(m):
    """Қарздор клиентлар рўйхати — бирини боссангиз, ўша клиентнинг ҳисоби СИЗГА келади."""
    try:
        _klient_qarzi_royxat(m)
    except Exception as e:
        LOG.error("Клиент қарзи хато: %s", traceback.format_exc())
        bot.send_message(m.chat.id, f"⚠️ Хато: {str(e)[:150]}")


def _klient_qarzi_royxat(m):
    rs = rows()
    hammasi = hisob.klientlar(rs)
    qarzlar = {}
    for r in rs:
        qarzlar[r["klient"].lower()] = qarzlar.get(r["klient"].lower(), 0) + r["summa"] - r["tolangan"]
    qarzdorlar = sorted([k for k in hammasi if abs(qarzlar.get(k.lower(), 0)) >= 1], key=str.lower)
    if not qarzdorlar:
        bot.send_message(m.chat.id, "Ҳозир қарздор клиент йўқ.")
        return
    ular = [k for k in qarzdorlar if qarzlar[k.lower()] > 0]
    biz = [k for k in qarzdorlar if qarzlar[k.lower()] < 0]
    bot.send_message(m.chat.id, f"🔎 Клиентлар бизга қарз: {len(ular)} та, жами {hisob.f(sum(qarzlar[k.lower()] for k in ular)) or 0} сўм.\n"
                     f"🟢 Биз клиентларга қарз: {len(biz)} та, жами {hisob.f(-sum(qarzlar[k.lower()] for k in biz)) or 0} сўм.\n"
                     f"Клиентни босинг — ҳисоби сизга келади.\n"
                     f"(Рўйхатда йўқ клиентни кўриш учун номини ёзиб юборинг.)")
    for bosh in range(0, len(qarzdorlar), 90):  # Telegram: битта хабарда 100 тагача тугма
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(*[types.InlineKeyboardButton((f"🟢 {k} — биз қарз {hisob.f(-qarzlar[k.lower()])}"
                                             if qarzlar[k.lower()] < 0 else f"{k} — {hisob.f(qarzlar[k.lower()])}"),
                                            callback_data=f"kq:{hammasi.index(k)}")
                 for k in qarzdorlar[bosh:bosh + 90]])
        bot.send_message(m.chat.id, f"{bosh + 1}–{min(bosh + 90, len(qarzdorlar))}:", reply_markup=kb)


@bot.message_handler(func=lambda m: xodim(m.from_user.id) and m.text == A_YORDAM)
def yordam(m):
    if not admin(m.from_user.id):
        bot.send_message(m.chat.id,
            "👁 Сизда Read ҳуқуқи бор:\n"
            "• «🔎 Клиент қарзи» — қарздорлар рўйхати, клиентни боссангиз ҳисоби келади\n"
            "• Клиент номини ёзинг — ҳисобини юбораман. Давр билан: Abbos 01.10.26 - 28.11.26\n"
            "• «🌐 Сайтга кириш» — сайтга паролсиз кириш ҳаволаси (кўриш ва Excel'га экспорт)",
            reply_markup=kl_admin(m.from_user.id))
        return
    qosh = ("• «👥 Фойдаланувчилар» — ходим қўшиш (телефон ёки Telegram ID билан), ўчириш, Write бериш/олиш\n"
            if bosh_admin(m.from_user.id) else "")
    bot.send_message(m.chat.id, qosh +
        "• «🌐 Сайтга кириш» — сайтга паролсиз кириш ҳаволаси (бир марталик)\n"
        "• Клиент номини ёзинг — охирги 10 кунлик ҳисобини ўзингизга юбораман.\n"
        "• Давр билан: Abbos 01.10.26 - 28.11.26\n"
        "• Янги клиент: рақам юборади → исмини ёзади → сизга «✅ Қўшиш / ❌ Рад этиш» тугмалари келади. "
        "Исми Excel'да бўлмаса, ўхшаш листлар тугмаси чиқади ёки хабарга жавоб қилиб тўғри номини ёзасиз.\n"
        "• «⏳ Сўровлар» — тасдиқ кутаётганлар (ўша ерда рад этиш мумкин)\n"
        "• «🗑 Клиентни чиқариш» — адашиб қўшилганни ботдан чиқариш\n"
        "• Клиент изоҳ ёзса, сизга келади — ўша хабарга жавоб қилсангиз, жавобингиз клиентга боради. "
        "Ҳамма изоҳлар kuy_bot\\izohlar.csv да сақланади.\n"
        "• «💰 Тўлов қўшиш» — клиент → тўлов тури → сана → сумма → изоҳ → тасдиқлаш. Тўлов базага ёзилади.\n"
        "• /yubor Ном — битта клиентга ҳисобини юбориш\n"
        "• /boglash ID Ном — қўлда улаш\n"
        "• /ochir ID — клиентни ботдан узиш\n"
        "• «Ҳаммага / Қарздорларга юбориш» — аввал ҳаммасини СИЗГА юборади. Ҳар бирининг тагида "
        "«✅ Шу клиентга юбор / ⏭ Юборма», охирида «✅ Қолганларини клиентларга юбориш / ❌ Бекор қилиш».\n"
        "• Ҳамма қарздорлар (уланган ҳам, уланмаган ҳам) ҳисоби NASIYA гуруҳига ташланади (бот гуруҳда админ бўлиши керак). "
        "Гуруҳни қайта улаш: гуруҳда /guruh деб ёзинг.\n\n"
        "Рақамлар «Куй оптом» файлидан олинади: олдин Excel'да «Обновить всё» қилиб, сақланг.")


@bot.callback_query_handler(func=lambda c: True)
def callback(c):
    uid = c.from_user.id
    LOG.info("TUGMA %s: %s", uid, c.data)
    if not xodim(uid):
        bot.answer_callback_query(c.id, "Рухсатингиз йўқ.")
        return
    d = c.data
    bot.answer_callback_query(c.id)
    if foyd_callback(c):
        return
    if not admin(uid):  # read: фақат ҳисобни кўриш
        if not d.startswith(("kq:", "k:", "yx:")):
            bot.send_message(uid, "Бу амал учун ✍️ Write ҳуқуқи керак.")
            return
    if tolov_callback(c):
        return
    if d.startswith("t:"):
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        if d == "t:x":
            bot.send_message(uid, "Бекор қилинди.")
            return
        bot.send_message(uid, "👁 Аввал ҳаммасини текшириш учун сизга юборяпман...")
        threading.Thread(target=tekshiruv, args=(d == "t:q", uid), daemon=True).start()
        return
    if d.startswith(("n1:", "n0:")):  # битта клиент: юбор / юборма
        _, nid, i = d.split(":")
        i = int(i)
        nv = B.get("navbat", {}).get(nid)
        if not nv:
            bot.send_message(uid, "Бу рўйхат эскирган ёки аллақачон юборилган.")
            return
        k = nv["royxat"][i][1]
        if str(i) in nv["holat"]:
            bot.send_message(uid, f"«{k}» аллақачон ҳал қилинган.")
            return
        if d.startswith("n0:"):
            with lock:
                nv["holat"][str(i)] = "skip"
                baza_yoz(B)
            yozuv = "⏭ Юборилмайди"
        else:
            r = klientga_haqiqiy(nid, i)
            yozuv = "✅ Клиентга юборилди" if r else ("⏭ Архивда — ташланмади" if r is None else "⚠️ Юбориб бўлмади")
        try:
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton(f"{yozuv} — {k}", callback_data="yx:0"))
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=kb)
        except Exception:
            pass
        return
    if d.startswith(("na:", "nx:")):  # ҳаммасини юбориш / бекор қилиш
        nid = d.split(":", 1)[1]
        try:
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        except Exception:
            pass
        if d.startswith("nx:"):
            with lock:
                nv = B.get("navbat", {}).pop(nid, None)
                baza_yoz(B)
            oldin = sum(1 for v in (nv or {}).get("holat", {}).values() if v == "ok")
            bot.send_message(uid, "❌ Бекор қилинди. Клиентларга юборилмади."
                             + (f"\n(Олдинроқ алоҳида юборилганлар: {oldin})" if oldin else ""))
            return
        bot.send_message(uid, "Клиентларга юбориляпти, тугагач хабар бераман...")
        threading.Thread(target=qolganini_yubor, args=(nid, uid), daemon=True).start()
        return
    if d.startswith("yx:"):
        try:
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        except Exception:
            pass
        return
    if d.startswith(("q:", "r:", "o:", "oy:", "on:")):
        amal, cid = d.split(":", 1)
        info = B["klientlar"].get(cid)
        try:
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        except Exception:
            pass
        if amal == "on":
            bot.send_message(uid, "Бекор қилинди.")
            return
        if info is None or info.get("bosqich") == "rad":
            bot.send_message(uid, "Бу клиент ботда йўқ (аллақачон рад этилган ёки ўчирилган).")
            return
        nom = info.get("klient") or info.get("yozgan_ism") or info.get("ism") or cid
        if amal in ("q", "r") and info.get("klient"):
            bot.send_message(uid, f"«{info['klient']}» аллақачон қўшилган.")
            return
        if amal == "q":
            ism = info.get("yozgan_ism", "")
            hammasi = hisob.klientlar(rows())
            aniq = [x for x in hammasi if ism and _norm(x) == _norm(ism)]
            if not (aniq or ism):
                bot.send_message(uid, "Исми йўқ — шу сўровга ЖАВОБ қилиб Excel'даги номини ёзинг.")
                return
            boglash(cid, aniq[0] if aniq else ism, uid)
        elif amal == "r":
            klientni_ochir(cid, "❌ Сўровингиз рад этилди.")
            bot.send_message(uid, f"❌ {nom} {info.get('tel','')} — рад этилди.")
        elif amal == "o":
            k = types.InlineKeyboardMarkup()
            k.add(types.InlineKeyboardButton("✅ Ҳа, чиқар", callback_data=f"oy:{cid}"),
                  types.InlineKeyboardButton("❌ Йўқ", callback_data=f"on:{cid}"))
            bot.send_message(uid, f"«{nom}» ({info.get('ism','')} {info.get('tel','')}) ботдан чиқарилсинми?",
                             reply_markup=k)
        elif amal == "oy":
            klientni_ochir(cid, "Сиз ботдан чиқарилдингиз.")
            bot.send_message(uid, f"🗑 «{nom}» ботдан чиқарилди.")
        return
    hammasi = hisob.klientlar(rows())
    pre, i = d.rsplit(":", 1)
    nom = hammasi[int(i)] if int(i) < len(hammasi) else None
    if not nom:
        return
    if pre == "y":  # /yubor текширувидан кейин — клиентга юбориш
        try:
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        except Exception:
            pass
        cidlar = [x for x, v in B["klientlar"].items() if v.get("klient") == nom]
        ok = 0
        for x in cidlar:
            try:
                hisob_yubor(int(x), nom)
                ok += 1
            except Exception:
                traceback.print_exc()
        bot.send_message(uid, f"✅ «{nom}» га юборилди." if ok else f"⚠️ «{nom}» га юбориб бўлмади.")
        return
    if pre == "kq":  # «🔎 Клиент қарзи» рўйхатидан — ҳисоб админга
        bot.send_chat_action(uid, "upload_photo")
        kb = types.InlineKeyboardMarkup()
        if admin(uid) and any(v.get("klient") == nom for v in B["klientlar"].values()):
            kb.add(types.InlineKeyboardButton("📤 Клиентга юбор", callback_data=f"y:{i}"))
        qator = []
        if admin(uid) and B.get("nasiya_guruh") and nom.lower() not in arxivdagilar():
            qator.append(types.InlineKeyboardButton("👥 NASIYA гуруҳига ташла", callback_data=f"kg:{i}"))
        qator.append(types.InlineKeyboardButton("⏭ Юборма", callback_data="yx:0"))
        kb.row(*qator)
        try:
            hisob_yubor(uid, nom, tugma=kb)
        except Exception:
            traceback.print_exc()
            bot.send_message(uid, "Ҳозир ҳисобни олиб бўлмади, бироздан кейин уриниб кўринг.")
        return
    if pre == "kg":  # битта клиент ҳисобини NASIYA гуруҳига
        try:
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        except Exception:
            pass
        try:
            hisob_yubor(B["nasiya_guruh"], nom, pdf_ham=False)
            bot.send_message(uid, f"✅ «{nom}» ҳисоби NASIYA гуруҳига ташланди.")
        except Exception as e:
            traceback.print_exc()
            bot.send_message(uid, f"⚠️ «{nom}» ни гуруҳга ташлаб бўлмади: {str(e)[:80]}")
        return
    if pre == "k":
        dv = B.get("admin_davr", {}).pop(str(uid), ["", ""])
        yubor_xavfsiz(uid, nom, *[dt.date.fromisoformat(x) if x else None for x in dv])
    elif pre.startswith("b"):
        try:
            bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        except Exception:
            pass
        if B["klientlar"].get(pre[1:], {"bosqich": "rad"}).get("bosqich") == "rad":
            bot.send_message(uid, "Бу клиент ботда йўқ (рад этилган ёки ўчирилган).")
            return
        boglash(pre[1:], nom, uid)


# ---------------- 💰 Тўлов қўшиш (админ) ----------------
# Қадамлар: клиент → тўлов тури → сана → сумма → изоҳ → тасдиқлаш → базага (kuy_baza PostgreSQL) ёзилади.
TOLOV = {}                       # uid -> {"qadam":..., "kid":..., "nomi":..., "tur":..., "sana":..., "summa":..., "izoh":...}
TOLOV_TURLARI = ["Банк", "Нахт", "Карта"]
MENU_TUGMALAR = {A_HAMMA, A_QARZ, A_ULANGAN, A_YORDAM, A_SOROV, A_CHIQAR, A_KLIENT, A_TOLOV, A_SAYT, A_FOYD}


def _bekor_tugma(kb=None):
    kb = kb or types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❌ Бекор қилиш", callback_data="tx"))
    return kb


def _klient_qarzi_db(kid):
    with _bdb() as con:
        r = con.execute("SELECT COALESCE(SUM(summa - tolangan), 0) FROM yozuvlar WHERE klient_id=%s", (kid,)).fetchone()
    return float(r[0] or 0)


def _summa_oqi(matn):
    """«43 000 000», «43000000», «43 млн», «43,5 mln», «500 минг» → сон."""
    import re
    t = matn.lower().replace("\xa0", " ").strip()
    kop = 1
    if re.search(r"(млн|mln|million|миллион)", t):
        kop = 1_000_000
    elif re.search(r"(минг|ming|тыс|k\b)", t):
        kop = 1_000
    raqam = re.sub(r"[^\d.,]", "", t)
    if not raqam:
        return None
    if kop > 1:
        raqam = raqam.replace(",", ".")
    else:
        raqam = raqam.replace(",", "").replace(".", "") if raqam.count(".") + raqam.count(",") > 1 or \
            re.search(r"[.,]\d{3}$", raqam) else raqam.replace(",", ".")
    try:
        v = float(raqam) * kop
    except ValueError:
        return None
    return round(v, 2) if v > 0 else None


def _sana_oqi(matn):
    import re
    m = re.search(r"(\d{1,2})[./,-](\d{1,2})(?:[./,-](\d{2,4}))?", matn)
    if not m:
        return None
    k, o, y = int(m.group(1)), int(m.group(2)), m.group(3)
    y = int(y) if y else dt.date.today().year
    if y < 100:
        y += 2000
    try:
        return dt.date(y, o, k)
    except ValueError:
        return None


def tolov_klient_royxati(uid, qidiruv=None):
    with _bdb() as con:
        if qidiruv:
            rs = con.execute("SELECT id, nomi FROM klientlar WHERE nomi ILIKE %s ORDER BY lower(nomi) LIMIT 60",
                             (f"%{qidiruv.strip()}%",)).fetchall()
        else:
            rs = con.execute("SELECT id, nomi FROM klientlar WHERE holat='Актив' ORDER BY lower(nomi)").fetchall()
    if not rs:
        bot.send_message(uid, f"«{qidiruv}» бўйича клиент топилмади. Бошқача ёзиб кўринг.", reply_markup=_bekor_tugma())
        return
    if qidiruv:
        bot.send_message(uid, f"🔎 «{qidiruv}» — {len(rs)} та топилди:")
    for bosh in range(0, len(rs), 90):
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(*[types.InlineKeyboardButton(n, callback_data=f"tk:{i}") for i, n in rs[bosh:bosh + 90]])
        if bosh + 90 >= len(rs):
            _bekor_tugma(kb)
        bot.send_message(uid, f"{bosh + 1}–{min(bosh + 90, len(rs))}:", reply_markup=kb)


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text == A_TOLOV)
def tolov_bosh(m):
    uid = m.from_user.id
    FOYD.pop(uid, None)
    TOLOV[uid] = {"qadam": "klient"}
    bot.send_message(uid, "💰 Тўлов қўшиш.\n1️⃣ Ким тўлади? Клиентни танланг ёки номини ёзиб юборинг (масалан: umid):")
    try:
        tolov_klient_royxati(uid)
    except Exception as e:
        LOG.error("Тўлов: клиентлар рўйхати хато: %s", traceback.format_exc())
        TOLOV.pop(uid, None)
        bot.send_message(uid, f"⚠️ Базага уланиб бўлмади: {str(e)[:150]}")


def tolov_tur_sora(uid):
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(*[types.InlineKeyboardButton(t, callback_data=f"tt:{t}") for t in TOLOV_TURLARI])
    bot.send_message(uid, f"👤 {TOLOV[uid]['nomi']}\n2️⃣ Тўлов тури?", reply_markup=_bekor_tugma(kb))


def tolov_sana_sora(uid):
    bugun = dt.date.today()
    kecha = bugun - dt.timedelta(days=1)
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton(f"Бугун ({bugun:%d.%m})", callback_data=f"ts:{bugun.isoformat()}"),
           types.InlineKeyboardButton(f"Кеча ({kecha:%d.%m})", callback_data=f"ts:{kecha.isoformat()}"))
    TOLOV[uid]["qadam"] = "sana"
    bot.send_message(uid, "3️⃣ Сана? Тугмани босинг ёки ёзинг (масалан: 03.12.26):", reply_markup=_bekor_tugma(kb))


def tolov_summa_sora(uid):
    TOLOV[uid]["qadam"] = "summa"
    bot.send_message(uid, "4️⃣ Сумма қанча? (масалан: 43 000 000 ёки 43 млн)", reply_markup=_bekor_tugma())


def tolov_izoh_sora(uid):
    TOLOV[uid]["qadam"] = "izoh"
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("➖ Изоҳсиз", callback_data="ti:-"))
    bot.send_message(uid, "5️⃣ Изоҳ? (масалан: тўловчи фирма номи) Ёки «Изоҳсиз» тугмасини босинг.",
                     reply_markup=_bekor_tugma(kb))


def tolov_tasdiq_sora(uid):
    t = TOLOV[uid]
    t["qadam"] = "tasdiq"
    try:
        eski = _klient_qarzi_db(t["kid"])
    except Exception:
        eski = None
    matn = (f"Текширинг:\n\n👤 Клиент: {t['nomi']}\n💳 Тури: {t['tur']}\n📅 Сана: {t['sana']:%d.%m.%Y}\n"
            f"💰 Сумма: {hisob.f(t['summa'])} сўм\n📝 Изоҳ: {t.get('izoh') or '—'}")
    if eski is not None:
        matn += f"\n\nҲозирги қарзи: {hisob.f(eski) or 0}\nТўловдан кейин: {hisob.f(eski - t['summa']) or 0}"
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("✅ Тасдиқлаш", callback_data="ty"),
           types.InlineKeyboardButton("❌ Бекор қилиш", callback_data="tx"))
    bot.send_message(uid, matn, reply_markup=kb)


def tolov_saqla(uid):
    t = TOLOV.pop(uid, None)
    if not t or t.get("qadam") != "tasdiq":
        bot.send_message(uid, "Бу тўлов аллақачон сақланган ёки бекор қилинган.")
        return
    try:
        with _bdb() as con:
            con.execute(
                "INSERT INTO yozuvlar (sana, klient_id, turi, tovar, summa, tolangan, tolov_turi, izoh, manba, manba_turi, "
                "tartib, kiritgan_id) VALUES (%s, %s, 'Тўлов', %s, 0, %s, %s, %s, 'Telegram бот', 'қўлда', 0.75, %s)",
                (t["sana"], t["kid"], f"Тўлов ({t['tur']})", t["summa"], t["tur"], t.get("izoh") or None, fy_id(uid)))
            if fy:
                fy.jurnal(con, fy_id(uid), "Тўлов ёзилди (бот)",
                          f"{t['sana']:%d.%m.%Y}, {t['nomi']}, {t['tur']}, " + f"{t['summa']:,.0f}".replace(",", " "))
            con.commit()
        hisob._bkesh["rows"] = None          # бот ҳисоблари дарров янгилансин
        yangi = _klient_qarzi_db(t["kid"])
    except Exception as e:
        LOG.error("Тўлов сақлаш хато: %s", traceback.format_exc())
        bot.send_message(uid, f"⚠️ Тўловни сақлаб бўлмади: {str(e)[:150]}\nҲеч нарса ёзилмади, қайта уриниб кўринг.",
                         reply_markup=kl_admin(uid))
        return
    LOG.info("TOLOV %s: %s %s %s %s", uid, t["nomi"], t["tur"], t["sana"], t["summa"])
    kb = None
    try:
        hammasi = hisob.klientlar(rows())
        if t["nomi"] in hammasi:
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("🧾 Ҳисобини кўриш", callback_data=f"kq:{hammasi.index(t['nomi'])}"))
    except Exception:
        pass
    bot.send_message(uid, f"✅ Тўлов қўшилди: {t['nomi']} — {hisob.f(t['summa'])} сўм ({t['tur']}, {t['sana']:%d.%m.%Y}).\n"
                          f"Янги қарзи: {hisob.f(yangi) or 0} сўм.", reply_markup=kb or kl_admin(uid))
    for a in bosh_adminlar():          # бошқа админлар ҳам билиб турсин
        if a != uid:
            try:
                bot.send_message(a, f"💰 Янги тўлов (бот орқали): {t['nomi']} — {hisob.f(t['summa'])} сўм, {t['tur']}, {t['sana']:%d.%m.%Y}")
            except Exception:
                pass


def tolov_callback(c):
    """«t…» тугмалари. True қайтарса — тугма шу ерда ҳал бўлди."""
    uid, d = c.from_user.id, c.data
    if d not in ("tx", "ty") and not d.startswith(("tk:", "tt:", "ts:", "ti:")):
        return False
    try:
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
    except Exception:
        pass
    if d == "tx":
        TOLOV.pop(uid, None)
        bot.send_message(uid, "❌ Тўлов бекор қилинди.", reply_markup=kl_admin(uid))
        return True
    t = TOLOV.get(uid)
    if not t:
        bot.send_message(uid, "Бу тўлов эскирган. «💰 Тўлов қўшиш» ни қайта босинг.")
        return True
    if d == "ty":
        tolov_saqla(uid)
    elif d.startswith("tk:"):
        kid = int(d[3:])
        with _bdb() as con:
            r = con.execute("SELECT nomi FROM klientlar WHERE id=%s", (kid,)).fetchone()
        if not r:
            bot.send_message(uid, "Клиент топилмади.")
            return True
        t.update(kid=kid, nomi=r[0], qadam="tur")
        tolov_tur_sora(uid)
    elif d.startswith("tt:") and t.get("kid"):
        t["tur"] = d[3:]
        tolov_sana_sora(uid)
    elif d.startswith("ts:") and t.get("tur"):
        t["sana"] = dt.date.fromisoformat(d[3:])
        tolov_summa_sora(uid)
    elif d.startswith("ti:") and t.get("summa"):
        t["izoh"] = ""
        tolov_tasdiq_sora(uid)
    return True


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.from_user.id in TOLOV
                     and m.text and m.text not in MENU_TUGMALAR and not m.text.startswith("/"))
def tolov_matn(m):
    uid, t = m.from_user.id, TOLOV[m.from_user.id]
    q = t.get("qadam")
    if q == "klient":
        tolov_klient_royxati(uid, m.text)
    elif q == "tur":
        tur = next((x for x in TOLOV_TURLARI if x.lower().startswith(m.text.strip().lower()[:3])), None)
        if tur:
            t["tur"] = tur
            tolov_sana_sora(uid)
        else:
            tolov_tur_sora(uid)
    elif q == "sana":
        sana = _sana_oqi(m.text)
        if not sana:
            bot.send_message(uid, "Санани тушунмадим. Масалан: 03.12.26", reply_markup=_bekor_tugma())
        elif sana > dt.date.today():
            bot.send_message(uid, "Келажакдаги сана бўлмайди. Қайта ёзинг:", reply_markup=_bekor_tugma())
        else:
            t["sana"] = sana
            tolov_summa_sora(uid)
    elif q == "summa":
        v = _summa_oqi(m.text)
        if not v:
            bot.send_message(uid, "Суммани тушунмадим. Масалан: 43 000 000 ёки 43 млн", reply_markup=_bekor_tugma())
        else:
            t["summa"] = v
            tolov_izoh_sora(uid)
    elif q == "izoh":
        t["izoh"] = m.text.strip()[:300]
        tolov_tasdiq_sora(uid)
    elif q == "tasdiq":
        bot.send_message(uid, "Юқоридаги «✅ Тасдиқлаш» ёки «❌ Бекор қилиш» тугмасини босинг.")


# ---------------- 👥 Фойдаланувчилар (фақат админ) ва 🌐 Сайтга кириш ----------------
# Админ янги фойдаланувчини телефон рақами ёки Telegram ID билан қўшади (роли: Read ёки Write).
# Телефон билан қўшилса — у ботни очиб «📱 рақамни юбориш» тугмасини босганда ўзи фаоллашади.
FOYD = {}   # админ uid -> {"qadam": "kim"|"rol", "usul": "tel"|"id", "tg":..., "tel":..., "nom":...}
ROL_BELGI = {"admin": "👑", "write": "✍️", "read": "👁"}


def tolov_va_foyd_tozala(uid):
    TOLOV.pop(uid, None)
    FOYD.pop(uid, None)


def xodim_kontakt(m):
    """Одам ЎЗ рақамини юборди. Админ рақами ёки кутилаётган таклиф бўлса — фаоллаштиради. True — шу ерда ҳал бўлди."""
    if not fy:
        return False
    uid = m.from_user.id
    ism = " ".join(x for x in [m.from_user.first_name, m.from_user.last_name] if x) or None
    try:
        with _bdb() as con:
            u, holat = fy.kontakt(con, uid, m.contact.phone_number, ism, m.from_user.username,
                                  fy.admin_tellar(baza_cfg()))
    except Exception:
        LOG.error("Ходим контакти хато: %s", traceback.format_exc())
        return False
    if not u:
        return False
    rollar(yangila=True)
    r = fy.ROL_NOMI.get(u["rol"], u["rol"])
    if holat == "admin":
        bot.send_message(uid, "👑 Рақамингиз тасдиқланди — сиз админсиз.\n\n"
                              "«👥 Фойдаланувчилар» — ходим қўшиш/ўчириш, «🌐 Сайтга кириш» — сайтга паролсиз кириш.",
                         reply_markup=kl_admin(uid))
    elif holat == "faollashdi":
        bot.send_message(uid, f"✅ Сизга {r} ҳуқуқи берилди.\n«🌐 Сайтга кириш» тугмаси орқали сайтга кирасиз.",
                         reply_markup=kl_admin(uid))
        for a in bosh_adminlar():
            if a != uid:
                try:
                    bot.send_message(a, f"✅ {fy.nomi(u)} ({fy.tel_chiroy(u['telefon'])}) ботга кирди — {r} фаол.")
                except Exception:
                    pass
    else:
        bot.send_message(uid, f"Сиз аллақачон рўйхатдасиз: {r}.", reply_markup=kl_admin(uid))
    return True


@bot.message_handler(func=lambda m: xodim(m.from_user.id) and m.text == A_SAYT)
def sayt_havola(m):
    uid = m.from_user.id
    try:
        with _bdb() as con:
            u = fy.faol_tg(con, uid)
            token = fy.token_yarat(con, u["id"])
            fy.jurnal(con, u["id"], "Кириш ҳаволаси олинди", "бот")
            con.commit()
    except Exception as e:
        LOG.error("Кириш ҳаволаси хато: %s", traceback.format_exc())
        bot.send_message(uid, f"⚠️ Ҳавола яратиб бўлмади: {str(e)[:120]}")
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🌐 Сайтга кириш", url=f"{sayt_url()}/kirish/{token}"))
    bot.send_message(uid, f"Бир марталик ҳавола — {fy.TOKEN_DAQIQA} дақиқа амал қилади, бир марта ишлайди.\n"
                          f"Ҳеч кимга юборманг.", reply_markup=kb)


def foyd_royxat(uid):
    with _bdb() as con:
        us = fy.royxat(con)
    qator = []
    kb = types.InlineKeyboardMarkup()
    for u in us:
        belgi = "⏳" if u["holat"] == "kutilmoqda" else ROL_BELGI.get(u["rol"], "")
        tel = fy.tel_chiroy(u["telefon"])
        qator.append(f"{belgi} {fy.nomi(u)}" + (f" — {tel}" if tel and tel != fy.nomi(u) else "")
                     + (f" (кутилмоқда, {fy.ROL_NOMI[u['rol']]})" if u["holat"] == "kutilmoqda" else ""))
        if u["rol"] != "admin":
            kb.add(types.InlineKeyboardButton(f"{belgi} {fy.nomi(u)}", callback_data=f"fu:{u['id']}"))
    kb.row(types.InlineKeyboardButton("➕ Телефон билан", callback_data="fq:t"),
           types.InlineKeyboardButton("➕ Telegram ID билан", callback_data="fq:i"))
    bot.send_message(uid, f"👥 Фойдаланувчилар: {len(us)} та\n"
                          f"👑 Admin · ✍️ Write · 👁 Read · ⏳ ботга ҳали кирмаган\n\n" + "\n".join(qator) +
                     "\n\nЎзгартириш ёки ўчириш учун номини босинг:", reply_markup=kb)


@bot.message_handler(func=lambda m: bosh_admin(m.from_user.id) and m.text == A_FOYD)
def foyd_menyu(m):
    tolov_va_foyd_tozala(m.from_user.id)
    try:
        foyd_royxat(m.from_user.id)
    except Exception as e:
        LOG.error("Фойдаланувчилар хато: %s", traceback.format_exc())
        bot.send_message(m.chat.id, f"⚠️ Хато: {str(e)[:150]}")


def _foyd_bekor(kb=None):
    kb = kb or types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❌ Бекор қилиш", callback_data="fx"))
    return kb


def foyd_kim_qabul(uid, matn=None, kontakt=None):
    """Админ телефон / ID ёзди ёки контакт юборди → рол сўраймиз."""
    f = FOYD.get(uid) or {}
    tg = tel = nom = None
    if kontakt is not None:
        tel = fy.tel_norm(kontakt.phone_number)
        tg = kontakt.user_id
        nom = " ".join(x for x in [kontakt.first_name, kontakt.last_name] if x) or None
    elif f.get("usul") == "id":
        r = "".join(ch for ch in (matn or "") if ch.isdigit())
        if not (5 <= len(r) <= 12) or r != (matn or "").strip():
            bot.send_message(uid, "Telegram ID фақат рақамлардан иборат бўлади, масалан: 424197800\n"
                                  "(Ходим ботга /id деб ёзса, ID'сини кўради.)", reply_markup=_foyd_bekor())
            return
        tg = int(r)
    else:
        tel = fy.tel_norm(matn)
        if not tel or len(tel) < 12:
            bot.send_message(uid, "Рақамни тушунмадим. Масалан: 90 123 45 67 ёки +998 90 123 45 67",
                             reply_markup=_foyd_bekor())
            return
    if not tg and tel:  # бу рақам аввал ботга клиент сифатида юборилган бўлса — ID маълум
        for cid, v in B["klientlar"].items():
            if fy.tel_norm(v.get("tel")) == tel:
                tg, nom = int(cid), nom or v.get("ism")
                break
    FOYD[uid] = {"qadam": "rol", "tg": tg, "tel": tel, "nom": nom}
    kim = " · ".join(x for x in [nom, fy.tel_chiroy(tel) if tel else None, f"ID {tg}" if tg else None] if x)
    izoh = ("У ботга кирганда дарров ишлайди." if tg else
            "У ботни очиб «📱 Телефон рақамни юбориш» тугмасини босганда фаоллашади.")
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("👁 Read (стандарт)", callback_data="fn:read"),
           types.InlineKeyboardButton("✍️ Write", callback_data="fn:write"))
    bot.send_message(uid, f"➕ Янги фойдаланувчи: {kim}\n{izoh}\n\nҚайси ҳуқуқ билан қўшилсин?\n"
                          f"👁 Read — кўриш ва Excel'га экспорт\n"
                          f"✍️ Write — + клиентлар, савдо ва тўловлар, Excel юклаш",
                     reply_markup=_foyd_bekor(kb))


def foyd_qosh(uid, r):
    f = FOYD.pop(uid, None)
    if not f or f.get("qadam") != "rol":
        bot.send_message(uid, "Бу сўров эскирган. «👥 Фойдаланувчилар» ни қайта босинг.")
        return
    kim = fy_id(uid)
    try:
        with _bdb() as con:
            if f.get("tg"):
                u = fy.qoshish_id(con, f["tg"], r, kim)
                if f.get("tel") or f.get("nom"):
                    con.execute("UPDATE foydalanuvchilar SET telefon=coalesce(%s, telefon), ism=coalesce(%s, ism) "
                                "WHERE id=%s", (f.get("tel"), f.get("nom"), u["id"]))
                    con.commit()
                    u = fy.olish(con, u["id"])
            else:
                u = fy.qoshish_tel(con, f["tel"], r, kim)
    except fy.Xato as e:
        bot.send_message(uid, f"⚠️ {e}")
        return
    except Exception as e:
        LOG.error("Фойдаланувчи қўшиш хато: %s", traceback.format_exc())
        bot.send_message(uid, f"⚠️ Қўшиб бўлмади: {str(e)[:150]}")
        return
    rollar(yangila=True)
    LOG.info("FOYD %s: qoshdi %s %s", uid, fy.nomi(u), r)
    xabar = f"✅ Қўшилди: {fy.nomi(u)} — {fy.ROL_NOMI[r]}."
    if u["holat"] == "kutilmoqda":
        xabar += ("\n⏳ Энди у @" + (bot.get_me().username or "ботимиз") + " ни очиб, «📱 Телефон рақамни юбориш» "
                  "тугмасини боссин — ўзи фаоллашади ва сизга хабар келади.")
    else:
        try:
            bot.send_message(u["telegram_id"], f"✅ Сизга Куй оптом базасига {fy.ROL_NOMI[r]} ҳуқуқи берилди.\n"
                                               f"«🌐 Сайтга кириш» тугмаси орқали сайтга кирасиз.",
                             reply_markup=kl_admin(u["telegram_id"]))
            xabar += "\nУнга хабар юборилди."
        except Exception:
            xabar += "\nУ ботни ҳали очмаган — ботга кириб /start боссин, менюси чиқади."
    bot.send_message(uid, xabar, reply_markup=kl_admin(uid))


def foyd_karta(uid, fid):
    with _bdb() as con:
        u = fy.olish(con, fid)
    if not u or u["holat"] == "ochirilgan":
        bot.send_message(uid, "Бу фойдаланувчи топилмади (ўчирилган).")
        return
    kb = types.InlineKeyboardMarkup()
    if u["rol"] != "admin":
        kb.add(types.InlineKeyboardButton("✍️ Write бериш" if u["rol"] == "read" else "👁 Read қилиш (Write'ни олиш)",
                                          callback_data=f"fr:{fid}"))
        kb.add(types.InlineKeyboardButton("❌ Ўчириш", callback_data=f"fo:{fid}"))
    kb.add(types.InlineKeyboardButton("⬅️ Рўйхат", callback_data="fl"))
    sat = [f"{ROL_BELGI.get(u['rol'], '')} {fy.nomi(u)}", f"Ҳуқуқ: {fy.ROL_NOMI[u['rol']]}"
           + (" (кутилмоқда — ботга ҳали кирмаган)" if u["holat"] == "kutilmoqda" else "")]
    if u["telefon"]:
        sat.append(f"Телефон: {fy.tel_chiroy(u['telefon'])}")
    if u["telegram_id"]:
        sat.append(f"Telegram ID: {u['telegram_id']}" + (f" (@{u['username']})" if u.get("username") else ""))
    sat.append(f"Қўшилган: {u['qoshilgan']:%d.%m.%Y}")
    sat.append(f"Сайтга охирги кириш: {u['oxirgi_kirish']:%d.%m.%Y %H:%M}" if u["oxirgi_kirish"] else "Сайтга ҳали кирмаган")
    bot.send_message(uid, "\n".join(sat), reply_markup=kb)


def foyd_callback(c):
    """«f…» тугмалари (фойдаланувчилар). True — шу ерда ҳал бўлди."""
    uid, d = c.from_user.id, c.data
    if d not in ("fx", "fl") and not d.startswith(("fu:", "fr:", "fo:", "fy:", "fq:", "fn:")):
        return False
    if not bosh_admin(uid):
        bot.send_message(uid, "Бу фақат админ учун.")
        return True
    try:
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
    except Exception:
        pass
    try:
        if d == "fx":
            FOYD.pop(uid, None)
            bot.send_message(uid, "Бекор қилинди.", reply_markup=kl_admin(uid))
        elif d == "fl":
            foyd_royxat(uid)
        elif d.startswith("fq:"):
            usul = "id" if d == "fq:i" else "tel"
            TOLOV.pop(uid, None)
            FOYD[uid] = {"qadam": "kim", "usul": usul}
            bot.send_message(uid, ("📱 Янги фойдаланувчининг телефон рақамини ёзинг (масалан: 90 123 45 67)\n"
                                   "ёки 📎 → Контакт орқали унинг контактини юборинг." if usul == "tel" else
                                   "🆔 Telegram ID'ни ёзинг (масалан: 424197800).\nХодим ботга /id деб ёзса, ID'сини кўради."),
                             reply_markup=_foyd_bekor())
        elif d.startswith("fn:"):
            foyd_qosh(uid, "write" if d == "fn:write" else "read")
        elif d.startswith("fu:"):
            foyd_karta(uid, int(d[3:]))
        elif d.startswith("fo:"):
            fid = int(d[3:])
            with _bdb() as con:
                u = fy.olish(con, fid)
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("✅ Ҳа, ўчир", callback_data=f"fy:{fid}"),
                   types.InlineKeyboardButton("❌ Йўқ", callback_data="fl"))
            bot.send_message(uid, f"«{fy.nomi(u)}» ўчирилсинми? Сайтдан ҳам дарров чиқиб кетади.", reply_markup=kb)
        elif d.startswith("fy:"):
            with _bdb() as con:
                u = fy.ochirish(con, int(d[3:]), fy_id(uid))
            rollar(yangila=True)
            LOG.info("FOYD %s: ochirdi %s", uid, fy.nomi(u))
            if u["telegram_id"]:
                try:
                    bot.send_message(u["telegram_id"], "Сизнинг Куй оптом базасидаги рухсатингиз бекор қилинди.",
                                     reply_markup=types.ReplyKeyboardRemove())
                except Exception:
                    pass
            bot.send_message(uid, f"🗑 «{fy.nomi(u)}» ўчирилди.")
            foyd_royxat(uid)
        elif d.startswith("fr:"):
            with _bdb() as con:
                u = fy.rol_almashtir(con, int(d[3:]), fy_id(uid))
            rollar(yangila=True)
            LOG.info("FOYD %s: rol %s -> %s", uid, fy.nomi(u), u["rol"])
            if u["telegram_id"] and u["holat"] == "faol":
                try:
                    bot.send_message(u["telegram_id"], f"🔄 Ҳуқуқингиз ўзгарди: {fy.ROL_NOMI[u['rol']]}.",
                                     reply_markup=kl_admin(u["telegram_id"]))
                except Exception:
                    pass
            bot.send_message(uid, f"✅ «{fy.nomi(u)}» — энди {fy.ROL_NOMI[u['rol']]}.")
            foyd_karta(uid, u["id"])
    except fy.Xato as e:
        bot.send_message(uid, f"⚠️ {e}")
    except Exception as e:
        LOG.error("Фойдаланувчилар тугмаси хато: %s", traceback.format_exc())
        bot.send_message(uid, f"⚠️ Хато: {str(e)[:150]}")
    return True


@bot.message_handler(func=lambda m: bosh_admin(m.from_user.id) and m.from_user.id in FOYD
                     and m.text and m.text not in MENU_TUGMALAR and not m.text.startswith("/"))
def foyd_matn(m):
    uid = m.from_user.id
    if FOYD[uid].get("qadam") == "kim":
        foyd_kim_qabul(uid, matn=m.text.strip())
    else:
        bot.send_message(uid, "Юқоридаги тугмалардан бирини босинг (Read / Write / Бекор).")


@bot.message_handler(content_types=["text"])
def matn(m):
    uid = m.from_user.id
    sanalar = hisob.sanalarni_top(m.text)
    if not xodim(uid):
        k = B["klientlar"].get(str(uid), {}).get("klient")
        if k and uid in IZOH_REJIM:
            IZOH_REJIM.discard(uid)
            izoh_qabul(m, k)
        elif k and sanalar and faqat_sana(m.text):
            yubor_xavfsiz(uid, k, *sanalar)
        elif k:
            izoh_qabul(m, k)
        elif B["klientlar"].get(str(uid), {}).get("bosqich") == "ism":
            ism_qabul(m)
        elif B["klientlar"].get(str(uid), {}).get("bosqich") == "kutish":
            bot.send_message(uid, "⏳ Сўровингиз админ тасдиқлашини кутяпти. Тасдиқлангач хабар келади.")
        elif B["klientlar"].get(str(uid), {}).get("bosqich") == "rad":
            qayta_sorov(uid)
        else:
            bot.send_message(uid, "Телефон рақамингизни юборинг 👇", reply_markup=kl_tel())
        return
    if m.text in MENU_TUGMALAR:  # ҳуқуқи етмайдиган меню тугмаси
        bot.send_message(uid, "Бу тугма учун сизда ҳуқуқ йўқ.", reply_markup=kl_admin(uid))
        return
    import re
    nom_matn = re.sub(r"\d{1,2}[./,-]\d{1,2}[./,-]\d{2,4}", " ", m.text)
    nom_matn = re.sub(r"\s+[-–—]\s*|\s*[-–—]\s+", " ", nom_matn).strip(" -–—")
    dan, gacha = sanalar or (None, None)
    t = hisob.topish(rows(), nom_matn) if nom_matn else []
    r = m.reply_to_message if admin(uid) else None
    if r and str(r.message_id) in B.get("izoh", {}):  # клиент изоҳига жавоб
        cid = B["izoh"][str(r.message_id)]
        try:
            bot.send_message(cid, f"💬 Жавоб:\n{m.text}", reply_markup=kl_klient())
            bot.send_message(uid, "✅ Жавобингиз клиентга юборилди.")
        except Exception as e:
            bot.send_message(uid, f"Клиентга юбориб бўлмади: {e}")
        return
    if r and str(r.message_id) in B["kutish"]:  # янги клиентни улаш
        cid = B["kutish"][str(r.message_id)]
        if len(t) == 1:
            boglash(cid, t[0], uid)
            with lock:
                B["kutish"].pop(str(r.message_id), None)
                baza_yoz(B)
        elif t:
            bot.send_message(uid, "Қайси бири?", reply_markup=tanlov_tugmalari(t, f"b{cid}"))
        else:
            bot.send_message(uid, "Excel'да бундай клиент йўқ. Номини текшириб, яна жавоб қилинг.")
        return
    if not nom_matn:
        bot.send_message(uid, "Клиент номини ҳам ёзинг, масалан: Abbos 01.10.26 - 28.11.26")
    elif len(t) == 1:
        yubor_xavfsiz(uid, t[0], dan, gacha)
    elif t:
        with lock:
            B.setdefault("admin_davr", {})[str(uid)] = [f"{dan}" if dan else "", f"{gacha}" if gacha else ""]
        bot.send_message(uid, "Қайси бири?", reply_markup=tanlov_tugmalari(t, "k"))
    else:
        bot.send_message(uid, "Бундай клиент топилмади.", reply_markup=kl_admin(uid))


# ---------------- автоматик юбориш ----------------
TUGMA_VERSIYA = 2  # тугмалар ўзгарса, рақамни оширинг — клиентларга янги тугмалар ўзи боради


def yangila_tugmalar():
    """Уланган клиентларга янги тугмаларни бир марта юборади."""
    if B.get("admin_tugma", 1) < 2:
        for a in boshqaruvchilar():
            try:
                bot.send_message(a, "🔄 Бот янгиланди: «⏳ Сўровлар» ва «🗑 Клиентни чиқариш» тугмалари қўшилди.",
                                 reply_markup=kl_admin(a))
            except Exception:
                pass
        with lock:
            B["admin_tugma"] = 2
            baza_yoz(B)
    if B.get("admin_tugma", 1) < 3:
        adminlarga("🔄 Бот янгиланди: «Ҳаммага / Қарздорларга юбориш» энди аввал ҳисобларни СИЗГА юборади. "
                   "Текширгач, «✅ Қолганларини клиентларга юбориш» тугмасини босасиз.", reply_markup="MENU")
        with lock:
            B["admin_tugma"] = 3
            baza_yoz(B)
    if B.get("admin_tugma", 1) < 4:
        adminlarga("🔄 Бот янгиланди: «🔎 Клиент қарзи» тугмаси қўшилди — алоҳида клиентнинг қарзи ва ҳисобини олиш учун.\n"
                   "Гуруҳга юбориш ҳам энди секинроқ (Telegram чеклови), хато бўлганларини «🔁 қайта юбориш» мумкин.",
                   reply_markup="MENU")
        with lock:
            B["admin_tugma"] = 4
            baza_yoz(B)
    if B.get("admin_tugma", 1) < 5:
        adminlarga("🔄 Бот янгиланди: «💰 Тўлов қўшиш» тугмаси қўшилди — клиент тўловини шу ердан ёзиш мумкин "
                   "(клиент → тўлов тури → сана → сумма → изоҳ → тасдиқлаш).", reply_markup="MENU")
        with lock:
            B["admin_tugma"] = 5
            baza_yoz(B)
    if B.get("admin_tugma", 1) < 6:
        # Ҳуқуқлар энди базада. Эски (парол билан бўлган) админларга — рақамини юборсин
        for a in B.get("adminlar", []):
            if xodim(a):
                continue
            try:
                bot.send_message(a, "🔐 Бот янгиланди: энди админлик ва ходимлар рўйхати телефон рақам орқали.\n"
                                    "Админ бўлсангиз, пастдаги тугма орқали рақамингизни юборинг.", reply_markup=kl_tel())
            except Exception:
                pass
        adminlarga("🔄 Бот янгиланди: «🌐 Сайтга кириш» тугмаси — сайтга паролсиз кириш.", reply_markup="MENU")
        with lock:
            B["admin_tugma"] = 6
            baza_yoz(B)
    if B.get("tugma_versiya", 1) >= TUGMA_VERSIYA:
        return
    soni = 0
    for cid, v in list(B["klientlar"].items()):
        if not v.get("klient"):
            continue
        try:
            bot.send_message(int(cid), "🔄 Бот янгиланди. Энди:\n"
                             "📄 Охирги 10 кун — 10 кунлик ҳисоб\n"
                             "📅 Шу ой — ой бошидан\n"
                             "🗓 Санани танлаш — масалан 01.10.26 - 28.11.26\n"
                             "✍️ Изоҳ ёзиш — саволингиз ёки изоҳингизни юборинг",
                             reply_markup=kl_klient())
            soni += 1
            time.sleep(0.3)
        except Exception as e:
            print("Тугма юборилмади:", cid, e)
    with lock:
        B["tugma_versiya"] = TUGMA_VERSIYA
        baza_yoz(B)
    print("Янги тугмалар юборилди:", soni, "клиентга")


BOT_NOMI = "SIFAT MEAT qo'y optom"  # Telegram'да кўринадиган ном


def nom_qoy():
    """Бот номини BOT_NOMI га ўзгартиради (фақат ўзгарган бўлса)."""
    if B.get("bot_nomi") == BOT_NOMI:
        return
    try:
        if hasattr(bot, "set_my_name"):
            bot.set_my_name(BOT_NOMI)
        else:
            telebot.apihelper._make_request(TOKEN, "setMyName", params={"name": BOT_NOMI}, method="post")
        with lock:
            B["bot_nomi"] = BOT_NOMI
            baza_yoz(B)
        print("Бот номи ўзгарди:", BOT_NOMI)
    except Exception as e:
        print("Бот номини ўзгартириб бўлмади:", e)


LOGO = os.path.join(PAPKA, "logo.jpg")


def logo_qoy():
    """kuy_bot\\logo.jpg ни бот расми қилиб қўяди (файл ўзгарган бўлса)."""
    if not os.path.exists(LOGO):
        return
    belgi = str(os.path.getmtime(LOGO))
    if B.get("logo") == belgi:
        return
    try:
        import requests
        with open(LOGO, "rb") as fl:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/setMyProfilePhoto",
                              data={"photo": json.dumps({"type": "static", "photo": "attach://logo"})},
                              files={"logo": ("logo.jpg", fl, "image/jpeg")}, timeout=60)
        javob = r.json()
        if javob.get("ok"):
            with lock:
                B["logo"] = belgi
                baza_yoz(B)
            print("Бот расми (логотип) ўрнатилди.")
        else:
            print("Логотипни қўйиб бўлмади:", javob)
    except Exception as e:
        print("Логотипни қўйиб бўлмади:", e)


# Telegram'га сўров «осилиб» қолса (интернет узилиб-уланганда бўлади), бот жим бўлиб қолади.
# Шунинг учун: битта getUpdates 2 дақиқадан ортиқ жавобсиз турса — бот ўзини қайта ишга туширади.
_POLL = {"boshlandi": None}
_asl_get_updates = bot.get_updates


def _kuzatilgan_get_updates(*a, **kw):
    _POLL["boshlandi"] = time.time()
    try:
        return _asl_get_updates(*a, **kw)
    finally:
        _POLL["boshlandi"] = None


bot.get_updates = _kuzatilgan_get_updates


def polling_kuzat():
    while True:
        time.sleep(15)
        b = _POLL["boshlandi"]
        if b and time.time() - b > 120:
            LOG.error("Telegram'дан %d сония жавоб йўқ — бот қайта ишга тушади", int(time.time() - b))
            os._exit(3)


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


# ---------------- Saytdan yuborish navbati ----------------
# Saytdagi «📤 Клиентга юбориш» / «👥 NASIYA гуруҳига» tugmalari yuborish_navbati jadvaliga yozadi,
# bot har 4 soniyada tekshirib, o'zining odatdagi funksiyalari bilan yuboradi va natijani qaytaradi.
def navbat_bajar(nom, qayerga, dan, gacha):
    hisob._bkesh["rows"] = None          # saytda hozirgina kiritilgan yozuvlar ham ko'rinsin
    if qayerga == "nasiya":
        if not B.get("nasiya_guruh"):
            raise RuntimeError("NASIYA гуруҳи ботга уланмаган")
        if nom.lower() in arxivdagilar():
            raise RuntimeError("клиент архивда — гуруҳга ташланмайди")
        hisob_yubor(B["nasiya_guruh"], nom, dan, gacha, pdf_ham=False)
        return "NASIYA гуруҳига ташланди"
    cidlar = [int(x) for x, v in B["klientlar"].items()
              if (v.get("klient") or "").strip().lower() == nom.strip().lower() and not v.get("bosqich")]
    if not cidlar:
        raise RuntimeError("клиент Telegram ботга уланмаган")
    ok, oxirgi = 0, None
    for x in cidlar:
        try:
            hisob_yubor(x, nom, dan, gacha)
            ok += 1
        except Exception as e:
            oxirgi = e
            LOG.error("Saytdan yuborish (%s -> %s): %s", nom, x, traceback.format_exc())
    if not ok:
        raise oxirgi
    return "клиентга юборилди" + (f" ({ok} та)" if ok > 1 else "")


def navbat_kuzat():
    while True:
        time.sleep(4)
        try:
            con = _bdb()
        except Exception:
            continue
        try:
            con.execute("UPDATE yuborish_navbati SET holat='xato', xabar='эскирди (бот ўша пайтда ишламаган)', "
                        "tugadi=now() WHERE holat='kutilmoqda' AND vaqt < now() - interval '15 minutes'")
            ishlar = con.execute("SELECT id, klient_nomi, qayerga, dan, gacha FROM yuborish_navbati "
                                 "WHERE holat='kutilmoqda' ORDER BY id LIMIT 5 FOR UPDATE SKIP LOCKED").fetchall()
            for nid, nom, qayerga, dan, gacha in ishlar:
                try:
                    xabar, holat = navbat_bajar(nom, qayerga, dan, gacha), "yuborildi"
                except Exception as e:
                    xabar, holat = (xato_sababi(e) if not isinstance(e, RuntimeError) else str(e)), "xato"
                LOG.info("SAYTDAN %s -> %s: %s (%s)", nom, qayerga, holat, xabar)
                con.execute("UPDATE yuborish_navbati SET holat=%s, xabar=%s, tugadi=now() WHERE id=%s",
                            (holat, xabar[:200], nid))
                con.commit()
            con.commit()
        except Exception:
            LOG.error("Yuborish navbati: %s", traceback.format_exc())
            try:
                con.rollback()
            except Exception:
                pass
        finally:
            con.close()


def kod_kuzat():
    """bot.py ёки hisob.py янгиланса — ботни ёпади, 2_ishga_tushir.bat уни янги код билан қайта ёқади."""
    fayllar = [os.path.join(PAPKA, x) for x in ("bot.py", "hisob.py")]
    eski = [os.path.getmtime(x) for x in fayllar]
    while True:
        time.sleep(5)
        try:
            if [os.path.getmtime(x) for x in fayllar] != eski:
                LOG.info("Код янгиланди — бот қайта ишга тушади")
                os._exit(3)
        except OSError:
            pass


def avto_loop():
    while True:
        try:
            hozir = dt.datetime.now()
            bugun = hozir.strftime("%Y-%m-%d")
            if AVTO and hozir.strftime("%H:%M") >= AVTO and B.get("oxirgi_avto") != bugun:
                with lock:
                    B["oxirgi_avto"] = bugun
                    baza_yoz(B)
                tekshiruv(AVTO_KIMGA != "hamma")  # аввал админга, тасдиқлагач клиентларга
        except Exception:
            traceback.print_exc()
        time.sleep(30)


if __name__ == "__main__":
    if not os.path.exists(EXCEL):
        print("❗ Excel файл топилмади:", EXCEL, "\nconfig.ini даги EXCEL_FAYL ни текширинг.")
    else:
        print("Excel:", EXCEL, "— клиентлар сони:", len(hisob.klientlar(rows())))
    if AVTO:
        threading.Thread(target=avto_loop, daemon=True).start()
        print("Автоматик юбориш ҳар куни", AVTO)
    nom_qoy()
    logo_qoy()
    try:  # фойдаланувчилар жадваллари (сайт ҳали ишга тушмаган бўлса ҳам)
        if fy:
            with _bdb() as _con:
                fy.tayyorla(_con)
            print("Фойдаланувчилар:", len(rollar(yangila=True)), "та фаол")
    except Exception:
        LOG.error("Фойдаланувчилар жадвали: %s", traceback.format_exc())
    yangila_tugmalar()
    quickedit_ochir()
    threading.Thread(target=kod_kuzat, daemon=True).start()
    threading.Thread(target=polling_kuzat, daemon=True).start()
    threading.Thread(target=navbat_kuzat, daemon=True).start()
    print("Бот ишга тушди. Тўхтатиш учун ойнани ёпинг.")
    LOG.info("BOT ISHGA TUSHDI (pid %s)", os.getpid())
    bot.infinity_polling(skip_pending=False, timeout=40, long_polling_timeout=30)
