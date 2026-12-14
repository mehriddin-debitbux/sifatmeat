#!/usr/bin/env bash
# Sifat Meat ERP (sayt) va Telegram botni Ubuntu/Debian serverga o'rnatadi.
# Kompyuterdagi 10_serverga_kochirish.bat / 11_serverni_yangilash.bat ishga tushiradi:
#   bash server_ornatish.sh tayyorla            — paketlar, Python muhiti, PostgreSQL, cloudflared
#   bash server_ornatish.sh ishga_tushir FAYL   — fayllar + baza + xizmatlar + tunnel (birinchi ko'chirish)
#   bash server_ornatish.sh yangila FAYL        — faqat kod yangilanadi (baza, sozlamalar, bot ma'lumotlariga tegmaydi)
set -euo pipefail

APP=/opt/sifat
U=sifat
DB=kuy_optom
BELGI=$APP/.kochirildi        # birinchi ko'chirish bajarilgani belgisi

log() { echo; echo "==> $*"; }
xato() { echo; echo "XATO: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || xato "root huquqi kerak"
[ -f /etc/debian_version ] || xato "Bu skript faqat Ubuntu/Debian uchun"
export DEBIAN_FRONTEND=noninteractive
# Yangi serverda avtomatik yangilanish (unattended-upgrades) apt'ni band qilib turishi mumkin — bo'shashini kutamiz
APT=(apt-get -y -q -o DPkg::Lock::Timeout=900)

ini_ol() {  # ini_ol FAYL BO'LIM KALIT
    python3 - "$1" "$2" "$3" <<'PY'
import configparser, sys
c = configparser.ConfigParser(); c.read(sys.argv[1], encoding="utf-8")
print(c.get(sys.argv[2], sys.argv[3], fallback=""))
PY
}

tayyorla() {
    log "Vaqt mintaqasi: Asia/Tashkent"
    timedatectl set-timezone Asia/Tashkent 2>/dev/null || ln -sf /usr/share/zoneinfo/Asia/Tashkent /etc/localtime

    log "Paketlar o'rnatilmoqda (bir necha daqiqa)..."
    "${APT[@]}" update
    "${APT[@]}" install postgresql python3 python3-venv python3-pip curl ca-certificates tar
    systemctl enable --now postgresql

    log "Foydalanuvchi va papka: $U, $APP"
    id "$U" >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin "$U"
    mkdir -p "$APP" "$APP/zaxira"

    log "Python muhiti (venv) va kutubxonalar"
    [ -x "$APP/venv/bin/python" ] || python3 -m venv "$APP/venv"
    "$APP/venv/bin/pip" install -q -U pip
    "$APP/venv/bin/pip" install -q "flask>=3.0" "psycopg[binary]>=3.2" "openpyxl>=3.1" "waitress>=3.0" \
        pyTelegramBotAPI pillow reportlab requests

    if ! command -v cloudflared >/dev/null 2>&1; then
        log "cloudflared (Cloudflare tunnel) o'rnatilmoqda"
        arch=$(dpkg --print-architecture)
        curl -fsSL -o /tmp/cloudflared.deb \
            "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${arch}.deb"
        "${APT[@]}" install /tmp/cloudflared.deb
        rm -f /tmp/cloudflared.deb
    fi

    chown -R "$U:$U" "$APP"
    chown postgres:postgres "$APP/zaxira"
    log "Tayyorlash tugadi."
}

xizmatlar_yoz() {
    cat > /etc/systemd/system/sifat-sayt.service <<EOF
[Unit]
Description=Sifat Meat ERP sayti
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=$U
WorkingDirectory=$APP/kuy_baza
Environment=PYTHONUTF8=1 PYTHONUNBUFFERED=1
ExecStart=$APP/venv/bin/python server.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    cat > /etc/systemd/system/sifat-bot.service <<EOF
[Unit]
Description=Sifat Meat Telegram bot (kuy_optom_hisob_bot)
After=network-online.target postgresql.service sifat-sayt.service
Wants=network-online.target

[Service]
User=$U
WorkingDirectory=$APP/kuy_bot
Environment=PYTHONUTF8=1 PYTHONUNBUFFERED=1
ExecStart=$APP/venv/bin/python bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
    # har kuni 03:30 da bazaning zaxira nusxasi, oxirgi 30 kuni saqlanadi
    cat > /etc/cron.d/sifat-zaxira <<EOF
30 3 * * * postgres pg_dump -Fc $DB -f $APP/zaxira/${DB}_\$(date +\%Y-\%m-\%d).dump && find $APP/zaxira -name '*.dump' -mtime +30 -delete
EOF
    systemctl daemon-reload
}

sozlama_moslash() {
    # Sayt faqat ichkaridan (127.0.0.1) eshitadi — tashqariga faqat Cloudflare tunnel orqali.
    # Windows papka yo'llari serverda kerak emas.
    "$APP/venv/bin/python" - "$APP/kuy_baza/config.ini" <<'PY'
import configparser, sys
p = sys.argv[1]
c = configparser.ConfigParser(); c.read(p, encoding="utf-8")
c.setdefault("web", {})
c["web"]["host"] = "127.0.0.1"
if c.has_section("boshlangich"):
    for k in list(c["boshlangich"]):
        c["boshlangich"][k] = ""
c.setdefault("postgres", {})
c["postgres"]["host"] = "localhost"
with open(p, "w", encoding="utf-8") as f:
    c.write(f)
PY
}

ishga_tushir() {
    local paket=${1:?paket fayli kerak}
    [ -f "$paket" ] || xato "Paket topilmadi: $paket"
    if [ -f "$BELGI" ] && [ "${MAJBURAN:-}" != "1" ]; then
        xato "Server allaqachon ishlayapti, ma'lumotlar serverda. Qayta ko'chirish serverdagi yangi ma'lumotlarni o'chirib yuboradi."
    fi
    [ -x "$APP/venv/bin/python" ] || tayyorla

    log "Fayllar ochilmoqda"
    systemctl stop sifat-bot sifat-sayt 2>/dev/null || true
    local tmp; tmp=$(mktemp -d)
    tar -xzf "$paket" -C "$tmp"
    [ -d "$tmp/kuy_baza" ] && [ -d "$tmp/kuy_bot" ] || xato "Paket ichida kuy_baza yoki kuy_bot yo'q"
    rm -rf "$APP/kuy_baza" "$APP/kuy_bot"
    mv "$tmp/kuy_baza" "$tmp/kuy_bot" "$APP/"
    mkdir -p "$APP/kuy_baza/yuklash_tmp"
    sozlama_moslash

    log "Baza tiklanmoqda"
    local pw; pw=$(ini_ol "$APP/kuy_baza/config.ini" postgres password)
    echo "ALTER USER postgres PASSWORD :'pw';" | runuser -u postgres -- psql -q -v pw="$pw" >/dev/null
    if runuser -u postgres -- psql -Atqc "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1; then
        runuser -u postgres -- pg_dump -Fc "$DB" -f "$APP/zaxira/${DB}_oldin_$(date +%Y-%m-%d_%H-%M).dump" || true
        runuser -u postgres -- dropdb "$DB"
    fi
    local loc=""
    locale -a 2>/dev/null | grep -qix 'c.utf8\|c.utf-8' && loc="--lc-collate=C.UTF-8 --lc-ctype=C.UTF-8"
    # shellcheck disable=SC2086
    runuser -u postgres -- createdb -E UTF8 -T template0 $loc "$DB"
    runuser -u postgres -- psql -q -c "ALTER DATABASE $DB SET timezone TO 'Asia/Tashkent'" >/dev/null
    cp "$tmp/$DB.sql" /tmp/sifat_restore.sql && chmod 644 /tmp/sifat_restore.sql
    runuser -u postgres -- psql -q -v ON_ERROR_STOP=0 -d "$DB" -f /tmp/sifat_restore.sql >/dev/null 2>"$APP/zaxira/restore_xatolar.log" || true
    rm -f /tmp/sifat_restore.sql
    echo "Bazada: $(runuser -u postgres -- psql -Atq -d "$DB" -c "SELECT (SELECT count(*) FROM klientlar)||' klient, '||(SELECT count(*) FROM yozuvlar)||' yozuv, '||(SELECT count(*) FROM foydalanuvchilar)||' foydalanuvchi'")"

    chown -R "$U:$U" "$APP"
    chmod -R u+rwX "$APP/kuy_baza" "$APP/kuy_bot"     # Windows'dagi «faqat o'qish» belgisi bo'lsa ham
    chown -R postgres:postgres "$APP/zaxira"
    xizmatlar_yoz

    log "Sayt va bot ishga tushirilmoqda"
    systemctl enable --now sifat-sayt sifat-bot

    [ -s "$tmp/cf_token.dat" ] || xato "Paket ichida Cloudflare tunnel tokeni yo'q"
    tunnel_ornat "$tmp/cf_token.dat"
    rm -rf "$tmp" "$paket"

    log "Tekshiruv"
    local kod=""
    for _ in $(seq 1 20); do
        kod=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/login || true)
        [ "$kod" = "401" ] && break
        sleep 2
    done
    echo "Sayt (ichkaridan): HTTP $kod"
    sleep 5
    for s in sifat-sayt sifat-bot cloudflared; do printf '%-12s %s\n' "$s" "$(systemctl is-active "$s" 2>/dev/null || true)"; done
    [ "$kod" = "401" ] || { journalctl -u sifat-sayt -n 30 --no-pager; xato "Sayt ishga tushmadi"; }
    systemctl is-active --quiet sifat-bot || { journalctl -u sifat-bot -n 30 --no-pager; xato "Bot ishga tushmadi"; }
    date '+%Y-%m-%d %H:%M' > "$BELGI"
    echo "NATIJA: OK"
}

