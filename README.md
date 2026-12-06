# Sifat Meat — Куй оптом ERP

Qo'y go'shti optom savdosi uchun klientlar hisobi: reys va kassa Excel fayllarini yuklash,
klient qarzlari, to'lovlar, reyslar bo'yicha sverka (kelgan va sotilgan jonlik), diagrammalar.

**Texnologiyalar:** Python (Flask, Waitress), PostgreSQL (psycopg 3), openpyxl.

## O'rnatish (Windows)

1. Python 3.11+ o'rnatilgan bo'lsin.
2. `config.example.ini` ni `config.ini` deb nusxalang: PostgreSQL paroli va `[auth] admin_telefon`.
3. `1_ornatish.bat` — kutubxonalar, PostgreSQL (yo'q bo'lsa) va baza.
4. `2_ishga_tushir.bat` — sayt: http://localhost:5000

## Fayllar

| Fayl | Vazifasi |
|---|---|
| `app.py` | Web sayt (Flask) |
| `foydalanuvchi.py` | Foydalanuvchilar va huquqlar (read / write / admin), Telegram orqali parolsiz kirish |
| `importers.py` | Excel fayllarni o'qish: reys, Kassa, «Куй оптом» |
| `schema.sql` | PostgreSQL jadvallari |
| `server.py` | Serverni ishga tushirish |
| `setup_db.py` | Baza yaratish va boshlang'ich yuklash |
| `zaxira.py` | Baza zaxira nusxasi (pg_dump) |
| `6_internetga_ulash.bat` | Cloudflare Tunnel orqali domenga ulash |

`config.ini` (parollar) va ma'lumotlar GitHub'ga yuklanmaydi — `.gitignore` ga qarang.

## Kirish va huquqlar

Parol yo'q: kirish Telegram bot orqali (bir martalik havola) yoki Telegram Login Widget.
Admin — `config.ini` dagi telefon raqam egasi. Foydalanuvchilarni admin botda qo'shadi
(telefon yoki Telegram ID bilan), rollar: **read** (ko'rish, eksport), **write** (+ klientlar, savdo,
to'lovlar, Excel yuklash), **admin** (+ foydalanuvchilar, o'chirish, amallar jurnali).
