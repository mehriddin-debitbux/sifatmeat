# Sifat Meat — Куй оптом ERP

Qo'y go'shti optom savdosi uchun klientlar hisobi: reys va kassa Excel fayllarini yuklash,
klient qarzlari, to'lovlar, reyslar bo'yicha sverka (kelgan va sotilgan jonlik), diagrammalar.

**Texnologiyalar:** Python (Flask, Waitress), PostgreSQL (psycopg 3), openpyxl.

## O'rnatish (Windows)

1. Python 3.11+ o'rnatilgan bo'lsin.
2. `config.example.ini` ni `config.ini` deb nusxalang va parollarni yozing.
3. `1_ornatish.bat` — kutubxonalar, PostgreSQL (yo'q bo'lsa) va baza.
4. `2_ishga_tushir.bat` — sayt: http://localhost:5000

## Fayllar

| Fayl | Vazifasi |
|---|---|
| `app.py` | Web sayt (Flask) |
| `importers.py` | Excel fayllarni o'qish: reys, Kassa, «Куй оптом» |
| `schema.sql` | PostgreSQL jadvallari |
| `server.py` | Serverni ishga tushirish |
| `setup_db.py` | Baza yaratish va boshlang'ich yuklash |
| `zaxira.py` | Baza zaxira nusxasi (pg_dump) |
| `6_internetga_ulash.bat` | Cloudflare Tunnel orqali domenga ulash |

`config.ini` (parollar) va ma'lumotlar GitHub'ga yuklanmaydi — `.gitignore` ga qarang.
