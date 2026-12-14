# Sifat Meat ERP va Telegram botni serverga ko'chirish / yangilash.
#   -Rejim kochirish  : birinchi marta ko'chirish (baza, sozlamalar, bot ma'lumotlari, Cloudflare tunnel)
#   -Rejim yangilash  : faqat kodni yangilash (serverdagi baza va ma'lumotlarga tegmaydi)
# Server manzili: kuy_baza\config.ini -> [server] host / user / port
param([ValidateSet('kochirish', 'yangilash', 'holat', 'tunnel', 'https')][string]$Rejim = 'kochirish')

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$Baza = Split-Path -Parent $PSScriptRoot          # ...\claude\kuy_baza
$Root = Split-Path -Parent $Baza                  # ...\claude
$Bot = Join-Path $Root 'kuy_bot'
$Config = Join-Path $Baza 'config.ini'
$Belgi = Join-Path $Baza 'SERVERDA.txt'
$Stage = Join-Path $env:TEMP 'sifat_server'

function Sarlavha($m) { Write-Host ''; Write-Host "=== $m" -ForegroundColor Cyan }
function Ok($m) { Write-Host "  OK  $m" -ForegroundColor Green }
function Ogoh($m) { Write-Host "  !!  $m" -ForegroundColor Yellow }
function Toxta($m) { Write-Host ''; Write-Host "XATO: $m" -ForegroundColor Red; exit 1 }

function Ini-Ol($bolim, $kalit, $standart = '') {
    $b = ''
    foreach ($q in Get-Content -LiteralPath $Config -Encoding UTF8) {
        $t = $q.Trim()
        if ($t -match '^\[(.+)\]$') { $b = $matches[1].Trim(); continue }
        if ($b -eq $bolim -and $t -match '^([^=;#]+?)\s*=\s*(.*)$' -and $matches[1].Trim() -eq $kalit) {
            if ($matches[2].Trim()) { return $matches[2].Trim() } else { return $standart }
        }
    }
    return $standart
}

if (-not (Test-Path $Config)) { Toxta "config.ini topilmadi: $Config" }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($Rejim -eq 'kochirish' -and -not $admin) {
    Toxta "Administrator huquqi kerak (kompyuterdagi tunnelni to'xtatish uchun). 10_serverga_kochirish.bat ni oching - u o'zi so'raydi."
}
$H = Ini-Ol 'server' 'host'
$U = Ini-Ol 'server' 'user' 'root'
$P = Ini-Ol 'server' 'port' '22'
if (-not $H) { Toxta 'config.ini da [server] host yozilmagan' }
$Sudo = if ($U -eq 'root') { '' } else { 'sudo ' }
$Kalit = Join-Path $env:USERPROFILE '.ssh\sifat_server'
$SshA = @('-i', $Kalit, '-p', $P, '-o', 'StrictHostKeyChecking=accept-new', '-o', 'ServerAliveInterval=15', "$U@$H")

function Ssh([string]$buyruq, [switch]$Tty, [switch]$Jim) {
    $a = @('-o', 'BatchMode=yes') + $SshA
    if ($Tty) { $a = @('-t') + $a }
    if ($Jim) { & ssh.exe @a $buyruq 2>$null } else { & ssh.exe @a $buyruq }
}
function Scp($fayl, $manzil) {
    & scp.exe -q -i $Kalit -P $P -o StrictHostKeyChecking=accept-new -o BatchMode=yes $fayl "${U}@${H}:$manzil" | Out-Host
    return ($LASTEXITCODE -eq 0)
}