yangila() {
    local paket=${1:?paket fayli kerak}
    [ -f "$BELGI" ] || xato "Server hali o'rnatilmagan — avval 10_serverga_kochirish.bat"
    log "Kod yangilanmoqda"
    tar -xzf "$paket" -C "$APP" --no-same-owner
    rm -f "$paket"
    chown -R "$U:$U" "$APP/kuy_baza" "$APP/kuy_bot"
    chmod -R u+rwX "$APP/kuy_baza" "$APP/kuy_bot"
    systemctl restart sifat-sayt sifat-bot
    sleep 6
    for s in sifat-sayt sifat-bot cloudflared; do printf '%-12s %s\n' "$s" "$(systemctl is-active "$s" 2>/dev/null || true)"; done
    kod=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/login || true)
    echo "Sayt (ichkaridan): HTTP $kod"
    [ "$kod" = "401" ] && systemctl is-active --quiet sifat-bot || { journalctl -u sifat-sayt -u sifat-bot -n 30 --no-pager; xato "Yangilashdan keyin xizmat ishlamayapti"; }
    echo "NATIJA: OK"
}

tunnel_ornat() {  # tunnel_ornat TOKEN_FAYLI
    local t; t=$(tr -d ' \r\n' < "$1")
    rm -f "$1"
    [[ "$t" == eyJ* ]] || xato "Tunnel tokeni noto'g'ri"
    log "Cloudflare tunnel (sifatmeat.uz) serverga ulanmoqda"
    cloudflared service uninstall >/dev/null 2>&1 || true
    cloudflared service install "$t"
    systemctl enable --now cloudflared >/dev/null 2>&1 || true
    for _ in $(seq 1 15); do
        journalctl -u cloudflared --no-pager -n 50 2>/dev/null | grep -q "Registered tunnel connection" && break
        sleep 2
    done
    if journalctl -u cloudflared --no-pager -n 50 2>/dev/null | grep -q "Registered tunnel connection"; then
        echo "Tunnel Cloudflare'ga ulandi."
    else
        journalctl -u cloudflared -n 20 --no-pager | sed -E 's/eyJ[A-Za-z0-9_=+\/-]+/***/g'
        xato "Tunnel Cloudflare'ga ulanmadi"
    fi
}

