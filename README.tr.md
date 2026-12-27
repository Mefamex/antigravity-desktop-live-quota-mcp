# antigravity-desktop-live-quota-mcp

[English](./README.md) · **Türkçe**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Release](https://img.shields.io/github/v/release/Mefamex/antigravity-desktop-live-quota-mcp)](https://github.com/Mefamex/antigravity-desktop-live-quota-mcp/releases)
[![Python](https://img.shields.io/badge/Python-%E2%89%A53.10-blue.svg)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](./pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%2011-lightgrey.svg)](#4-teknoloji-yığını-ve-gereksinimler-tech-stack--prerequisites)
[![M8ven Score](https://m8ven.ai/badge/mcp/mefamex-antigravity-desktop-live-quota-mcp-x4iar3?v=a81c4f72c2b6e121537554a860f6ce40)](https://m8ven.ai/mcp/mefamex-antigravity-desktop-live-quota-mcp-x4iar3?s=readme)

**AI model kotalarını tek bakışta görün - doğrudan Antigravity başlık çubuğunda.**

Google Antigravity Desktop (2.x) uygulamasında menüler altında gizli kalan canlı yapay zekâ model kotalarını, sıfırlanma geri sayımlarını ve aktif seçili modeli doğrudan pencerenin üst başlık çubuğuna (`@container/titlebar` / `[data-testid="title-menu-bar"]`) enjekte eden, sıfır bağımlılıklı hafif bir Model Context Protocol (MCP) sunucusudur. Harici bir sistem servisi veya paket yöneticisi yükü getirmeden yapay zekâ ajanlarına anlık kota telemetrisi sağlar.

|              |                                                               |
| ------------ | ------------------------------------------------------------- |
| **Author**   | [Mefamex (Mehmet Akif Akkoç)](https://github.com/Mefamex)      |
| **Website**  | [https://www.mefamex.com](https://www.mefamex.com)            |
| **License**  | MIT                                                           |
| **Created**  | 2026-11-07                                                    |
| **Updated**  | 2026-12-27                                                    |
| **Stack**    | Python 3.10–3.15 (Sıfır Harici Bağımlılık / Pure Python Stdlib) |
| **Platform** | Linux (Arch, Ubuntu, Wayland/X11) & Windows 11                |
| **Status**   | 🧪 Aktif / Beta (v1.11.4 - Linux & Windows 11)                |

<p align="center">
  <img src="assets/preview.png" alt="Antigravity Desktop Live Quota Badge (tam kademe)" width="100%"><br>
  <img src="assets/tier-active.png" alt="Yalnızca aktif model adaptif rozet kademesi" width="100%"><br>
  <img src="assets/tier-compact.png" alt="Kompakt adaptif rozet kademesi" width="100%">
</p>

<p align="center">
  <img src="assets/hover-card.png" alt="Haftalık ve 5 saatlik kotaları, geri sayımları ve sıfırlanma saatlerini gösteren detaylı hover kartı" width="420">
</p>

```bash
git clone https://github.com/Mefamex/antigravity-desktop-live-quota-mcp.git
cd antigravity-desktop-live-quota-mcp
make install   # ardından Antigravity Desktop'ı bir kez tamamen yeniden başlatın
```

> **Antigravity nedir?** [Google Antigravity](https://antigravity.google/), yapay zekâ kodlama ajanlarıyla (Gemini, Claude, GPT) çalışmak için Google'ın ajan odaklı IDE / masaüstü uygulamasıdır. Kullanımı model grubu başına kayan 5 saatlik ve haftalık kotalarla sınırlıdır.

---

## 1. Mimari ve Görsel Önizleme (Architecture & Preview)

### Sistem Veri Akış Şeması

```text
[ Antigravity Desktop Window ]
         │
         ├── DevToolsActivePort ──> [ discovery.py ] ──> [ cdp_client.py (RFC-6455) ]
         │                                                      │
         └── language_server   ──> [ quota_client.py ] ────────┴──> [ başlık çubuğu ]
              (ConnectRPC)           (forceRefresh=true)            (Canlı Rozet)
```

### Kritik Mimari Metrikleri

- **Soğuk Başlangıç Gecikmesi:** `~56 ms - 68 ms` (Resmi Python MCP SDK'sına göre ~6 kat daha hızlı).
- **Bellek Tüketimi:** `~9 - 12 MB RAM` (Ekstra runtime veya sanal ortam yükü yoktur).
- **Harici Bağımlılık:** `0` (Yalnızca Python standart kütüphanesi: `socket`, `fcntl`/`msvcrt`, `struct`, `urllib`).
- **Arayüz Etki Alanı:** `~400 px` genişlik, `24 px` yükseklik (Başlık çubuğu kontrollerini sıkıştırmaz).

---

## 2. Belge Haritası (Repository Doc Map)

| Belge | Amacı ve Sorumluluğu |
| :--- | :--- |
| [`README.md`](./README.md) | Proje vitrini (İngilizce) |
| [`README.tr.md`](./README.tr.md) | Proje vitrini, mimari detaylar ve operasyonel kullanım kılavuzu (bu dosya) |
| [`SECURITY.md`](./SECURITY.md) | Güvenlik modeli ve yerel CDP dengesi |
| [`AGENTS.md`](./AGENTS.md) | Yapay zekâ ajanları için proje kuralları ve GitHub issue bildirim rehberi |
| [`docs/NOTES.md`](./docs/NOTES.md) | Dahili teknik bellek, elenen yöntemler, sistem kısıtları ve Git referansı |
| [`docs/TODO.md`](./docs/TODO.md) | 5 seviyeli görev takibi, aktif sprint ve gelecek yol haritası |
| [`docs/TODO.DONE.md`](./docs/TODO.DONE.md) | Tamamlanan ve doğrulanan adımların ters kronolojik teknik günlüğü |
| [`docs/STRUCTURE.md`](./docs/STRUCTURE.md) | Klasör düzeni ve temel giriş noktaları |
| [`config.py`](./config.py) | 3 katmanlı ayar motoru (`Ortam Değişkeni > config.py > Varsayılanlar`) |
| [`Makefile`](./Makefile) | Marmelab self-documenting yaşam döngüsü yöneticisi (`make help`) |
| [`install.sh`](./install.sh) | Linux tek komutla `mcp_config.json` kaydı ve CDP kurulum betiği |
| [`scripts/install.ps1`](./scripts/install.ps1) | Windows 11 tek komutla MCP kaydı, CDP kısayolları ve rozet enjeksiyonu |

---

## 3. Temel Yetenekler ve Özellikler (Key Features)

* **Tüm Aktif Kota Gruplarının Entegrasyonu:** `⚡G` (Gemini Models 5h ve haftalık) ve `C` (Claude/GPT 5h ve haftalık) kotalarını eşzamanlı izler; backend ayrı bir `Argon` grubu döndürdüğünde `Ar` segmentini dinamik olarak ekler.
* **Dinamik Kalan Süre Sayacı:** Statik etiketler yerine `resetTime` verisinden canlı hesaplanan geri sayımları gösterir (`0:50h`, `6.8d`; haftalık limit son 24 saatte `3:39h` biçimine geçer). Yerel DOM döngüsü (5 sn) ağ trafiği üretmeden süreyi akıtır.
* **Üzerine Gelince Açılan Kota Kartı:** Rozetin üzerine gelince tüm model gruplarını (aktif olan üstte, dinamik grup başlıklarıyla) hizalı küçük bir tabloda gösterir: kalan yüzde, sıfırlanmaya kalan süre ve sıfırlanacağı yerel saat; ayrıca backend bildirdiğinde isteğe bağlı `bankedResets` ve `Overage enabled` bilgilerini de sunar. Haftalık limit bittiğinde 5 saatlik satır soluk görünür, çünkü o sırada geçerli değildir. Klavyede Tab ile rozete gelince kart açılır, Enter veya Space yeniler, Escape kapatır.
* **Güncel Değil İşareti:** Rakamlar yaklaşık 2,5 sorgu süresinden (varsayılan 150 sn) eskiyse ya da tıklayarak yenileme başarısız olursa rozette `⚠` çıkar ve kart rakamların yaşını yazar. Hiç veri alınamadıysa `Quota: Unavailable` görünür. Başarılı bir yenileme işareti kaldırır.
* **Dinamik Aktif Model Vurgusu:** Sohbet oturumunda kullanılan modeli API'nin `quota.groups[].description` ve `displayName` alanlarına karşı dinamik olarak eşleştirir (yeni çıkacak modellerin otomatik tanınması için anahtar kelime yedeklemesiyle birlikte) ve ilgili etiketi (`⚡G:`, `Ar:`, `C:`) parlak arka plan kapsülü ve hafif ışıltı ile görsel olarak öne çıkarır.
* **Akıllı Aktif Grup Nabzı & Tükenen Kota Görünümü:** Kritik nabız animasyonu yalnızca aktif seçili model grubunun kotası düşükken (`0 < pct <= %15`) çalışır. Haftalık kotası `0%` olan gruplar soluk ve kompakt (anlamsız `5h` gizli) görünür; seçili model `0%` ise yanıp sönmek yerine sabit kırmızı kenarlık gösterir.
* **Anında Zorlamalı Yenileme, Bulut RPC Kısıtlaması ve Uç Nokta Önbelleği:** Rozete tıklandığında `{ forceRefresh: true }` parametresi gönderilerek yerel dil sunucusunun önbelleği tazelenir; monoton sıralama (`fetchSeq`) eski yanıtların taze veriyi ezmesini önler. Arka plan sorguları bulut hız sınırlarına (rate-limit) karşı optimize edilmiştir (`60000 ms` tarayıcı döngüsü, `120 sn` bildirim denetimi ve arayüz rozeti aktifken çift bulut yenilemesinden kaçınma) ve çalışan `language_server` uç noktası (`_CACHED_ENDPOINT`) önbelleklenerek sonraki yerel çağrılar gecikmesiz yanıtlanır.
* **Tam RFC-6455 WebSocket & Debounce Edilmiş DOM Gözlemcisi:** Harici bağımlılık olmadan parçalı (fragmented) WebSocket çerçevelerini (`0x01`/`0x00`) yeniden birleştirir ve sunucu `Ping`/`Pong` (`0x09`/`0x0A`) ile `Close` (`0x08`) kontrol çerçevelerini tam uyumlu işler. Pencere içi `MutationObserver`, `requestAnimationFrame` ile debounce edilerek React DOM mutasyonlarında gereksiz yeniden enjeksiyon yükünü ortadan kaldırır.
* **Çift Katmanlı Çakışma Koruması:** Çapraz platform dosya kilidi (Linux'ta `fcntl.flock`, Windows'ta `msvcrt.locking`) ile birden fazla pencere/CLI açıldığında tek bir `LEADER` belirlenir. Diğer süreçler `STANDBY` modunda bekler; lider kapanırsa otomatik devir (failover) gerçekleşir.
* **3 Kademeli Adaptif Rozet & Split View Desteği:** `ResizeObserver` başlık çubuğundaki görünür kardeş elemanların genişliğini ölçerek (`flex-grow` boşluklarını dışlayarak) dar pencerelerde sohbet başlığını ezmeden `full` → `active_only` → `compact` modlarına otomatik geçer; kota kartı her zaman tüm modelleri gösterir. Split view açıkken uygun olduğunda geniş yan panel başlığına taşınır; `clamp(6px, 1vw, 12px)` ve `flex-shrink: 0` ile HiDPI/kesirli ölçeklemede net kalır.
* **Açık ve Koyu Tema:** Rozet ve kota kartı Antigravity'nin temasını izler; açık zeminde daha yüksek kontrastlı renkler kullanılır. `config.py` içindeki özel `COLOR_*` değerleri korunur.
* **Tüketim Hızı Uyarısı:** 5 saatlik Gemini veya Claude/GPT kotası sıfırlanmadan önce bitecekse kota kartında `Runs out in ~48m at this pace` satırı çıkar. En az 5 dakikalık geçmiş gerekir; kota `> +%5` dolduğunda o kotanın geçmişi otomatik sıfırlanır.
* **Kritik Kota & Yenilenme Masaüstü Bildirimleri:** Kota kritik eşiğe (`<= %15`) düştüğünde veya sayaç sıfırlanıp `%90+` seviyesine yenilendiğinde 30 dk anti-spam korumalı yerel masaüstü bildirimi gönderir (Linux'ta `notify-send`, Windows 11'de PowerShell üzerinden WinRT Toast / balon fallback); havuz `0%` olduğunda ise yenilenene kadar susturulan tek seferlik `🛑 AI Quota Exhausted` uyarısı verir (`weekly=0` iken tekrarlayan `5h` bildirimini bastırır).
* **Taşınabilir Tek Komutluk Kurulum & İngilizce Çekirdek:** Linux'ta `install.sh` gerçek `antigravity` ikilisini `$PATH` üzerinden dinamik olarak çözer; Windows 11'de `scripts/install.ps1` ve `python -B main.py --install-windows` tek komutluk kurulum + fast-path CDP tanısı sunar. Tüm kaynak kod, loglar, testler ve arayüz rozet metinleri İngilizce olarak standartlaştırılmıştır.
* **Tek Tıkla Scratch Temizliği:** Antigravity brain dizininde biriken geçici oturum kalıntılarını güvenle temizleyen `clean_scratch_cache` aracı ve `make clean-scratch` komutu.

---

## 4. Teknoloji Yığını ve Gereksinimler (Tech Stack & Prerequisites)

- **Çalışma Ortamı:** Linux (Arch Linux, Ubuntu, Debian, Fedora vb. - Wayland veya X11) ve Windows 11 (`v1.4.0+`).
- **Yorumlayıcı:** Python 3.10–3.15 (Sanal ortam gerektirmez, sistem Python'u ile çalışır).
- **Hedef Uygulama:** Google Antigravity Desktop 2.x.
- **Harici Bağımlılıklar:** `dependencies = []` (Harici hiçbir `pip` veya `npm` paketi gerekmez).

---

## 5. Kurulum ve Hızlı Başlangıç (Installation & Quick Start)

### 1. Depoyu Klonlayın ve Dizine Girin
```bash
git clone https://github.com/Mefamex/antigravity-desktop-live-quota-mcp.git
cd antigravity-desktop-live-quota-mcp
```

### 2. Tek Komutla Otomatik Kurun
```bash
# MCP kaydını yapar, yerel CDP bildirimini gösterir ve 2.33+ CDP launcher kurulumu için [Y/n] sorar
make install
```

> **Antigravity Desktop ≥ 2.33.0 Notu:** Google, Antigravity `2.33.0` sürümünden itibaren varsayılan `--remote-debugging-port=0` anahtarını kapattı. Etkileşimli kurulumda `make install`, yerel `127.0.0.1` CDP dengesini açıklayıp `[Y/n]` sorar (Enter = evet) ve `sudo` gerektirmeden sistemdeki menü girdisinin kullanıcıya özel bir kopyasını `~/.local/share/applications/` altına (`antigravity.desktop`; `2.42.0` ve sonrası Arch paketinde `antigravity-app.desktop`) ve `~/.local/bin/antigravity` sarmalayıcısını kurar. Antigravity paketi yükseltildikten veya düşürüldükten sonra rozet kaybolursa `make enable-cdp` komutunu yeniden çalıştırın (yalnızca bu iki girdi adı işlenir; elle kurulum `/usr/local/share/applications` altında ya da kendi `~/.local/share/applications` dizininizde de bulunur, özgün girdi `.bak` olarak saklanır). Etkileşimsiz (non-interactive) ortamlarda `--with-cdp` verilmedikçe CDP override kurulmaz. CDP etkinleştirildikten sonra çalışan Antigravity Desktop penceresini bir kez tamamen kapatıp yeniden açmanız yeterlidir. CDP'yi atlamak için `./install.sh --no-cdp` (veya `--no-cdp-launcher`), sonradan MCP'ye dokunmadan geri almak için `make disable-cdp` kullanabilirsiniz (bkz. Bölüm 8).

#### Windows 11 Hızlı Başlangıç (`v1.9.0+`)
```powershell
# Tek komutla kurulum (mcp_config.json kaydı, CDP kısayolları ve rozet enjeksiyonu):
.\scripts\install.ps1
# Veya doğrudan Python CLI üzerinden (--skip-cdp destekler):
python -B main.py --install-windows

# Antigravity Desktop uygulamasını tamamen kapatıp yeniden açın, ardından doğrulayın:
python -B main.py --status
python -B main.py --inject
# İsterseniz sonradan kısayollardan CDP bayrağını kaldırmak için:
python -B main.py --disable-cdp-windows
```

### 3. Manuel Kurulum Alternatifi
Dilerseniz `~/.gemini/config/mcp_config.json` dosyası içerisindeki `"mcpServers"` bloğuna doğrudan şu girdiyi ekleyebilirsiniz:

```json
"antigravity-desktop-live-quota-mcp": {
  "command": "python3",
  "args": [
    "-B",
    "/path/to/antigravity-desktop-live-quota-mcp/main.py"
  ],
  "disabled": false
}
```

### Güncelleme
Sunucu günde bir kez GitHub'da yeni sürüm olup olmadığına bakar (arka planda asla otomatik indirme veya dosya değişikliği yapmaz). Yeni sürüm varsa masaüstü bildirimi gelir, rozette küçük bir `↑` göstergesi, oturum başına tek seferlik 5 saniyelik bir baloncuk ve kota kartında **Click to Update** düğmesi görünür. Dilerseniz yapay zekâ ajanınıza da yazabilirsiniz:

> live-quota güncelle

Hem **Click to Update** düğmesi hem de `update_server` MCP aracı aynı korumalı Python güncelleme çekirdeğini (`src/self_update.py`) kullanır:
- **Git kurulumları:** Güvenli `git fetch origin main` + `git merge --ff-only` çalıştırır (`main` dalında değilse, izlenen dosyalarda yerel değişiklik varsa veya geçmiş ayrıştıysa hiçbir şeye dokunmadan reddeder).
- **Git dışı (ZIP) kurulumlar:** Resmi GitHub sürüm arşivini HTTPS üzerinden alan adı/yönlendirme/boyut/Zip-Slip korumalarıyla indirir, POSIX `+x` izinlerini koruyarak atomik olarak uygular ve hata durumunda otomatik geri alır.
- **Uygulamayı zorla kapatmaz:** Canlı rozeti anında yeniler. Yeni Python kodunun yüklenmesi için uygun bir anda Antigravity Desktop'ı yeniden başlatabilirsiniz.

Güncelleme yalnızca proje dosyalarını değiştirir, kurulum betiğini yeniden çalıştırmaz. Linux'ta `v1.11.0` veya sonrasına güncelledikten sonra bir kez `make enable-cdp` çalıştırıp Antigravity Desktop'ı yeniden açın; böylece kısayol paketinizle eşleşir.

Elle güncellemek için depo klasöründe `git pull` yapabilirsiniz. Sürüm kontrolünü kapatmak için `AGY_UPDATE_CHECK=false` ayarlayın.

> **v1.7.0'dan güncelleme başarısız mı?** Yayınlanan git geçmişi 2026-12-11'de (v1.8.0) bir kez yeniden yazıldı; bu yüzden v1.7.0 döneminden kalma klonlar ileri sarılamaz. Kendi commit'iniz yoksa depo klasöründe bir kez şunu çalıştırın (yerel değişiklikleri siler), sonra Antigravity Desktop'ı yeniden başlatın:
> ```bash
> git fetch origin
> git reset --hard origin/main
> ```

---

## 6. Yapılandırma (Configuration Guide)

[`config.py`](./config.py) dosyası 3 katmanlı ayar önceliği uygular:
```text
Ortam Değişkeni (ENV)  ──>  config.py Sabitleri  ──>  Kod İçi Güvenli Varsayılanlar
```

Hassas veriler veya geçici ayarlar kod değiştirilmeden ortam değişkenleri üzerinden ezilebilir:

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `AGY_BROWSER_FETCH_MS` | `60000` | Tarayıcı JS döngüsünün yerel kota sorgulama periyodu (milisaniye) |
| `AGY_WATCHER_CHECK_SEC` | `5` | Lider sürecin pencere varlığını ve rozet durumunu denetleme sıklığı (saniye) |
| `AGY_WATCHER_NOTIFY_SEC` | `120` | Lider sürecin masaüstü bildirimleri için kota kontrol sıklığı (saniye) |
| `AGY_FORCE_REFRESH_COOLDOWN_SEC` | `5` | Tıklama veya `force_refresh=true` ile zorlamalı bulut yenilemeleri arasındaki en kısa bekleme süresi (saniye) |
| `AGY_UI_INJECTION_ENABLED` | `true` | Otomatik CDP üst bar rozeti enjeksiyonunu açar/kapatır (`false` yalnızca UI enjeksiyonunu kapatır; arka plan masaüstü bildirimleri `AGY_ENABLE_NOTIFICATIONS` ile bağımsız kontrol edilir) |
| `AGY_TARGET_BAR_SELECTOR` | `[class*="@container/titlebar"]` | Hedef üst başlık çubuğu için özel CSS seçici (eski `[data-testid="title-menu-bar"]` dâhil yerleşik yedek seçicilerle birlikte). Bir Antigravity güncellemesi başlık çubuğunu taşırsa rozet bir kez uyarı yazar ve `--status` çıktısında `bar_missing: true` görünür; issue açarken `python -B main.py --dom-report` çıktısını ekleyin (yalnızca başlık çubuğu yapısı, konuşma metni yok). |
| `AGY_THRESHOLD_HIGH` | `50` | Yeşil gösterge eşik yüzdesi (`> %50`) |
| `AGY_THRESHOLD_LOW` | `20` | Sarı gösterge eşik yüzdesi (`> %20`, altı kırmızı) |
| `AGY_PULSE_ALERT_THRESHOLD_PCT` | `15` | Kritik kota kırmızı nabız animasyonu eşiği (`≤ %15`) |
| `AGY_ENABLE_PULSE_ALERT` | `true` | Nabız animasyonunu etkinleştirme bayrağı |
| `AGY_ENABLE_NOTIFICATIONS` | `true` | Masaüstü bildirimlerini etkinleştirir (Linux `notify-send` / Windows 11 Toast) |
| `AGY_NOTIFY_THRESHOLD_PCT` | `15` | Kritik kota masaüstü bildirimi eşik yüzdesi (`≤ %15`) |
| `AGY_NOTIFY_COOLDOWN_MIN` | `30` | Aynı kota havuzu için ardışık uyarılar arası bekleme süresi (dakika) |
| `AGY_ENABLE_RESET_NOTIFY` | `true` | Kota sıfırlanıp `%90+` seviyesine döndüğünde yenilenme bildirimi gönderir |
| `AGY_UPDATE_CHECK` | `true` | Günde bir kez GitHub'da yeni sürüm kontrolü yapar (anonim istek, veri gönderilmez) |
| `AGY_NETWORK_TIMEOUT_SEC` | `2` | Yerel HTTP ve CDP WebSocket bağlantıları için zaman aşımı (saniye, en az `1`). Birden çok port ve token denenirken bu değerin 5 katı dolunca yeni istek başlatılmaz |
| `AGY_LOG_LEVEL` | `INFO` | Log ayrıntı düzeyi (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `AGY_LOG_FILE` | *(boş)* | İsteğe bağlı UTF-8 döngüsel log dosyası yolu (1 MB × 2 yedek); Windows'ta `stderr`'i olmayan `pythonw.exe` için faydalıdır |

---

## 7. Kullanım ve Komutlar (Usage & CLI Reference)

### 7.1. Terminal ve Makefile Komutları

```bash
# Kullanılabilir tüm hedefleri renkli ve açıklamalı listeler
make help

# Canlı kota raporunu ve açık pencereleri JSON olarak terminale basar
make status

# Açık olan Antigravity Desktop penceresine rozeti anında zorla enjekte eder
make inject

# Antigravity 2.33+ için kullanıcı-seviyesi kalıcı CDP launcher override kurar
make enable-cdp

# MCP kaydını koruyarak yönetilen CDP launcher dosyalarını kaldırır
make disable-cdp

# Masaüstüne örnek bir kritik kota test bildirimi gönderir
make test-notify

# Soğuk başlangıç, liderlik kilidi, failover ve enjeksiyon testlerini koşturur
make test

# Commit/Push öncesi derleme kalıntılarını temizler ve test zincirini doğrular
make verify

# Ortamdaki bytecode ve önbellek kalıntılarını siler
make clean

# Antigravity brain scratch/ geçici oturum dosyalarını temizler
make clean-scratch
```

`make` olmayan ortamlarda (Windows) aynı işlemler `python -B main.py` bayraklarıyla yapılır: `--status`, `--inject`, `--test-notify`, `--clean-scratch` (yalnızca listelemek için `--dry-run`, yeni dosyaları korumak için `--older-than-hours N`), `--enable-cdp-windows` ve `--disable-cdp-windows`. Tam liste: `python -B main.py --help`.

### 7.2. Sunulan Model Context Protocol (MCP) Araçları

Antigravity içindeki yapay zekâ ajanları (veya herhangi bir MCP stdio istemcisi) bu araçları çağırabilir:

| Araç Adı | Parametreler | Görev ve Açıklama |
| :--- | :--- | :--- |
| `get_quota_status` | `include_raw: bool`<br>`force_refresh: bool` | Gemini ve Claude/GPT kota yüzdelerini (ayrı raporlandığında Argon dahil), kalan sıfırlanma sürelerini ve istenirse (`include_raw`) ham language_server çıktısını döndürür. |
| `reinject_badge` | `force: bool` | Antigravity Desktop penceresindeki rozeti yeniden oluşturur ve güncel verilerle tazeler. |
| `get_instance_status` | *(yok)* | Sürecin PID numarasını, `LEADER` / `STANDBY` rolünü, aktif kilit dosya yolunu ve güncelleme olup olmadığını, güncelleme sonrası da `disk_version` / `restart_required` alanlarını bildirir. |
| `clean_scratch_cache` | `dry_run: bool`<br>`older_than_hours: float` | Antigravity brain altındaki geçici oturum scratch dosyalarını güvenle temizler. |
| `update_server` | `check_only: bool` | Kurulumu korumalı güncelleme çekirdeğiyle son sürüme günceller (Git kurulumlarında `git fetch` + `git merge --ff-only`, diğerlerinde doğrulanmış GitHub sürüm ZIP'i) veya sadece sürümleri bildirir. |

---

## 8. Güvenlik, Gizlilik ve Kırmızı Çizgiler (Safety & Privacy)

- **Veri Makineden Çıkmaz:** Bu sunucu ve enjekte edilen tarayıcı scripti kota verisini, token'ları veya analitik veriyi hiçbir yere göndermez. Tek dış istek, GitHub'ın herkese açık "son sürüm" adresine günde bir kez yapılan anonim kontroldür (`AGY_UPDATE_CHECK=false` ile kapatılır).
- **Sadece Yerel İletişim (Localhost-Only):** Tüm iletişim yerel makinedeki `127.0.0.1` soketleri ve `language_server` süreciyle sınırlıdır.
- **Yerel CDP Güvenlik Dengesi (`--remote-debugging-port=0`):** Başlık çubuğunda canlı kota rozeti göstermek için Antigravity'nin `127.0.0.1` loopback arayüzünde `--remote-debugging-port=0` ile başlatılması gerekir (`--remote-allow-origins` eklenmez, dış ağa ve web sayfalarına kapalıdır). Aynı işletim sistemi kullanıcısı altında çalışan diğer yerel süreçler CDP (`Runtime.evaluate`) üzerinden bağlanabilir; ancak kişisel geliştirici makinelerinde bu kullanıcıyla çalışan kötü amaçlı bir yerel süreç Antigravity'ye veya CDP'ye ihtiyaç duymadan zaten yerel dosyalara ve erişimlere sahip olduğundan bu risk canlı kota barı için genel olarak kabul edilebilir düzeydedir. `make install` bu bilgilendirmeyi gösterip CDP başlatıcısını kurmadan önce `[Y/n]` (varsayılan `Y`) sorar; etkileşimsiz ortamlarda `--with-cdp` verilmedikçe CDP açılmaz. `./install.sh --no-cdp` veya `make disable-cdp` (Windows'ta `python -B main.py --disable-cdp-windows`) kullanıldığında `mcp_config.json` içine `AGY_UI_INJECTION_ENABLED=false` otomatik işlenir; böylece rozet kapanır (`make enable-cdp` tekrar açar). Not: Antigravity `2.34.0` ve sonrasında erişim anahtarı yalnız bir Antigravity penceresinden CDP ile okunabiliyor; CDP olmadan kota araçları ve bildirimler anahtarın alınamadığını bildirir. Anahtar pencereden (`localStorage` kopyası dahil) okunur, yalnız bellekte tutulur ve sadece `127.0.0.1`'e gönderilir. Arka plan izleyicisini tamamen durdurmak için `AGY_ENABLE_NOTIFICATIONS=false` da ayarlayabilirsiniz. Ayrıntılar için [`SECURITY.md`](./SECURITY.md) dosyasına bakın.
- **Stdout Akış İzolasyonu:** JSON-RPC 2.0 protokol bütünlüğünü bozmamak için `stdout` akışına kesinlikle log basılmaz; tüm operasyonel loglar `sys.stderr` (ve isteğe bağlı `AGY_LOG_FILE`) üzerinden yürütülür.
- **Sıfır İkili Dosya Değişikliği:** Antigravity Desktop ikili dosyalarına (`binary patch`) dokunulmaz; yalnızca Chrome DevTools Protocol (`Runtime.evaluate`) üzerinden arayüz manipülasyonu yapılır.

---

## 9. Lisans ve Katkı (License)

Bu proje **MIT Lisansı** altında açık kaynak olarak yayınlanmıştır.  
Issue ve pull request'lere açığız. Size birkaç tık kazandırıyorsa bir ⭐ başkalarının projeyi bulmasına yardım eder.

© 2026 [Mefamex](https://www.mefamex.com).

---

> **Geçiş notu (`v1.10.4` - Eski Windows Startup başlatıcısı kaldırıldı):** Bağımsız Windows başlangıç izleyicisi (`scripts/install-windows-startup.cmd`, `-WithStartup`, `--with-startup` ve `--watch-only`) kaldırıldı. Sunucu artık yalnızca standart, Antigravity Desktop tarafından açılıp kapatılan bir MCP stdio süreci olarak çalışır (arka planda eski kodu tutan hayalet `pythonw.exe` süreci oluşmaz). Daha önce Windows başlangıcına kurduysanız `.\scripts\install.ps1` komutunu bir kez yeniden çalıştırarak eski `.vbs` dosyasını otomatik sildirebilir veya PowerShell'de elle kaldırıp varsa çalışan eski süreci kapatabilirsiniz:
> ```powershell
> Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\antigravity-live-quota-mcp.vbs" -ErrorAction SilentlyContinue
> Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*main.py*--watch-only*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
> ```
