# NOTES - Dahili Teknik Bellek ve Mühendislik Notları

> **Temel Felsefe:**  
> Kod dosyaları bir işin **"nasıl"** yapıldığını anlatır; git geçmişi **"ne zaman"** yapıldığını gösterir; `NOTES.md` ise o kodun **"neden"** o şekilde yazıldığını ve **"hangi alternatiflerin neden elendiğini"** açıklar.  
> Kod içine paragraflarca yorum satırı yığmak yerine, mimarinin görünmeyen kısıtları ve tecrübeleri burada diske sabitlenir.

---

## 1. Mimari Tercihler ve Gerekçeler (Architecture Decisions & Trade-offs)

### Saf Python Standart Kütüphanesi (Zero-Dependency)
- **Tercih:** Harici hiçbir paket (`mcp`, `websockets`, `pydantic`, `pyyaml`) yüklenmeden saf Python stdlib (`socket`, `struct`, `fcntl`, `urllib`, `json`) kullanıldı.
- **Kazanç:**
  - Soğuk başlangıç süresi **~55-70 ms**'dir (Resmi Python `mcp` SDK'sı `FastMCP` ile ~455 ms sürüyordu).
  - RAM tüketimi sadece **~9-12 MB**'dır (Harici paketlerle ~45-60 MB).
  - Arch Linux veya Python sürümü güncellense dahi paket kırılması yaşanmaz; sanal ortam (`venv`) gerektirmez.
- **Kabul Edilen Ödün (Trade-off):** RFC-6455 WebSocket istemcisi (`src/cdp_client.py`) ve JSON-RPC 2.0 stdio sunucusu (`src/mcp_stdio.py`) sıfırdan el ile yazıldı. Kod miktarı ~200 satır arttı ancak bakım maliyeti sıfırlandı.

### Çekirdek Seviyesinde Lider Seçimi (`fcntl.flock`)
- **Tercih:** `$XDG_RUNTIME_DIR/antigravity-desktop-live-quota.lock` dosyası üzerinde non-blocking Linux kernel kilidi uygulandı.
- **Kazanç:** Kullanıcı hem masaüstü uygulamasını, hem CLI'ı hem de yeni pencereleri açtığında yalnızca tek bir lider süreç CDP soketine bağlanır. Soket çakışması ve çift rozet riski %100 önlenir. Lider çökerse Linux çekirdeği kilidi anında serbest bırakır ve yedek süreç (`STANDBY`) sıfır gecikmeyle lider olur.