caddy_ornat() {  # caddy_ornat DOMEN
    local domen=${1:?domen kerak}
    if ! command -v caddy >/dev/null 2>&1; then
        log "Caddy (HTTPS veb-server) o'rnatilmoqda"
        if ! "${APT[@]}" install caddy; then
            "${APT[@]}" install debian-keyring debian-archive-keyring apt-transport-https gnupg
            curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
            curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
            "${APT[@]}" update
            "${APT[@]}" install caddy
        fi
    fi
    log "Caddy sozlanmoqda: https://$domen -> 127.0.0.1:5000"
    cat > /etc/caddy/Caddyfile <<CADDY
# Sifat Meat ERP: HTTPS sertifikatini Caddy o'zi oladi va yangilaydi
$domen {
    encode gzip
    reverse_proxy 127.0.0.1:5000
}
CADDY
    if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
        ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
        echo "ufw: 80 va 443 portlar ochildi"
    fi
    systemctl enable caddy >/dev/null 2>&1 || true
    systemctl restart caddy
    sleep 3
    echo "caddy: $(systemctl is-active caddy)"
    echo "DNS hozir: $(getent ahostsv4 "$domen" | awk '{print $1}' | sort -u | tr '\n' ' ')"
}

holat() {
    log "Xizmatlar"
    for s in sifat-sayt sifat-bot cloudflared postgresql; do printf '%-12s %s\n' "$s" "$(systemctl is-active "$s" 2>/dev/null || true)"; done
    echo "Sayt (ichkaridan): HTTP $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/login || true)"
    if ! systemctl is-active --quiet cloudflared; then
        log "cloudflared qayta ishga tushirilmoqda"
        systemctl restart cloudflared 2>&1 || true
        sleep 8
        echo "cloudflared: $(systemctl is-active cloudflared 2>/dev/null || true)"
    fi
    log "cloudflared xizmat fayli"
    sed -E 's/(--token|token)[ =]+[^ ]+/\1 ***/g' /etc/systemd/system/cloudflared.service 2>&1 || echo "xizmat fayli yo'q"
    log "cloudflared jurnali (oxirgi 40 qator)"
    journalctl -u cloudflared -n 40 --no-pager 2>&1 | sed -E 's/eyJ[A-Za-z0-9_=+\/-]+/***/g'
    log "Cloudflare bilan aloqa"
    for h in region1.v2.argotunnel.com region2.v2.argotunnel.com; do
        if timeout 5 bash -c "</dev/tcp/$h/7844" 2>/dev/null; then echo "$h:7844 TCP ochiq"; else echo "$h:7844 TCP YOPIQ"; fi
    done
    curl -s -o /dev/null -w 'api.cloudflare.com: HTTP %{http_code}\n' https://api.cloudflare.com/ || echo "api.cloudflare.com: ulanib bo'lmadi"
    if command -v caddy >/dev/null 2>&1; then
        log "Caddy (HTTPS)"
        echo "caddy: $(systemctl is-active caddy 2>/dev/null || true)"
        local d k
        d=$(awk 'NF==2 && $2=="{" && $1!~/^#/ {print $1; exit}' /etc/caddy/Caddyfile 2>/dev/null)
        if [ -n "$d" ]; then
            echo "DNS ($d): $(getent ahostsv4 "$d" | awk '{print $1}' | sort -u | tr '\n' ' ')"
            k=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$d:443:127.0.0.1" "https://$d/login" || true)
            echo "HTTPS ($d, ichkaridan): $k"
            if [ "$k" != "401" ]; then
                echo "Sertifikat hali yo'q: Caddy qayta ishga tushirilmoqda"
                systemctl restart caddy; sleep 20
                echo "HTTPS: $(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$d:443:127.0.0.1" "https://$d/login" || true)"
            fi
        fi
        journalctl -u caddy -n 12 --no-pager 2>&1 | cut -c1-300
    fi
    log "Sayt va bot jurnali (oxirgi 10 qator)"
    journalctl -u sifat-sayt -u sifat-bot -n 10 --no-pager 2>&1 | tail -10
}

case "${1:-}" in
    holat) holat ;;
    tunnel) tunnel_ornat "${2:?token fayli kerak}" ;;
    caddy) caddy_ornat "${2:-sifatmeat.uz}" ;;
    tayyorla) tayyorla ;;
    ishga_tushir) ishga_tushir "${2:-}" ;;
    yangila) yangila "${2:-}" ;;
    *) echo "Ishlatish: $0 tayyorla | ishga_tushir PAKET | yangila PAKET"; exit 1 ;;
esac
