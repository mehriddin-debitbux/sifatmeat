# -*- coding: utf-8 -*-
"""Куй оптом — клиентларга ҳисобини (расм + PDF) юборадиган Telegram бот."""
import os, json, time, threading, tempfile, configparser, datetime as dt, traceback
import telebot
from telebot import types
import hisob

PAPKA = os.path.dirname(os.path.abspath(__file__))
cfg = configparser.ConfigParser()
cfg.read(os.path.join(PAPKA, "config.ini"), encoding="utf-8")
TOKEN = cfg.get("bot", "TOKEN").strip()
PAROL = cfg.get("bot", "ADMIN_PAROL").strip()
EXCEL = cfg.get("bot", "EXCEL_FAYL").strip()
AVTO = cfg.get("bot", "AVTO_VAQT", fallback="").strip()
AVTO_KIMGA = cfg.get("bot", "AVTO_KIMGA", fallback="qarzdorlar").strip().lower()

BAZA = os.path.join(PAPKA, "baza.json")
lock = threading.RLock()
bot = telebot.TeleBot(TOKEN, parse_mode=None)

BTN_SHU = "📄 Шу ой ҳисобим"
BTN_OTGAN = "📅 Ўтган ой"
A_HAMMA = "📤 Ҳаммага юбориш"
A_QARZ = "📤 Қарздорларга юбориш"
A_ULANGAN = "👥 Уланган клиентлар"
A_YORDAM = "❓ Ёрдам"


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


def admin(uid):
    return uid in B["adminlar"]


def rows():
    with lock:
        return hisob.oqi(EXCEL)


# ---------------- клавиатуралар ----------------
def kl_klient():
    k = types.ReplyKeyboardMarkup(resize_keyboard=True)
    k.row(BTN_SHU, BTN_OTGAN)
    return k


def kl_admin():
    k = types.ReplyKeyboardMarkup(resize_keyboard=True)
    k.row(A_HAMMA, A_QARZ)
    k.row(A_ULANGAN, A_YORDAM)
    return k


def kl_tel():
    k = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    k.add(types.KeyboardButton("📱 Телефон рақамни юбориш", request_contact=True))
    return k


# ---------------- ҳисоб юбориш ----------------
def oy_boshi(otgan=False):
    b = dt.date.today().replace(day=1)
    if otgan:
        b = (b - dt.timedelta(days=1)).replace(day=1)
    return b


def hisob_yubor(chat_id, klient, otgan=False, izoh=""):
    h = hisob.hisob(rows(), klient, oy_boshi(otgan))
    papka = tempfile.mkdtemp(prefix="kuybot_")
    nom = "".join(c for c in klient if c.isalnum() or c in " -_").strip() or "klient"
    oy = f"{h['oy_boshi']:%Y-%m}"
    png = hisob.rasm(h, os.path.join(papka, f"{nom} {oy}.png"))
    pdf = hisob.pdf(h, os.path.join(papka, f"{nom} {oy}.pdf"))
    caption = (f"{izoh}{h['klient']}\nҲозирги қарзи: {hisob.f(h['qarz']) or '0'} сўм\n"
               f"({hisob.OYLAR[h['oy_boshi'].month]} {h['oy_boshi'].year}, "
               f"{dt.date.today():%d.%m.%Y} ҳолатига)")
    from PIL import Image
    with Image.open(png) as im:
        katta = im.height > 9000 or im.height / im.width > 19
    with open(png, "rb") as fl:
        if katta:
            bot.send_document(chat_id, fl, caption=caption)
        else:
            bot.send_photo(chat_id, fl, caption=caption)
    with open(pdf, "rb") as fl:
        bot.send_document(chat_id, fl)
    for x in (png, pdf):
        try:
            os.remove(x)
        except OSError:
            pass
    return h