# ------------------------------------------------------------------ 1. SSH ulanish (parol faqat bir marta)
Sarlavha "Server: $U@$H (port $P)"
foreach ($e in 'ssh.exe', 'scp.exe', 'ssh-keygen.exe', 'tar.exe') {
    if (-not (Get-Command $e -ErrorAction SilentlyContinue)) {
        if ($e -like 'ssh*' -or $e -eq 'scp.exe') {
            Ogoh "OpenSSH topilmadi, o'rnatilmoqda..."
            Add-WindowsCapability -Online -Name 'OpenSSH.Client~~~~0.0.1.0' | Out-Null
        }
        if (-not (Get-Command $e -ErrorAction SilentlyContinue)) { Toxta "$e topilmadi (Windows 10/11 kerak)" }
    }
}
if (-not (Test-Path $Kalit)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $Kalit) | Out-Null
    Start-Process ssh-keygen.exe -ArgumentList "-t ed25519 -N `"`" -C sifat-erp -q -f `"$Kalit`"" -Wait -NoNewWindow
    if (-not (Test-Path $Kalit)) { Toxta 'SSH kalit yaratilmadi' }
}
Ssh 'echo ulandi' -Jim | Out-Null
if ($LASTEXITCODE -ne 0) {
    $pub = (Get-Content "$Kalit.pub" -Raw).Trim()
    Write-Host ''
    Write-Host "Server parolini kiriting (yozganda ko'rinmaydi), keyin Enter:" -ForegroundColor Yellow
    & ssh.exe -p $P -o StrictHostKeyChecking=accept-new -o PreferredAuthentications=password,keyboard-interactive "$U@$H" `
        "umask 077; mkdir -p ~/.ssh; grep -qF '$pub' ~/.ssh/authorized_keys 2>/dev/null || echo '$pub' >> ~/.ssh/authorized_keys"
    Ssh 'echo ulandi' -Jim | Out-Null
    if ($LASTEXITCODE -ne 0) { Toxta "Serverga ulanib bo'lmadi. Parol, IP yoki foydalanuvchi nomini tekshiring." }
}
Ok 'SSH ulandi (endi parol so''ralmaydi)'
if (-not (Scp (Join-Path $PSScriptRoot 'server_ornatish.sh') '/tmp/sifat_ornatish.sh')) { Toxta 'Skriptni serverga yuborib bo''lmadi' }
Ssh "sed -i 's/\r`$//' /tmp/sifat_ornatish.sh" -Jim | Out-Null

function Token-Ol {
    $t = ''
    $img = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\cloudflared' -ErrorAction SilentlyContinue).ImagePath
    if ($img -match '--token[\s=]+"?([^\s"]+)') { $t = $matches[1] }
    if (-not $t) {
        Ogoh 'Cloudflare tunnel tokeni kompyuterdan topilmadi.'
        $t = (Read-Host "Cloudflare'dagi tunnel tokenini qo'ying (eyJ... bilan boshlanadi) va Enter bosing").Trim().Split(' ')[-1]
    }
    if (-not $t.StartsWith('eyJ')) { Toxta 'Tunnel tokeni noto''g''ri' }
    return $t
}

# ------------------------------------------------------------------ TUNNEL: Cloudflare tunnelni serverga (qayta) o'rnatish
if ($Rejim -eq 'tunnel') {
    Sarlavha 'Cloudflare tunnel serverga o''rnatilmoqda'
    New-Item -ItemType Directory -Force -Path $Stage | Out-Null
    $tf = Join-Path $Stage 'cf_token.dat'
    [IO.File]::WriteAllText($tf, (Token-Ol))
    $ok = Scp $tf '/tmp/sifat_cf_token.dat'
    Remove-Item $tf -Force
    if (-not $ok) { Toxta 'Tokenni serverga yuborib bo''lmadi' }
    Ssh "${Sudo}bash /tmp/sifat_ornatish.sh tunnel /tmp/sifat_cf_token.dat" -Tty
    if ($LASTEXITCODE -ne 0) { Toxta 'Tunnel o''rnatilmadi (yuqoridagi xabarga qarang)' }
    $c = Get-Service -Name cloudflared -ErrorAction SilentlyContinue
    if ($c -and $c.Status -eq 'Running') { Ogoh 'Kompyuterdagi tunnel hali ishlayapti - uni to''xtatish uchun 10_ faylni administrator sifatida oching' }
    Write-Host ''
    Write-Host 'TAYYOR: tunnel serverda ishlayapti.' -ForegroundColor Green
    exit 0
}

# ------------------------------------------------------------------ HOLAT: tekshiruv (natija kuy_baza\server_holat.txt ga ham yoziladi)
if ($Rejim -eq 'holat') {
    $fayl = Join-Path $Baza 'server_holat.txt'
    Ssh "${Sudo}bash /tmp/sifat_ornatish.sh holat" | Tee-Object -FilePath $fayl
    Write-Host ''
    Write-Host "Natija saqlandi: $fayl" -ForegroundColor Green
    exit 0
}

# ------------------------------------------------------------------ YANGILASH: faqat kod
function Kod-Yangila {
    Sarlavha 'Kod yig''ilmoqda'
    if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $Stage | Out-Null
    $royxat = @()
    $royxat += Get-ChildItem $Baza -File -Filter *.py | ForEach-Object { "kuy_baza/$($_.Name)" }
    $royxat += 'kuy_baza/schema.sql', 'kuy_baza/requirements.txt', 'kuy_baza/templates', 'kuy_baza/static', 'kuy_baza/deploy'
    $royxat += Get-ChildItem $Bot -File -Filter *.py | Where-Object { $_.Name -notlike '*_eski*' } | ForEach-Object { "kuy_bot/$($_.Name)" }
    $royxat += 'kuy_bot/fonts', 'kuy_bot/logo.jpg'
    $paket = Join-Path $Stage 'kod.tgz'
    & tar.exe -czf $paket --exclude=__pycache__ -C $Root @royxat
    if ($LASTEXITCODE -ne 0) { Toxta 'Kod paketi yig''ilmadi' }
    if (-not (Scp $paket '/tmp/sifat_kod.tgz')) { Toxta 'Kodni serverga yuborib bo''lmadi' }
    Sarlavha 'Serverda yangilanmoqda'
    Ssh "${Sudo}bash /tmp/sifat_ornatish.sh yangila /tmp/sifat_kod.tgz" -Tty
    $kod = $LASTEXITCODE
    Remove-Item $Stage -Recurse -Force -ErrorAction SilentlyContinue
    if ($kod -ne 0) { Toxta 'Serverda yangilash muvaffaqiyatsiz (yuqoridagi xabarga qarang)' }
}
if ($Rejim -eq 'yangilash') {
    Kod-Yangila
    Write-Host ''
    Write-Host 'TAYYOR: server yangilandi.' -ForegroundColor Green
    exit 0
}

# ------------------------------------------------------------------ HTTPS: sayt to'g'ridan-to'g'ri serverdan (Caddy)
if ($Rejim -eq 'https') {
    Kod-Yangila
    Sarlavha 'Serverga HTTPS (Caddy) o''rnatilmoqda'
    Ssh "${Sudo}bash /tmp/sifat_ornatish.sh caddy sifatmeat.uz" -Tty
    if ($LASTEXITCODE -ne 0) { Toxta 'Caddy o''rnatilmadi (yuqoridagi xabarga qarang)' }
    Write-Host ''
    Write-Host 'TAYYOR: Caddy o''rnatildi. Endi Cloudflare DNS yozuvi serverga yo''naltiriladi.' -ForegroundColor Green
    exit 0
}

# ------------------------------------------------------------------ 2. Serverni tayyorlash (sayt hali kompyuterda ishlab turadi)
Sarlavha 'Server tayyorlanmoqda: PostgreSQL, Python, cloudflared (3-5 daqiqa)'
Ssh "${Sudo}bash /tmp/sifat_ornatish.sh tayyorla" -Tty
if ($LASTEXITCODE -ne 0) { Toxta 'Serverni tayyorlashda xato (yuqoridagi xabarga qarang). Kompyuterdagi sayt va bot ishlashda davom etyapti.' }
Ssh 'test -f /opt/sifat/.kochirildi' -Jim | Out-Null
if ($LASTEXITCODE -eq 0) {
    Toxta "Server allaqachon ishlayapti va ma'lumotlar serverda. Qayta ko'chirish serverdagi yangi yozuvlarni o'chiradi. Kodni yangilash uchun 11_serverni_yangilash.bat ni oching."
}

# ------------------------------------------------------------------ 3. Tunnel tokeni
$cf = Get-Service -Name cloudflared -ErrorAction SilentlyContinue
$token = Token-Ol

function Qaytar {
    Ogoh 'Kompyuterdagi sayt, bot va tunnel qayta yoqilmoqda...'
    Ssh "${Sudo}systemctl disable --now cloudflared sifat-sayt sifat-bot" -Jim | Out-Null
    if ($cf) { Set-Service cloudflared -StartupType Automatic; Start-Service cloudflared -ErrorAction SilentlyContinue }
    Remove-Item $Belgi -ErrorAction SilentlyContinue
    Start-Process -FilePath (Join-Path $Root 'SAYT_kuy_baza.bat') -WindowStyle Minimized
    Start-Process -FilePath (Join-Path $Bot '2_ishga_tushir.bat') -WorkingDirectory $Bot -WindowStyle Minimized
    Ogoh 'Hammasi kompyuterda avvalgidek ishlayapti. Xato yozuvining rasmini yuboring.'
}

# ------------------------------------------------------------------ 3b. Kompyuterdagi sayt va botni to'xtatish
Sarlavha 'Kompyuterdagi sayt va bot to''xtatilmoqda (ma''lumot o''zgarmasligi uchun)'
function Daraxt($id) { & taskkill.exe /PID $id /T /F 2>$null | Out-Null }
Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" | Where-Object {
    $_.CommandLine -and ($_.CommandLine -match 'kuy_bot' -or $_.CommandLine -match 'SAYT_kuy_baza' -or $_.CommandLine -match 'kuy_baza\\2_ishga_tushir')
} | ForEach-Object { Daraxt $_.ProcessId }
$port = Ini-Ol 'web' 'port' '5000'
Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 4 } | ForEach-Object { Daraxt $_ }
Start-Sleep 2
Ok 'Kompyuterdagi sayt va bot to''xtatildi'

