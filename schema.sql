-- Куй оптом базаси (PostgreSQL)

CREATE TABLE IF NOT EXISTS klientlar (
    id          serial PRIMARY KEY,
    nomi        text NOT NULL,
    holat       text NOT NULL DEFAULT 'Актив',      -- 'Актив' ёки 'Архив'
    telefon     text,
    izoh        text,
    yaratilgan  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS klientlar_nomi_uq ON klientlar (lower(nomi));

CREATE TABLE IF NOT EXISTS reyslar (
    id          serial PRIMARY KEY,
    raqam       integer NOT NULL UNIQUE,
    boshlanish  date,
    tugash      date,
    fayl_nomi   text,
    yuklangan   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS yuklashlar (
    id          serial PRIMARY KEY,
    vaqt        timestamptz NOT NULL DEFAULT now(),
    turi        text,
    fayl_nomi   text,
    qoshildi    integer,
    otkazildi   integer,
    ochirildi   integer,
    izoh        text
);

-- Ҳамма савдо, збой, тўлов ва бошланғич қолдиқлар шу битта жадвалда
CREATE TABLE IF NOT EXISTS yozuvlar (
    id          bigserial PRIMARY KEY,
    sana        date NOT NULL,
    klient_id   integer NOT NULL REFERENCES klientlar(id),
    turi        text NOT NULL,          -- 'Савдо', 'Збой', 'Тўлов', 'Қолдиқ'
    tovar       text,
    soni        numeric(12,2),
    tarozi_kg   numeric(14,3),          -- тарозида чиққани (обш)
    kg          numeric(14,3),          -- скидкали (тоза) кг
    narx        numeric(14,2),
    summa       numeric(18,2) NOT NULL DEFAULT 0,   -- клиент олган товар суммаси
    tolangan    numeric(18,2) NOT NULL DEFAULT 0,   -- клиент тўлагани
    tolov_turi  text,                   -- 'Банк', 'Нахт', 'Карта'
    izoh        text,
    manba       text,                   -- '122 рейс 1-кун', 'Банк', 'Эски файл: Abbos' ...
    manba_turi  text NOT NULL,          -- 'журнал', 'рейс', 'касса', 'қўлда'
    reys_id     integer REFERENCES reyslar(id) ON DELETE CASCADE,
    kun         integer,
    tartib      double precision NOT NULL DEFAULT 0.5,
    yuklash_id  integer REFERENCES yuklashlar(id) ON DELETE SET NULL,
    yaratilgan  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS yozuvlar_klient_ix ON yozuvlar (klient_id, sana, tartib, id);
CREATE INDEX IF NOT EXISTS yozuvlar_sana_ix   ON yozuvlar (sana);
CREATE INDEX IF NOT EXISTS yozuvlar_reys_ix   ON yozuvlar (reys_id);
CREATE INDEX IF NOT EXISTS yozuvlar_manba_ix  ON yozuvlar (manba_turi);

-- Сверка: рейсда келган жонлик ва сотилган жонлик (тур бўйича)
CREATE TABLE IF NOT EXISTS reys_sverka (
    id              serial PRIMARY KEY,
    reys_id         integer NOT NULL REFERENCES reyslar(id) ON DELETE CASCADE,
    tartib          integer,
    tur             text NOT NULL,          -- Sovliq, Quchqor, Quzi, Quzi-Quchqor, Echki, Son
    tovar           text,
    kelgan_soni     numeric(12,2) DEFAULT 0,
    kelgan_tarozi   numeric(14,3) DEFAULT 0,
    kelgan_kg       numeric(14,3) DEFAULT 0, -- харид листидаги тоза кг
    sotilgan_soni   numeric(12,2) DEFAULT 0, -- Naxtga ҳам киради
    sotilgan_tarozi numeric(14,3) DEFAULT 0,
    sotilgan_kg     numeric(14,3) DEFAULT 0, -- скидкали кг
    sotilgan_summa  numeric(18,2) DEFAULT 0
);
CREATE INDEX IF NOT EXISTS reys_sverka_reys_ix ON reys_sverka (reys_id);

-- Клиентлар бўйича қисқа ҳисобот (pgAdmin'да кўриш учун ҳам қулай)
CREATE OR REPLACE VIEW klient_qarzlari AS
SELECT k.id, k.nomi, k.holat, k.telefon,
       COALESCE(SUM(y.kg), 0)                          AS kg,
       COALESCE(SUM(y.summa), 0)                       AS summa,
       COALESCE(SUM(y.tolangan), 0)                    AS tolangan,
       COALESCE(SUM(y.summa), 0) - COALESCE(SUM(y.tolangan), 0) AS qarz,
       MAX(y.sana)                                     AS oxirgi_sana
FROM klientlar k
LEFT JOIN yozuvlar y ON y.klient_id = k.id
GROUP BY k.id;