def tarqat(faqat_qarzdor, kimdan=None):
    with lock:
        ulanganlar = dict(B["klientlar"])
    rs = rows()
    ok = xato = otkaz = 0
    xatolar = []
    for cid, m in ulanganlar.items():
        k = m.get("klient")
        if not k:
            continue
        if faqat_qarzdor:
            q = sum(r["summa"] - r["tolangan"] for r in rs if r["klient"].lower() == k.lower())
            if q <= 0:
                otkaz += 1
                continue
        try:
            hisob_yubor(int(cid), k)
            ok += 1
        except Exception as e:
            xato += 1
            xatolar.append(f"{k}: {str(e)[:60]}")
        time.sleep(0.6)
    matn = f"Тайёр ✅\nЮборилди: {ok}\nХато: {xato}"
    if faqat_qarzdor:
        matn += f"\nҚарзи йўқлиги учун ўтказилди: {otkaz}"
    if xatolar:
        matn += "\n\n" + "\n".join(xatolar[:20])
    for a in ([kimdan] if kimdan else B["adminlar"]):
        try:
            bot.send_message(a, matn)
        except Exception:
            pass


def boglash(cid, klient, admin_id=None):
    with lock:
        m = B["klientlar"].get(str(cid), {})
        m["klient"] = klient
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


# ---------------- буйруқлар ----------------
@bot.message_handler(commands=["start"])
def start(m):
    uid = m.from_user.id
    if admin(uid):
        bot.send_message(uid, "Админ менюси. Клиент номини ёзсангиз, унинг ҳисобини ўзингизга юбораман.",
                         reply_markup=kl_admin())
        return
    k = B["klientlar"].get(str(uid), {}).get("klient")
    if k:
        bot.send_message(uid, f"Ассалому алайкум! Сиз «{k}» ҳисобига уланган.",
                         reply_markup=kl_klient())
    else:
        bot.send_message(uid, "Ассалому алайкум! Ҳисобингизни кўриш учун телефон рақамингизни юборинг.",
                         reply_markup=kl_tel())


@bot.message_handler(commands=["admin"])
def admin_kirish(m):
    q = m.text.split(maxsplit=1)
    if len(q) == 2 and q[1].strip() == PAROL:
        with lock:
            if m.from_user.id not in B["adminlar"]:
                B["adminlar"].append(m.from_user.id)
                baza_yoz(B)
        bot.send_message(m.chat.id, "✅ Сиз админсиз.", reply_markup=kl_admin())
    else:
        bot.send_message(m.chat.id, "Парол нотўғри.")


@bot.message_handler(content_types=["contact"])
def kontakt(m):
    uid = m.from_user.id
    c = m.contact
    if c.user_id and c.user_id != uid:
        bot.send_message(uid, "Илтимос, ўзингизнинг рақамингизни тугма орқали юборинг.", reply_markup=kl_tel())
        return
    ism = " ".join(x for x in [m.from_user.first_name, m.from_user.last_name] if x)
    user = f"@{m.from_user.username}" if m.from_user.username else ""
    with lock:
        info = B["klientlar"].get(str(uid), {})
        info.update(ism=ism, tel=c.phone_number, user=user)
        B["klientlar"][str(uid)] = info
        baza_yoz(B)
    if info.get("klient"):
        bot.send_message(uid, "Сиз аллақачон уланган.", reply_markup=kl_klient())
        return
    bot.send_message(uid, "Раҳмат! Админ тасдиқлагандан кейин ҳисобингиз келади.",
                     reply_markup=types.ReplyKeyboardRemove())
    for a in B["adminlar"]:
        try:
            x = bot.send_message(a, f"🆕 Янги клиент:\n{ism} {user}\n📱 {c.phone_number}\nID: {uid}\n\n"
                                    f"👉 Шу хабарга ЖАВОБ (reply) қилиб, Excel'даги номини ёзинг.")
            with lock:
                B["kutish"][str(x.message_id)] = uid
                baza_yoz(B)
        except Exception:
            pass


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
    for c in cidlar:
        hisob_yubor(int(c), t[0])
    bot.send_message(m.chat.id, f"✅ «{t[0]}» га юборилди.")