### v1.3.0 Denetim ve Mühendislik Kararları
1. **RFC-6455 Tam Çerçeve Uyumu (`src/cdp_client.py`):** Büyük CDP yanıtlarındaki parçalı çerçevelerin (`FIN=0` / `0x00` continuation) birleştirilmesi, sunucu `Ping` (`0x09`) çerçevelerine maskeli `Pong` (`0x0A`, `_send_ws_control_frame`) yanıtı verilmesi ve `Close` (`0x08`) kontrol çerçevelerinin temiz işlenmesi harici paket olmadan sağlandı.
2. **Dinamik Model Eşleme ve Kova Bazlı Burn-Rate (`src/ui_payload.py`):** Sabit model listesi yerine `detectActiveModelGroup(quota)` ile `quota.groups[].description` ve `displayName` üzerinden dinamik eşleştirme (yeni çıkacak modeller için anahtar kelime fallback'i ile) ve 5 saatlik Gemini (`g5h`) / Claude-GPT (`c5h`) kotaları için ayrı geçmiş tamponları kullanılarak kota `> +%5` arttığında kova bazlı burn-rate sıfırlaması uygulandı.
3. **Bulut Hız Sınırlama & Endpoint Önbelleği (`config.py`, `src/quota_client.py`, `src/ui_watcher.py`):** Tarayıcı kota yoklama aralığı `60.000 ms`, masaüstü bildirim denetimi `120 saniye` olarak ayarlandı; UI rozeti aktifken (`cdp_active=True`) bildirim kontrolünün `force_refresh=(not cdp_active)` ile yerel önbelleği okuması sağlanarak çift bulut yenilemesi önlendi. Çalışan `(pid, port, scheme, csrf_token)` uç noktası `_CACHED_ENDPOINT` içinde önbelleklenerek sonraki yerel çağrıların önbellek isabetinde `~2-4 ms` sürmesi sağlandı.
4. **Yerel CDP Güvenlik Dengesi ve Taşınabilir Kurulum (`install.sh`, `SECURITY.md`):** `--remote-debugging-port=0` bayrağının `127.0.0.1` loopback arayüzünde diğer yerel aynı-kullanıcı süreçlerine CDP (`Runtime.evaluate`) erişimi açması nedeniyle sıkı izolasyon isteyen kullanıcılar için `--no-cdp-launcher` seçeneği sunuldu (`AGY_UI_INJECTION_ENABLED=false` belgelemesiyle birlikte). Ayrıca `install.sh` içinde `$PATH` ve standart kurulum yollarından yönetilen sarmalayıcıyı atlayarak gerçek ikiliyi çözen `resolve_system_antigravity_bin()` eklendi.
5. **Tam İngilizce Kod Tabanı (`refactor(i18n)`):** Küresel topluluk uyumu için tüm kaynak kod, loglar, UI rozet/bildirim metinleri, kurulum/derleme betikleri ve testler davranış değişikliği olmaksızın tek izole commit ile %100 İngilizceye standardize edildi.

### v1.4.0 Windows Uyumluluğu, v2.34.0 Token Keşfi ve Kararlılık Kararları
1. **Çapraz Platform Lider Kilidi & Canlı PID Doğrulaması (`src/lock.py`):** Windows'ta `fcntl` bulunmadığı için `msvcrt.locking(..., LK_NBLCK / LK_UNLCK, 1)` fallback'i eklendi; `msvcrt` kilidi dosya imlecinin bulunduğu byte aralığını kilitlediği için hem kilitleme hem kilit açma öncesinde `seek(0)` çağrısı zorunlu tutuldu. Lider süreç `SIGKILL` veya `Stop-Process` ile zorla sonlandırıldığında kilit dosyasındaki ölü PID'in `--status` çıktısında sahte lider gibi görünmemesi için `read_holder_pid()` içinde OS seviyesi canlılık kontrolü (POSIX `os.kill(pid, 0)`, Windows `OpenProcess` + `GetExitCodeProcess == 259`) eklendi.
2. **Windows Süreç/Port Keşfi & Konsol Penceresi Bastırma (`config.py`, `src/discovery.py`):** `_runtime_dir` için `tempfile.gettempdir()`, Windows kullanıcı dizini için büyük/küçük harf tutarlı `%APPDATA%\Antigravity` çözümlemesi kullanıldı. `win32` altında `pgrep`/`ss`/`/proc` yerine `CREATE_NO_WINDOW` (`0x08000000`) bayrağıyla konsol penceresi açmadan çalışan PowerShell CIM (`Get-CimInstance Win32_Process | ConvertTo-Json`) ve `netstat -ano -p tcp` (yerelleştirilmiş durum sütunu destekli) keşfi eklendi.
3. **Antigravity v2.34.0 Token Keşfi Fallback'i (`src/discovery.py`):** v2.34.0 ile `language_server` sürecinin CLI argümanından `--csrf_token` kaldırılıp `--read_host_bridge_token_from_stdin --host_bridge_url=...` yapısına geçilmesi üzerine (hem Windows hem Linux ileriye dönük uyumluluğu için) CLI'da token yoksa önce CDP `Runtime.evaluate` üzerinden `window.__APP_CONFIG__?.csrfToken` / `location.hash`, erişilemezse `main.log` / `language_server.log` içindeki Hub URL'sinden (`#t=<token>`) token ve port çıkarma eklendi.
4. **Windows CDP Kısayol Yaması & Sessiz Başlangıç (`scripts/`, `src/windows_setup.py`, `main.py`):** Masaüstü, Başlat Menüsü ve Görev Çubuğu `Antigravity*.lnk` kısayollarına `--remote-debugging-port=0` ekleyen `scripts/enable-cdp.ps1` + `--enable-cdp-windows` CLI bayrağı ve isteğe bağlı `pythonw.exe` VBS başlatıcı betiği (`scripts/install-windows-startup.cmd`) eklendi. *(VBS başlatıcı `v1.10.4`'te kaldırıldı; bkz. Bölüm 2, madde 5.)*
5. **Argon Grubu 600s TTL Koruması (`src/ui_payload.py`, `src/quota_client.py`):** `RetrieveUserQuotaSummary` yanıtlarının aralıklı olarak 2 grup döndürüp `Gemini 4 Argon` grubunu atlaması nedeniyle oluşan `Ar:` rozeti titremesini önlemek için son geçerli `Argon` grubu hem UI katmanında (`ARGON_TTL_MS = 600000`) hem Python istemcisinde (`_ARGON_TTL_SEC = 600.0`) korunacak şekilde birleştirildi.

### v1.5.0 Protokol Sertleştirme, Windows Bildirimleri ve Ayrıştırılmış Mimari Kararları
1. **Ayrıştırılmış Arka Plan İzleyici (`src/ui_watcher.py`):** `AGY_UI_INJECTION_ENABLED=false` ayarının masaüstü bildirimlerini de kapatması tasarım hatası giderildi; CDP UI enjeksiyonu ve arka plan lider bildirimleri bağımsız çalışır.
2. **Sıfır Bağımlılık Windows Bildirimleri (`src/notifier.py`):** `powershell.exe` üzerinden WinRT `ToastNotificationManager` (`NotifyIcon` fallback'li) ve `CREATE_NO_WINDOW` kullanıldı; metinler komut satırı yerine ortam değişkenleri (`AGY_NOTIFY_*`) ve XML kaçışı ile geçirilerek injection riski sıfırlandı.
3. **RFC-6455 & JSON-RPC 2.0 Sertleştirmesi (`src/cdp_client.py`, `src/mcp_stdio.py`):** `Sec-WebSocket-Accept` doğrulaması, HTTP `101` sonrası `leftover` frame tamponlaması, `16 MiB` frame sınırı, MCP sürüm müzakeresi (`SUPPORTED_PROTOCOL_VERSIONS`), yapısal JSON-RPC hata kodları ve safe-by-default `clean_scratch_cache` (`dry_run=true`) + MCP `annotations` eklendi.
4. **Rate-Limit & DOM Seçici Dayanıklılığı (`config.py`, `src/quota_client.py`, `src/ui_payload.py`):** `FORCE_REFRESH_COOLDOWN_SEC=5s` (tıklama ve RPC spam koruması), `WATCHER_CHECK_INTERVAL_SEC=20s` ve `AGY_TARGET_BAR_SELECTOR` + `findTargetBar()` fallback zinciri eklendi.

### v1.6.0 Güvenli Kurulum Akışı, MCP SEP-1303 Sertleştirme ve Tükenen Kota UX Kararları
1. **MCP SEP-1303 & Doğrulama Sertleştirmesi (`src/mcp_stdio.py`, `src/quota_client.py`, `src/notifier.py`):** MCP 2025-11-25 (SEP-1303) uyumlu `isError: true` girdi doğrulama hataları, katı boolean/sonlu sayı kontrolü, bilinmeyen argüman reddi, `clean_scratch_cache` için 24 saat varsayılan aktif oturum koruması, atomik `force_refresh` bekleme slotu, gizli (`height <= 0`) yedek bar filtrelemesi ve Windows `-EncodedCommand` bildirimi uygulandı.
2. **Şeffaf CDP Kurulum Onayı & Geri Alma (`install.sh`, `Makefile`, `scripts/disable-cdp.ps1`, `main.py`):** Etkileşimli kurulumda `[Y/n]` onay akışı, etkileşimsiz ortamlarda güvenli varsayılan (`--with-cdp` / `--no-cdp`), tek komutla kaldırma (`make disable-cdp` / `--disable-cdp-windows`) ve `mcp_config.json` otomatik `AGY_UI_INJECTION_ENABLED` senkronu eklendi.
3. **Tükenen Kota UX İyileştirmesi (`src/ui_payload.py`, `src/notifier.py`):** Aktif grup odaklı pulse (`0 < pct <= 15`, `PULSE_ALERT_THRESHOLD_PCT`), haftalık `0%` olan gruplar için soluk + kompakt görünüm, aktif `0%` için sabit kırmızı kenarlık ve tek seferlik `🛑 AI Quota Exhausted` masaüstü bildirimi eklendi.

---

### v1.7.0 Güncelleme Bildirimi ve Ajan ile Güncelleme Kararları
1. **Tek dış istek (`src/update_check.py`):** "Yerel kalma" kuralına tek istisna; lider süreç günde en fazla bir kez GitHub "latest release" adresine anonim GET atar (kota verisi, token veya kimlik yok). Sonuç çalışma dizinindeki JSON durum dosyasında tutulur; aynı sürüm için tek bildirim gider, başarısız kontrol bilinen sürümü silmez. `AGY_UPDATE_CHECK=false` ile kapanır.
2. **Ajan ile güncelleme (`src/self_update.py`, `update_server`):** Arkadaşlar elle `git pull` yapmıyor ama ajanlarına yaptırıyor; bu yüzden talimat döndüren bir araç yerine güncellemeyi kendisi yapan araç seçildi. Sadece `git fetch origin main` + `git merge --ff-only` (v1.10.0'dan beri Git dışı kurulumlarda doğrulanmış ZIP yolu da var); git deposu değilse, dal `main` değilse veya izlenen dosyada yerel değişiklik varsa hiçbir şeye dokunmadan reddeder. Çalışan süreç eski kodla devam ettiği için sonuç "Antigravity Desktop'ı yeniden başlatın" der. *(İlk sürümde Windows başlangıç `.vbs` dosyası da yenileniyordu; `v1.10.4`'ten beri `.vbs` diskte kalmışsa yalnızca uyarı verilir.)*
3. **Görünürlük:** Masaüstü bildirimi (mevcut `AGY_ENABLE_NOTIFICATIONS` anahtarına uyar), rozet ipucunda tek satır (`window.__AGY_UPDATE_NOTICE__`, rozet yüzü değişmez) ve `get_instance_status` alanları. Kullanıcıya gösterilen metin İngilizce ("update live-quota"); Türkçe istek araç açıklamasıyla eşleşir.

### v1.8.0 Antigravity 2.39+ Başlık Barı, 3 Kademeli Adaptif Rozet ve Python 3.10–3.15 CI Kararları
1. **Antigravity 2.39.0+ DOM Geçişi & Split View (`src/ui_payload.py`, Issue #6):** `[data-testid="title-menu-bar"]` kaldırıldığı için `[class*="@container/titlebar"]` ve `[class*="titlebar"]` yedek seçici zincirinin başına alındı; `attachBadgeToBar()` rozeti `pane-titlebar-toolbar` önüne yerleştirir. Split view açıkken `[data-testid="side-panel-drag-spacer"]` ekranda görünür (`isVisibleHeaderRect`), `>= 340px` ve `@container/titlebar`'dan genişse rozet sağ panel başlığına taşınır.
2. **3 Kademeli Adaptif Rozet (`src/ui_payload.py`):** Dar pencerelerde sohbet başlığının ezilmemesi için `ResizeObserver` ile `full` (tüm modeller + süreler) → `active_only` (yalnızca aktif model + süreler) → `compact` (yalnızca aktif model yüzdeleri) geçişi eklendi; tooltip her zaman tüm modelleri korur.
3. **Eksik Bar Koruması & Hızlı Başlangıç (`src/ui_watcher.py`, `main.py`, Issue #7):** Hedef bar yokken sahte `"OK"` ve 5 sn'lik zorlamalı bulut döngüsü yerine `NO_TARGET_BAR` / `WAITING_BAR` koruması ile `python -B main.py --dom-report` eklendi. `WATCHER_CHECK_INTERVAL_SEC` varsayılanı `20` → `5` saniyeye çekildi ve CDP başlangıçta henüz hazır değilken `2.0` sn hızlı yeniden deneme eklendi.

### v1.9.0 Windows Ergonomisi, UI İnce Ayarları ve Çekirdek Sertleştirme Kararları (PR #10, #11, #12)
1. **Çekirdek Güvenlik Sertleştirmesi (`src/scratch_cleaner.py`, `src/cdp_client.py`, `src/quota_client.py`):** `clean_scratch_cache()` POSIX symlink'lerini ve Windows NTFS directory junction / reparse point'lerini atlar (`os.walk(..., followlinks=False)`, `S_ISREG`). `cdp_evaluate()` WebSocket okuma döngüsüne toplam monotonik deadline ve sıkı `HTTP/... 101` durum satırı kontrolü eklendi; `_parse_quota_response()` `None`/non-dict/NaN/aralık dışı değerlere karşı korundu.
2. **Word-Boundary Model Eşleme & Kardeş Duyarlı Genişlik (`src/ui_payload.py`, `config.py`):** Fallback buton taraması `.includes('pro')` yerine `\bpro\b`, `\bgpt\b`, `\bcarbon\b` kelime sınırlarına geçirildi (`"Open Project"` / `"Approve"` / `"Profile"` yanlış eşleşmesi giderildi). `getAvailableBarWidth()` `flex-grow` spacer'ları dışlayarak görünür sol/sağ kardeş elemanların genişliğini de düşer; `config._env_int()` ASCII rakam ve `min_value` koruması uygular.
3. **Windows Tek Komutluk Kurulum & Fast-Path CDP (`src/discovery.py`, `src/logger.py`, `src/windows_setup.py`, `scripts/install.ps1`):** `diagnose_cdp_status()` sağlıklı `DevToolsActivePort` varken PowerShell CIM çağrısını atlayarak süreyi ~678 ms'den ~17 ms'ye düşürdü. `src/logger.py` `pythonw.exe` (`sys.stderr is None`) güvenliği ve döngüsel UTF-8 `AGY_LOG_FILE` (1 MB × 2) desteği kazandı; Linux `install.sh` ile eşdeğer `scripts/install.ps1` ve `--install-windows` eklendi.

### v1.9.1 Kota Kartı ve Yeniden Enjeksiyon Kararları
1. **Yerel `title` ipucu yerine kart (`src/ui_payload.py`):** Yerel ipucu orantılı yazı tipiyle düz metin gösterir, sütun hizalanamaz. Kart yalnızca üzerine gelince `document.body`'ye eklenir, `pointer-events: none` olduğu için tıklamayı engellemez. API'nin `description` cümleleri bilerek gösterilmez (tekrar ve ücretli plan yönlendirmesi).
   - **Revision (v1.10.0):** `pointer-events: none` kaldırıldı; kart artık metin seçilebilsin diye tıklanabilir (bkz. aşağıda v1.10.0, madde 3).
2. **Tüketim uyarısı eşiği:** Kısa geçmişten yapılan tahmin gürültülüydü (`%222/sa`, `~0 dk`); en az 5 dakikalık geçmiş ve "sıfırlanmadan önce bitecek" koşulu aranır.
3. **Yeniden enjeksiyonda rozet baştan kurulur:** Eski rozetin `onclick` kapanışı önceki `state`'e bağlı kalıp temizlenemeyen ikinci bir `updateCycle` döngüsü başlatıyordu. Eski sürümden kalmış bir döngü ancak Antigravity yeniden başlatılınca ölür.
4. **Git geçmişi yeniden yazılmamalı:** 2026-12-11'de `docs/` geçmişten silinince v1.7.0 döneminden kalma klonlarda `update_server` (`--ff-only`) çalışmaz oldu. Kurulumlar `main`'i takip ettiği için yayınlanmış geçmişe dokunulmaz.

### v1.9.2 Odak Kararı (PR #13)
1. **Kart `onfocus` ile değil `:focus-visible` ile açılır (`src/ui_payload.py`):** Rozet `tabIndex=0` olunca fare tıklaması odağı rozete taşır; pencereye dönüldüğünde tarayıcı `focus` olayını yeniden tetikler ve kart fare üzerinde değilken açılır. `onmousedown` içindeki `preventDefault()` odağı sohbet kutusunda tutar; kaldırılırsa tıklamadan sonra Space/Enter yazmak yerine kotayı yeniler.

### v1.10.0 Tek Tık Hibrit Güncelleme & Linux/UX Kararları (PR #15 + Düzeltmeler)
1. **Git + ZIP Hibrit Çekirdek (`src/self_update.py`):** PR #15'te eklenen güvenli tek tık güncelleme UI akışı (parametresiz `window.__AGY_UPDATE_REQUEST_SEQ__` sinyali + failover baseline + thread/process kilidi) hem `.git` kurulumlarında mevcut güvenli `git fetch` + `merge --ff-only` yolunu hem de Git dışı ZIP kurulumlarında allowlist'li HTTPS release arşivini (Zip-Slip/symlink/boyut limitli, POSIX `+x` izin korumalı, atomik `os.replace` + rollback) destekleyecek şekilde birleştirildi.
2. **Tek CDP Gidiş-Dönüşü ve Boşta Düşük Yük (`src/ui_watcher.py`):** Güncelleme varken her pencerede 2 ayrı WebSocket bağlantısı (`check_js` + `poll_req_js`) açmak yerine tek `cdp_evaluate` çağrısında JSON ile ikisi birden okunur; 1.5 sn hızlı döngü yalnızca aktif güncelleme (`state == "updating"`) sırasında çalışır, boşta 5 sn korunur. `--no-cdp` kullanıcıları için `maybe_notify_update()` korundu.
3. **Kopyalanabilir 1 sn Hover Kartı & Modüler `src/` Yapısı:** Hover kartı her zaman `pointer-events: auto` ve `user-select: text` ile açılır (metin seçilebilir/kopyalanabilir); fare ayrılınca `1 sn` daha görünür kalır, kart dışına tıklayınca veya `Escape` basınca anında kapanır. Büyüyen 3 modül (`ui_payload.py`, `self_update.py`, `discovery.py`), eski ZIP kurulumlarında dosya/klasör adı çakışması yaratmayacak şekilde `src/ui/` (gerçek `.js` dosyalarıyla), `src/update/` ve `src/detect/` alt paketlerine bölündü; eski üst seviye dosyalar ince uyumluluk/orkestrasyon katmanı olarak korundu.
   Revision (2026-12-30): fare ayrılınca kapanma gecikmesi `1 sn` -> `0.58 sn` (`CARD_HIDE_DELAY_MS = 580`), kullanıcı canlı pencerede 1.58, 1 ve 0.58'i deneyip seçti. Escape, dışarı tıklama ve pencere odağının kaybı yine hemen kapatır.

### Antigravity 2.41.1 Uyumluluk Kararları
1. **Varsayılan `@container/titlebar` & Split-View Önceliği (`config.py`, `src/ui/js/04_layout.js`):** Varsayılan `TARGET_BAR_SELECTOR` `[class*="@container/titlebar"]` yapıldığında `findTargetBar()` içinde birincil seçicinin doğrudan eşleşip split-view `side-panel-drag-spacer` kontrolünü atlamaması için varsayılan seçicide önce görünür/geniş `side-panel-drag-spacer`, özel `AGY_TARGET_BAR_SELECTOR` verildiğinde ise önce özel seçici değerlendirilir; eski `[data-testid="title-menu-bar"]` fallback listesinde korunur.
2. **`GetUserQuotaSummary` 404/501 Yedeği & Proto Zarf Ayrımı (`src/quota_client.py`, `src/ui/js/03_quota.js`, `src/ui/js/02_card.js`):** `language_server` ikilisinden doğrulanan yeni `GetUserQuotaSummaryResponse` yanıtı `summary` zarfıyla sarmalanır; `overageInfo` (`enabled`) dış zarfta, `bankedResets` ise `response` içindedir. Bağlantı/zaman aşımı hatalarında çift gecikme yaratmamak için `GetUserQuotaSummary` yedeği yalnızca HTTP `404`/`501` veya ConnectRPC `unimplemented` yanıtında tetiklenir ve başarılı olunca aktif yol olarak hatırlanır.

### v1.10.3 Split-Pane Kararlılığı, Yerleşik Tarayıcı Koruması ve CDP Hedef Filtresi (PR #22)
1. **Badge'den Bağımsız `side-panel-drag-spacer` Ölçümü & Çoklu Sohbet Barı (`src/ui/js/04_layout.js`, `src/ui/js/05_badge_lifecycle.js`):** Rozet `side-panel-drag-spacer` barına takılınca kendi genişliği + `margin-right: auto` + flex `gap` yüzünden `spacer`'ı daraltıp sol ↔ sağ ping-pong döngüsüne giriyordu. `effectiveSpacerWidth` artık rozetin genişliğini, yatay kenar boşluklarını ve ebeveyn flex/grid `gap`'ini ekleyerek (+`16px` histerezis) rozetin varlığından bağımsız ölçülür; `syncBadgeMarginRight` spacer yanında `marginRight: "4px"` uygular. Yan yana 2+ sohbet penceresinde `queryWidestBar()` görünür (`isVisibleHeaderRect`) ve en geniş `@container/titlebar`'ı seçer; özel `AGY_TARGET_BAR_SELECTOR` ilk DOM eşleşmesini korur.
2. **Yerleşik Tarayıcı `WebContentsView` Katmanı (`src/ui/js/02_card.js`):** Electron'un `[data-testid="builtin-browser-pane"]` bileşeni native `WebContentsView` olduğundan herhangi bir HTML `z-index`'inin üstünde çizilir ve hover kartını keser. `getBrowserOcclusionRight()` görünür ve çakışan tarayıcı paneli varken kartı ve güncelleme baloncuğunu `pane.left - 8` soluna clamp eder (dar sol panellerde `maxWidth` + `overflowX: auto` ile).
3. **Sıkı CDP Hedef Filtresi (`src/detect/cdp.py`):** Yerleşik tarayıcıda açılan dış web sayfaları (`https://www.google.com/`) ve yerel dev sunucuları (`http://127.0.0.1:4175/`) da CDP `/json/list` içinde `type: "page"` olarak listelenir. `_is_antigravity_app_target()` yalnızca loopback (`127.0.0.1`/`localhost`/`::1`) veya `file:`/`vscode-file:` URL'ine sahip ve başlığında `antigravity` geçen gerçek pencere hedeflerini kabul eder; bozuk URL'lerde `ValueError` yakalanır.

### Antigravity CLI Yerleşik Kota Göstergesi (2026-12-22)
- **Durum:** Google, [`antigravity-cli#46`](https://github.com/google-antigravity/antigravity-cli/issues/46) issue'sunu "implemented" diyerek kapattı. CLI artık kotayı kendisi gösteriyor: `/usage` / `/quota` veya `agy usage` (v1.5.22+), `/config` → **Usage Indicators** ile canlı model kotası, sıfırlanma zamanı ve context window (v1.5.28+); önerilen sürüm v1.6.2.
- **Bu proje için anlamı:** Duyuru yalnızca **CLI** içindir; Antigravity **Desktop** başlık barında yerleşik kota göstergesinden söz edilmiyor, rozetin varlık sebebi sürüyor.
- **İleride bakılacak:** CLI'ın bu veriyi hangi yerel RPC / uç noktadan aldığı incelenirse `src/quota_client.py` için resmi ve daha kararlı bir alternatif veri kaynağı veya yanıt şeması doğrulaması olabilir. Desktop ileride yerleşik gösterge eklerse rozet varsayılanının yeniden değerlendirilmesi gerekir.

### Antigravity 2.43.0 Hazırlık Kararları (PR #26 & PR #27, 2026-12-24)
1. **`Extra` / `Extra High` Soneki ve i18n Seçici İzolasyonu (`src/ui/js/03_quota.js`):** Antigravity 2.43.0'da eklenen 4. düşünme seviyesi (`Extra` / `Extra High`) ve yerelleştirme başlangıcı nedeniyle `stripTrailingSentence()` önce `. ...` ve CJK `。...` ek cümlelerini keser; iki nokta (`:` / `：`) varsa yalnızca son iki noktadan sonraki model bölümü eşleştirilir, böylece yerelleştirilmiş önekteki kelimeler (`pro`, `flash` vb.) `btn.innerText` yedeğini ezemez.
2. **Otomatik Light/Dark Tema Uyumu (`src/ui/js/01_state.js`, `02_card.js`, `05_badge_lifecycle.js`):** `/theme` özel tema eklentileri ve açık tema preset'leri için `detectLightTheme(bar)` önce `documentElement`/`body` tema sınıflarını (`theme-light`, `data-theme`, `colorScheme`), sonuçsuzsa `getComputedStyle` üzerinden opak arka plan parlaklığını (`> 150`) kontrol eder; eski minimal mock'larda güvenle koyu temaya (`false`) düşer. Koyu tema renkleri birebir korunurken açık temada yüksek kontrastlı palet ve WCAG uyumlu yüzde renkleri (`#15803d`, `#a16207`, `#dc2626`) uygulanır; `config.py` içindeki özel `COLOR_*` renkleri bozulmaz.

---

## 2. Denenip Vazgeçilen Yollar (Discarded Approaches)

1. **Statik CDP Portu Tanımlama:**
   - *Denenen:* `localhost:41943` gibi bir portu sabitlemek.
   - *Neden Elendi:* Antigravity Desktop kapatılıp yeniden açıldığında Chromium tabanı rastgele yeni bir boş porta (`34235`, `46557` vb.) bağlanır. Statik port `Connection refused (Errno 111)` hatasıyla çöktü. `~/.config/Antigravity/DevToolsActivePort` dosyasını dinamik okuyan `src/discovery.py` yazıldı.
2. **Boş `{}` İstek Gövdesi ile Kota Çekme:**
   - *Denenen:* `/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary` RPC'sine `{}` göndermek.
   - *Neden Elendi:* Dil sunucusu arka planda kendi önbelleğini tuttuğu için kullanıcı rozete tıkladığında buluttan güncel kotayı çekmiyordu; eski sayılar görünüyordu. `language_server` ikili dosyası tersine mühendislikle incelenerek `{ forceRefresh: true }` bayrağı keşfedildi ve uygulandı.
3. **Resmi Python `mcp` SDK (`FastMCP`):**
   - *Denenen:* Resmi paketle MCP sunucusu ayağa kaldırmak.
   - *Neden Elendi:* Sadece stdio üzerinden konuşmak için bile 28 harici paket (`starlette`, `uvicorn`, `anyio` vb.) belleğe yüklendi, başlangıç süresi 455 ms'ye fırladı. Saf Python `stdio` döngüsüne geçildi.
4. **Geniş ve Sağa Yaslı Rozet:**
   - *Denenen:* 513px genişliğinde, model isimlerini uzun yazan ve sağa yaslanan rozet.
   - *Neden Elendi:* Pencerenin arama kutusu ve pencere kontrolleriyle çakıştı. Sola yaslandı, isimler kısaltıldı (`⚡G:`, `Ar:`, `C:`), dinamik geri sayım eklendi ve genişlik ~400px'e çekildi.

5. **Bağımsız Windows Startup `.vbs` ve `--watch-only` Arka Plan Süreci (`v1.10.4`'te kaldırıldı):**
   - *Denenen:* Windows oturum açılışında `pythonw.exe -B main.py --watch-only` başlatan `scripts/install-windows-startup.cmd` / `-WithStartup` `.vbs` başlatıcısı.
   - *Neden Elendi:* Standart bir stdio MCP sunucusunun yaşam döngüsü yalnızca host (Antigravity Desktop) tarafından yönetilmelidir. Bağımsız `pythonw.exe` süreci Antigravity kapatıldığında dahi RAM'de kalıp `LeaderLock`'ı tuttuğu için güncelleme sonrası eski kodun yeni açılan pencerelere tekrar enjekte edilmesine yol açtı ve kurulum ajanlarının kafasını karıştırdı. Tamamen kaldırıldı; `--install-windows` eski `.vbs` dosyasını otomatik siler, `update_server` ise diskte varsa uyarır.

---

## 3. Doğrulanmış Sistem Sınırları ve Eşikler (Verified Constraints)

- **Soğuk Başlangıç Gecikmesi:** `~55-70 ms` (Bizzat `make test` ile ölçüldü).
- **Rozet Boyutları:** Tam modda `~325–400 px` genişlik, `24.0 px` yükseklik; daralan başlık barında kardeş eleman genişliğine göre otomatik `full` → `active_only` → `compact` geçişi yapar.
- **Yoklama (Polling) Eşiği:**
  - Ağdan kota çekme (`BROWSER_FETCH_INTERVAL_MS`): `60.000 ms` (alt sınır `1.000 ms`, `10 sn` `AbortController` zaman aşımı).
  - DOM geri sayım render döngüsü: `5.000 ms` (Ağ isteği yapmadan sadece yerel süreyi akıtır).
  - Lider izleyici kontrol sıklığı (`WATCHER_CHECK_INTERVAL_SEC`): `5 saniye` (CDP başlangıçta henüz hazır değilken `2.0 saniye` hızlı yeniden deneme).
  - Zorlamalı bulut yenileme bekleme süresi (`FORCE_REFRESH_COOLDOWN_SEC`): `5 saniye` (hem tarayıcı rozeti tıklamasında hem `fetch_live_quota(force_refresh=True)` çağrılarında rate-limit koruması).
  - Lider masaüstü bildirim yoklaması (`WATCHER_NOTIFY_INTERVAL_SEC`): `120 saniye` (`cdp_active=True` iken yerel önbellekten okur; `UI_Injection_Enabled=False` iken CDP'ye dokunmadan bağımsız çalışır).
- **Zaman Aşımı (Timeout):** Yerel socket ve HTTP bağlantıları için `2.0 saniye`.
- **Uç Nokta Taraması (v1.11.3):** Toplam bütçe `5 x` istek zaman aşımı; keşif ve önbellek denemesi dışındadır, yani kesin üst sınır değildir. Takılan portlar sağlam porta sıra bırakmasın diye önce tüm portlarda `http`, sonra `https` denenir. Reddedilen bağlantı, zaman aşımı ve `401/403` aynı çağrıda tekrar denenmez.
- **Güncel Değil Eşiği (v1.11.3):** `max(2.5 x POLL_MS, 30 sn)`. Tek başarısız sorgu tolere edilir, başarısız tıklama hemen işaretlenir. Sunucunun kendi eski önbelleğini başarıyla döndürmesi algılanmaz.
- **CDP Log Uyarısı (v1.11.3):** Aynı neden `60 sn` sürerse bir kez. Debug bayrağı açıkken "sayfa yok" pencerenin kapalı olması demektir, uyarılmaz.
- **Log Portları (v1.11.3):** Eski loglardaki portlar yalnız OS port tablosu hiç okunamazsa (ya da boşsa) kullanılır.

---

## 4. Platform Gariplikleri ve Tuzaklar (Quirks & Gotchas)

1. **Stdout İzolasyonu (JSON-RPC 2.0 Kuralı):**
   - MCP `stdio` protokolünde `stdout` akışı yalnızca ve yalnızca geçerli JSON-RPC mesajlarına ayrılmıştır.
   - Eğer koddaki herhangi bir `print()` veya üçüncü parti kütüphane uyarısı `stdout`'a sızarsa MCP istemcisi (Antigravity) JSON parse hatası verir ve bağlantıyı koparır.
   - **Emniyet:** `src/logger.py` modülü yalnızca `sys.stderr` (ve isteğe bağlı döngüsel UTF-8 `AGY_LOG_FILE`) akışına yazar; Windows `pythonw.exe` altında `sys.stderr is None` olduğunda `NullHandler` kullanır, `stdout` akışına asla dokunmaz.
2. **CSRF Token Zorunluluğu:**
   - `language_server` ConnectRPC isteklerinde `X-Codeium-Csrf-Token` başlığını zorunlu kılar.
   - Bu token süreç komut satırı argümanlarından (`--csrf_token=...`) veya tarayıcı içi `window.__APP_CONFIG__.csrfToken` nesnesinden okunmalıdır.
   - **Revizyon (v1.11.1, Issue #28):** Pencere yeniden yüklenince sunucu sayfaya boş `csrfToken` veriyor (`2.42.0`'da canlı doğrulandı, `2.43.1` için katkıcı bildirdi); Antigravity `localStorage["agy_session_csrf_token"]` yedeğine düşüyor. Keşif sırası: `__APP_CONFIG__` -> `localStorage` -> `#t=` (yalnız Python; rozet tek kullanımlık `#t=` değerini göndermez). `document.cookie` eklenmedi: canlı pencerede çerez görülmedi (katkıcı).
   - **Revizyon (çok pencere, Issue #28):** Tek değer seçilmiyor; tüm pencerelerin farklı adayları bu sırayla dönüyor ve her biri ayrı uç nokta oluyor. Hangisinin geçerli olduğunu yalnız RPC bilir; `quota_client` yanıt vereni önbelleğe alır. Rozete `401` tekrar denemesi eklenmedi: sayfa içi eskimiş token hiç gözlenmedi.
   - **Revizyon (v1.11.4):** Sayfa portu o `language_server` portlarından biri olan pencerelerin adayları önce denenir, sonra diğerleri; her grup içinde sıra aynıdır. Hiçbir aday elenmez.
3. **Wayland & HiDPI Ölçekleme (devicePixelRatio):**
   - KDE Plasma 6 Wayland fractional scaling altında (örneğin `%125` veya `%132.5`) sabit piksel kenar boşlukları taşma yapabilir.
   - Bu nedenle rozet kapsülü `clamp(6px, 1vw, 12px)` ve `flex-shrink: 0` adaptif CSS kurallarıyla donatıldı.
4. **Antigravity 2.33.0+ Opt-In CDP Değişikliği (`--remote-debugging-port=0`):**
   - `2.31.0` ve `2.32.1` sürümlerindeki `app.asar` (`dist/main.js`), açılışta otomatik olarak `app.commandLine.appendSwitch('remote-debugging-port', '0')` ekliyordu.
   - `2.33.0` (2026-11-19) güncellemesiyle Google bu varsayılanı kaldırdı; bayrak verilmeden açıldığında `removeStaleActivePortFile()` ile `~/.config/Antigravity/DevToolsActivePort` dosyasını aktif olarak silmeye başladı (`dist/main.js`). Ayrıca bayrak verildiğinde `language_server` ortamına `AGY_BROWSER_ACTIVE_PORT_FILE` aktarıyor.
   - **Karar:** `sudo` gerektiren sistem dizinine (`/usr/share/applications/`) dokunmak veya paket güncellemelerinde ezilecek `app.asar` yaması yapmak yerine, XDG standardı `~/.local/share/applications/antigravity.desktop` + `~/.local/bin/antigravity` kullanıcı-seviyesi launcher override yaklaşımı seçildi. Böylece sonraki `pacman`/`yay` güncellemelerinde dahi CDP açık kalır.
   - **Revision (2026-12-26):** Son cümle her zaman doğru değil. Kullanıcı girdisi sistem girdisini yalnızca dosya adı aynıysa ezer. Antigravity `2.42.0` ikilinin adını `antigravity-app` yaptı; AUR `antigravity 2.42.0-1` paketi de menü girdisini `antigravity-app.desktop` adıyla kurdu. Eski `antigravity.desktop` override'ı boşa düştü, uygulama CDP'siz açıldı ve süreç taraması "çalışmıyor" dedi. `install.sh` artık iki adı da işler (`DESKTOP_NAMES`), eskisini silmeden `NoDisplay=true` ile gizler (sabitlenmiş simge bozulmasın). Paket yükseltme veya düşürmeden sonra `make enable-cdp` yeniden çalıştırılmalıdır (`update_server` `install.sh` çağırmaz; sürüm notunda söylenmeli). Yeni bir ad değişikliğinde ilk bakılacak yer: `pacman -Ql antigravity`.
5. **Antigravity 2.39.0+ Off-Screen `side-panel-drag-spacer` Tuzağı:**
   - Yan panel kapalı olsa bile `[data-testid="side-panel-drag-spacer"]` DOM içinde ekran dışında (`x > window.innerWidth`) kalmaya devam eder. `isVisibleHeaderRect()` ile görünürlük ve viewport sınırları (`rect.left >= 0 && rect.right <= vw + 2`) kontrol edilmeden split-view hedeflemesi yapılırsa rozet ekran dışına yerleşir.
6. **Windows `pythonw.exe` ve NTFS Directory Junction Tuzağı:**
   - `pythonw.exe` altında `sys.stderr` değeri `None` olduğu için standart `StreamHandler(sys.stderr)` sessizce hata verebilir veya logları yutabilir (`src/logger.py` koruması eklendi). Ayrıca Windows'ta `Path.is_symlink()` NTFS directory junction'lar için `False` döndürdüğünden `src/scratch_cleaner.py` içinde `os.path.isjunction` ve `st_reparse_tag` / `FILE_ATTRIBUTE_REPARSE_POINT` kontrolü zorunludur.
7. **Antigravity 2.39+ Log'larda Token Maskeleme:**
   - `main.log` içindeki Hub URL'si artık `#t=REDACTED` yazar; log yedeği yalnızca port verir. (Revizyon v1.11.3: bu port da yalnız port tablosu okunamıyorsa kullanılır.) Uygulama açık ama penceresi kapalıyken yeni bir süreç token okuyamaz (CDP sayfası yok), kota ancak pencere açılınca alınır. Daha önce bağlanmış süreç önbellekteki uç noktayla çalışmaya devam eder.

---

## 5. Sahadan Süzülen İlkeler (Lessons Learned & Heuristics)

- **Tahminle Koda Girme:** Emin olmadığın API parametrelerini tahmin etmek yerine doğrudan ikili dosyayı veya protokolü incele (`strings /opt/Antigravity/resources/bin/language_server`).
- **Idempotency Şarttır:** Tarayıcıya enjekte edilen her script, kendisinden önce çalışan zamanlayıcıları (`clearInterval`), bekleyen `requestAnimationFrame` yeniden bağlama isteklerini (`reattachFrameId` üzerinden `cancelAnimationFrame`) ve gözlemcileri (`disconnect`) temizlemelidir. `MutationObserver` yalnızca `requestAnimationFrame` ile debounce edilerek çalışmalı; asla çift döngü veya hafıza sızıntısı bırakılamaz. Olay işleyicileri de eski `state`'e bağlı kalır; önceki rozet elemanı yeniden kullanılmaz, kaldırılır.
- **Her Değişiklik Canlı Kanıtla Kapanır:** Kod yazıldıktan sonra mutlaka `make verify` koşturulmalı ve açık Antigravity penceresindeki DOM durumu CDP ile kontrol edilmelidir.

---

## 6. Açık Kaynak Güvenlik ve Katalog Uyumluluğu (Ecosystem & Catalog Compliance)

- **HOL Plugin Scanner & Açık Kaynak Standartları:**
  - Proje `awesome-ai-plugins` (1.000+ ⭐) kataloğuna eklenirken otomatik CI/CD güvenlik taramasından geçirildi.
  - Zero-dependency (sıfır harici paket) prensibine sahip projelerde dahi otomatik araçların denetim yapabilmesi için şu standart dosyaların bulunması zorunludur:
    1. `LICENSE`: Açık lisans şeffaflığı (MIT).
    2. `SECURITY.md`: Sorumlu güvenlik açığı bildirim kanalı (`info@mefamex.com`).
    3. `.github/dependabot.yml`: GitHub Actions adımlarının güvenlik güncellemelerini takip etmek için.
    4. `pyproject.toml` & `requirements.lock`: Standart Python paket indeksleme (PEP 621) ve sıfır bağımlılıklı deterministik lockfile (scanner'ın `DEPENDENCY_LOCKFILE_MISSING` kuralını 100/100 ile karşılar).
    5. `.github/workflows/scanner.yml`: Repoda her push ve PR'da HOL Plugin Scanner'ı (SHA-40 ile pinli actions) koşturan resmi CI iş akışı.
  - Bu standartlar tamamlandıktan sonra yerel ve CI katalog tarayıcısında skorumuz **100/100 (A+ Excellent)** tam puana ulaşmıştır (Security: 16/16, Operational Security: 20/20, Best Practices: 6/6, Code Quality: 10/10).

---

## 7. Git & Commit Standartları

Commit kuralları: https://github.com/Mefamex/mfmx-project-conventions/blob/main/docs/standards/GIT_STANDARDS.md adresinden okunabilir.