# ------------------------------------------------------------------ 4. Bazaning nusxasi
Sarlavha 'Baza nusxalanmoqda'
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Stage | Out-Null
$pgdump = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_dump.exe' -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1
if (-not $pgdump) { Qaytar; Toxta 'pg_dump.exe topilmadi' }
$psql = Join-Path $pgdump.DirectoryName 'psql.exe'
$env:PGPASSWORD = Ini-Ol 'postgres' 'password'
$pgA = @('-h', (Ini-Ol 'postgres' 'host' 'localhost'), '-p', (Ini-Ol 'postgres' 'port' '5432'), '-U', (Ini-Ol 'postgres' 'user' 'postgres'))
$dbn = Ini-Ol 'postgres' 'dbname' 'kuy_optom'
$dump = Join-Path $Stage 'kuy_optom.sql'
& $pgdump.FullName @pgA --no-owner --no-privileges -E UTF8 -f $dump $dbn
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $dump)) { Qaytar; Toxta 'Bazani nusxalab bo''lmadi' }
$sonlar = & $psql @pgA -At -d $dbn -c "SELECT (SELECT count(*) FROM klientlar)||' klient, '||(SELECT count(*) FROM yozuvlar)||' yozuv, '||(SELECT count(*) FROM foydalanuvchilar)||' foydalanuvchi'"
Ok "Kompyuterda: $sonlar"
$zax = Join-Path $Baza 'zaxira'
New-Item -ItemType Directory -Force -Path $zax | Out-Null
Copy-Item $dump (Join-Path $zax ("kochirish_{0:yyyy-MM-dd_HH-mm}.sql" -f (Get-Date)))
[IO.File]::WriteAllText((Join-Path $Stage 'cf_token.dat'), $token)