# ---------------- тугмалар ----------------
@bot.message_handler(func=lambda m: m.text in (BTN_SHU, BTN_OTGAN))
def klient_tugma(m):
    k = B["klientlar"].get(str(m.from_user.id), {}).get("klient")
    if not k:
        bot.send_message(m.chat.id, "Сиз ҳали тасдиқланмагансиз. Телефон рақамингизни юборинг.",
                         reply_markup=kl_tel())
        return
    bot.send_chat_action(m.chat.id, "upload_photo")
    try:
        hisob_yubor(m.chat.id, k, otgan=(m.text == BTN_OTGAN))
    except Exception:
        traceback.print_exc()
        bot.send_message(m.chat.id, "Ҳозир ҳисобни олиб бўлмади, бироздан кейин уриниб кўринг.")


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text in (A_HAMMA, A_QARZ))
def tarqat_sorov(m):
    qarz = m.text == A_QARZ
    soni = sum(1 for v in B["klientlar"].values() if v.get("klient"))
    k = types.InlineKeyboardMarkup()
    k.add(types.InlineKeyboardButton("✅ Ҳа, юбор", callback_data="t:q" if qarz else "t:h"),
          types.InlineKeyboardButton("❌ Йўқ", callback_data="t:x"))
    bot.send_message(m.chat.id, f"{'Қарздор' if qarz else 'Ҳамма'} уланган клиентларга "
                                f"(жами уланган: {soni}) шу ой ҳисобини юборайми?", reply_markup=k)


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text == A_ULANGAN)
def ulanganlar(m):
    q = []
    for cid, v in B["klientlar"].items():
        q.append(f"{v.get('klient') or '⏳ тасдиқланмаган'} — {v.get('ism','')} {v.get('tel','')} (ID {cid})")
    matn = "\n".join(sorted(q, key=str.lower)) or "Ҳали ҳеч ким уланмаган."
    for i in range(0, len(matn), 3800):
        bot.send_message(m.chat.id, matn[i:i + 3800])


@bot.message_handler(func=lambda m: admin(m.from_user.id) and m.text == A_YORDAM)
def yordam(m):
    bot.send_message(m.chat.id,
        "• Клиент номини ёзинг — ҳисобини ўзингизга юбораман.\n"
        "• Янги клиент рақам юборса, сизга хабар келади: ўша хабарга жавоб қилиб Excel'даги номини ёзинг.\n"
        "• /yubor Ном — битта клиентга ҳисобини юбориш\n"
        "• /boglash ID Ном — қўлда улаш\n"
        "• /ochir ID — клиентни ботдан узиш\n"
        "• «Ҳаммага / Қарздорларга юбориш» — тарқатиш (тасдиқ сўрайди)\n\n"
        "Рақамлар «Куй оптом» файлидан олинади: олдин Excel'да «Обновить всё» қилиб, сақланг.")


@bot.callback_query_handler(func=lambda c: True)
def callback(c):
    uid = c.from_user.id
    if not admin(uid):
        bot.answer_callback_query(c.id)
        return
    d = c.data
    bot.answer_callback_query(c.id)
    if d.startswith("t:"):
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
        if d == "t:x":
            bot.send_message(uid, "Бекор қилинди.")
            return
        bot.send_message(uid, "Юбориляпти, тугагач хабар бераман...")
        threading.Thread(target=tarqat, args=(d == "t:q", uid), daemon=True).start()
        return
    hammasi = hisob.klientlar(rows())
    pre, i = d.rsplit(":", 1)
    nom = hammasi[int(i)] if int(i) < len(hammasi) else None
    if not nom:
        return
    if pre == "k":
        hisob_yubor(uid, nom)
    elif pre.startswith("b"):
        boglash(pre[1:], nom, uid)


@bot.message_handler(content_types=["text"])
def matn(m):
    uid = m.from_user.id
    if not admin(uid):
        if B["klientlar"].get(str(uid), {}).get("klient"):
            bot.send_message(uid, "Пастдаги тугмани босинг 👇", reply_markup=kl_klient())
        else:
            bot.send_message(uid, "Телефон рақамингизни юборинг 👇", reply_markup=kl_tel())
        return
    t = hisob.topish(rows(), m.text)
    r = m.reply_to_message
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
    if len(t) == 1:
        hisob_yubor(uid, t[0])
    elif t:
        bot.send_message(uid, "Қайси бири?", reply_markup=tanlov_tugmalari(t, "k"))
    else:
        bot.send_message(uid, "Бундай клиент топилмади.", reply_markup=kl_admin())


# ---------------- автоматик юбориш ----------------
def avto_loop():
    while True:
        try:
            hozir = dt.datetime.now()
            bugun = hozir.strftime("%Y-%m-%d")
            if AVTO and hozir.strftime("%H:%M") >= AVTO and B.get("oxirgi_avto") != bugun:
                with lock:
                    B["oxirgi_avto"] = bugun
                    baza_yoz(B)
                tarqat(AVTO_KIMGA != "hamma")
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
    print("Бот ишга тушди. Тўхтатиш учун ойнани ёпинг.")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