# ------------------------------------------------------------------ 5. Paket va yuborish
Sarlavha 'Fayllar yig''ilmoqda va serverga yuborilmoqda'
$paket = Join-Path $Stage 'sifat.tgz'
& tar.exe -czf $paket --exclude=.git --exclude=__pycache__ --exclude=zaxira --exclude='*.log' --exclude='*.txt' `
    --exclude='*_eski*' --exclude=kuy_bot/kuy_bot --exclude='kuy_baza/yuklash_tmp/*' `
    -C $Root kuy_baza kuy_bot -C $Stage kuy_optom.sql cf_token.dat
if ($LASTEXITCODE -ne 0) { Qaytar; Toxta 'Paket yig''ilmadi' }
$yuborildi = Scp $paket '/tmp/sifat.tgz'
Remove-Item (Join-Path $Stage 'cf_token.dat') -Force
if (-not $yuborildi) { Qaytar; Toxta 'Paketni serverga yuborib bo''lmadi' }

# ------------------------------------------------------------------ 6. Serverda ishga tushirish
if ($cf) {
    Stop-Service cloudflared -Force -ErrorAction SilentlyContinue
    Set-Service cloudflared -StartupType Disabled
    Ok 'Kompyuterdagi tunnel to''xtatildi'
}
Sarlavha 'Serverda baza tiklanmoqda, sayt, bot va tunnel ishga tushirilmoqda'
Ssh "${Sudo}bash /tmp/sifat_ornatish.sh ishga_tushir /tmp/sifat.tgz" -Tty
if ($LASTEXITCODE -ne 0) { Qaytar; Toxta 'Serverda ishga tushirishda xato (yuqoridagi xabarga qarang)' }

# ------------------------------------------------------------------ 7. Internetdan tekshirish
Sarlavha 'https://sifatmeat.uz tekshirilmoqda'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ishladi = $false
for ($i = 0; $i -lt 18 -and -not $ishladi; $i++) {
    try { Invoke-WebRequest 'https://sifatmeat.uz/login' -UseBasicParsing -TimeoutSec 10 | Out-Null; $ishladi = $true }
    catch { if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 401) { $ishladi = $true } else { Start-Sleep 5 } }
}
if ($ishladi) { Ok 'sifatmeat.uz serverdan ochilyapti' } else { Ogoh 'sifatmeat.uz hali javob bermadi (1-2 daqiqada ochilishi kerak)' }

# ------------------------------------------------------------------ 8. Kompyuterda qayta yoqilmasin
$st = [Environment]::GetFolderPath('Startup')
Remove-Item (Join-Path $st 'kuy_baza_server.vbs'), (Join-Path $st 'kuy_bot_avto.bat') -ErrorAction SilentlyContinue
[IO.File]::WriteAllText($Belgi, "Sayt va Telegram bot $(Get-Date -Format 'dd.MM.yyyy HH:mm') dan beri serverda ishlayapti ($H).`r`nKompyuterda qayta ishga tushirmang - ikki nusxa bir-biriga xalaqit beradi.`r`nKodni yangilash: 11_serverni_yangilash.bat`r`n")
Remove-Item $Stage -Recurse -Force -ErrorAction SilentlyContinue
Write-Host ''
Write-Host 'TAYYOR: sayt va Telegram bot endi serverda ishlayapti. Kompyuterni o''chirsangiz ham ishlayveradi.' -ForegroundColor Green
exit 0
