# TODO.DONE — antigravity-desktop-live-quota-mcp

> **Kayıt Mantığı:** Tamamlanan tüm adımlar zaman damgalı olarak, en son yapılan iş en yukarıda (ters kronolojik) olacak şekilde arşivlenir.

---

### [2026-12-12 20:50] - 40. v1.9.0 Windows Kurulumu, CDP Fast-Path, UI İyileştirmeleri ve Güvenlik Sertleştirmesi (PR #10, #11, #12)
- **Güvenlik Sertleştirmesi (`src/scratch_cleaner.py`, `src/cdp_client.py`, `src/quota_client.py`, PR #12):**
  - `clean_scratch_cache()` POSIX symlink'leri ve Windows NTFS directory junction / reparse point'lerini atlayacak şekilde (`os.walk(..., followlinks=False)`, `S_ISREG`) sertleştirildi.
  - `cdp_evaluate()` WebSocket okuma döngüsüne toplam monotonik zaman aşımı (`deadline`) ve sıkı `HTTP/... 101` durum satırı doğrulaması eklendi.
  - `_parse_quota_response()` beklenmeyen `None`/non-dict/NaN/aralık dışı değerlere karşı defensive parsing ve `[0.0, 1.0]` clamping ile korundu.
- **UI & Konfigürasyon Hata Düzeltmeleri (`src/ui_payload.py`, `config.py`, `scripts/*-cdp.ps1`, Issue #8, PR #10):**
  - `detectActiveModelGroup()` fallback taraması kelime sınırı regex'ine (`\bpro\b`, `\bgpt\b`, `\bcarbon\b`) geçirilerek `"Open Project"` / `"Approve"` / `"Profile"` butonlarının yanlışlıkla Gemini'yi aktif işaretlemesi önlendi.
  - `getAvailableBarWidth()` `flex-grow` spacer'ları dışlayarak görünür sol/sağ kardeş elemanların genişliğini de düşecek şekilde geliştirildi; `fetchQuotaFromLocalServer()` için 10 sn `AbortController` zaman aşımı ve `MutationObserver` erken dönüşü eklendi.
  - `config._env_int()` ASCII rakam ve alt sınır (`min_value`) koruması kazandı; Windows CDP scriptlerine `CommonStartMenu`, uninstaller filtresi ve non-elevated hata toleransı eklendi.
- **Windows Ergonomi & Tek Komutluk Kurulum (`src/discovery.py`, `src/logger.py`, `src/self_update.py`, `src/windows_setup.py`, `scripts/install.ps1`, Issue #9, PR #11):**
  - `diagnose_cdp_status()` sağlıklı `DevToolsActivePort` durumunda PowerShell CIM sürecini atlayan fast-path kazandı (~678ms → ~17ms).
  - `src/logger.py` `pythonw.exe` (`sys.stderr is None`) güvenliği ve döngüsel UTF-8 `AGY_LOG_FILE` desteği kazandı.
  - Tek komutluk Windows kurulumu (`scripts/install.ps1` & `python -B main.py --install-windows`) eklendi; `update_server` mevcut arka plan `--watch-only` PID uyarısı ve `PYTHONW_PATH` çözümü kazandı.
- **Doğrulama:** `make verify` (`101` birim testi + `8/8` entegrasyon aşaması) ve `verify_all.py --strict-cdp` -> `ALL_OK` (`v1.9.0`).

---

### [2026-12-11 01:40] - 39. v1.8.0 Antigravity 2.39.0 Desteği, Adaptif Rozet & Python 3.10–3.15 CI
- **Antigravity 2.39.0 Başlık Barı & Split View (`src/ui_payload.py`, Issue #6):**
  - `[data-testid="title-menu-bar"]` kaldırıldığı için `FALLBACK_BAR_SELECTORS` başına `[class*="@container/titlebar"]` / `[class*="titlebar"]` eklendi ve `attachBadgeToBar()` ile `[data-testid="pane-titlebar-toolbar"]` önüne `insertBefore` yerleştirildi.
  - Split view açıkken `[data-testid="side-panel-drag-spacer"]` ekranda görünür, `>= 340px` ve `@container/titlebar`'dan genişse rozet sağ panel başlığına taşınıyor; dar konuşma başlığının ezilmesi önlendi.
- **3 Kademeli Adaptif Rozet (`src/ui_payload.py`):**
  - `ResizeObserver` + `getAvailableBarWidth` ile `>= 820px` tam görünüm (`full`), `480–819px` yalnızca aktif model + süreler (`active_only`), `< 480px` yalnızca aktif model kompakt (`compact`) moduna otomatik geçiyor; tooltip her zaman tüm modelleri koruyor.
- **Eksik Bar Koruması & Tanı (`src/ui_payload.py`, `src/ui_watcher.py`, `main.py`, Issue #7):**
  - Başlık barı bulunamadığında sahte `"OK"` ve 5 sn'lik zorlamalı bulut döngüsü yerine `NO_TARGET_BAR` / `WAITING_BAR` koruması, tek seferlik uyarı, `ui_badge_status` (`bar_missing`, `badge_mounted`, `app_version`) ve `python -B main.py --dom-report` eklendi.
- **Watcher Başlangıç Hızı (`config.py`, `src/ui_watcher.py`):**
  - `AGY_WATCHER_CHECK_SEC` varsayılanı `20` → `5` saniyeye çekildi; CDP başlangıçta henüz hazır değilken `2.0` sn hızlı yeniden deneme eklendi.
- **Python 3.10–3.15, CI & Temizlik (`pyproject.toml`, `.github/workflows/tests.yml`, `assets/preview.png`):**
  - `pyproject.toml` ve GitHub Actions CI matrisi Linux + Windows için Python `3.10`–`3.15` aralığına genişletildi, tüm `test_*.py` modülleri CI'a bağlandı, Windows Node.js `WinError 206` (`stdin`) düzeltmesi yapıldı.
  - `docs/` klasörü çalışma ağacından ve git geçmişinden temizlendi, `assets/preview.png` Antigravity 2.39.0 üzerinden güncellendi, Issue #6 ve #7 kapatıldı.
- **Doğrulama:** `make verify` (`79` birim testi + `8/8` entegrasyon aşaması) ve GitHub Actions `12/12` job -> `ALL_OK` (`v1.8.0`).

---

### [2026-12-06 09:30] - 38. v1.7.0 Güncelleme Bildirimi ve Ajan ile Güncelleme
- **Sürüm kontrolü (`src/update_check.py`, `config.py`):** Lider süreç günde bir kez GitHub'da son sürüme anonim olarak bakar; durum dosyası, sürüm başına tek bildirim, `AGY_UPDATE_CHECK` ile kapatma.
- **Görünürlük (`src/ui_watcher.py`, `src/ui_payload.py`, `src/mcp_stdio.py`):** Masaüstü bildirimi, rozet ipucu satırı ve `get_instance_status` içinde `latest_version` / `update_available`.
- **`update_server` aracı (`src/self_update.py`):** "live-quota güncelle" denince güvenli `git pull --ff-only`; git deposu değilse, `main` dışındaysa veya yerel değişiklik varsa reddeder; Windows başlangıç dosyasını yeniler.
- **Belgeler:** README/README.tr "Güncelleme" bölümü, SECURITY.md dış istek bölümü, AGENTS.md yerel kalma kuralı, NOTES.md kararları.
- **Doğrulama:** `make verify` -> `ALL_OK` (`v1.7.0`).

---

### [2026-12-06 08:30] - 37. v1.6.2 Denetim Düzeltmeleri ve M8ven Rozeti
- **Windows sessiz başlangıç (`main.py`, `src/mcp_stdio.py`, `scripts/install-windows-startup.cmd`):** `--watch-only` modu eklendi; `pythonw.exe` ile `sys.stdin is None` olduğunda MCP döngüsü çökmeden çıkıyor ve başlangıç betiği bu modu kullanıyor.
- **Log keşfi (`src/discovery.py`):** `_extract_from_logs()` artık en eski değil en yeni oturumun token ve portunu seçiyor.
- **Windows performansı (`src/discovery.py`):** `diagnose_cdp_status()` süreç bilgisini PowerShell ile 3 yerine 1 kez sorguluyor.
- **Windows kod sayfası (`src/discovery.py`, `src/windows_setup.py`, `scripts/*-cdp.ps1`):** PowerShell çıktısı UTF-8'e zorlandı; Türkçe karakterli yollar artık kaybolmuyor.
- **Güvenlik (`src/cdp_client.py`, `src/discovery.py`):** CDP WebSocket ve `AGY_BROWSER_WS_URL` için loopback dışı host reddediliyor.
- **Temizlik (`src/scratch_cleaner.py`, `Makefile`, `AGENTS.md`):** Silme sayaçları ve klasör listesi düzeltildi, kullanılmayan importlar kaldırıldı, `delCache` `.lock.pid` dosyasını da siliyor, `AGENTS.md` sabit adı `SERVER_VERSION` olarak düzeltildi.
- **README:** İki README'ye M8ven Trust Index rozeti eklendi; `README.tr.md`'ye İngilizce README'deki rozet satırı eklendi.
- **Doğrulama:** `make verify` (42/42 birim testi + 8/8 entegrasyon aşaması) -> `ALL_OK` (`v1.6.2`).

---

### [2026-12-03 23:02] — 36. AGENTS.md & Windows v1.6.1 Düzeltmeleri (Issue #5)
- **Ajan Kılavuzu (`AGENTS.md`):** Yapay zekâ ajanları için proje kuralları ve kurulum/kullanım sırasında karşılaşılan hata veya geliştirme önerileri için GitHub Issue bildirim rehberi İngilizce olarak eklendi (`README.md` ve `README.tr.md` belge haritasına işlendi).
- **Windows MCP Stdio UTF-8 / `cp1254` Çökme Düzeltmesi (`src/mcp_stdio.py`, `main.py`):** `configure_utf8_stdio()` ile `stdin`/`stdout`/`stderr` UTF-8'e zorlandı (`stdout` `newline="\n"`) ve `_write_jsonrpc` içinde `ensure_ascii=True` ile ikinci savunma katmanı eklendi; `TOOLS_SCHEMA` içindeki em-dash (`—`) ve emojilerin Windows yerel kod sayfalarında (`cp1254`) geçersiz bayt (`\x97`) veya `UnicodeEncodeError` üretmesi engellendi.
- **Windows Testlerde `WinError 206` Düzeltmesi (`tests/test_windows_and_v234.py`, `tests/verify_all.py`):** Tüm headless Node.js testleri uzun JS payload'ını komut satırı argümanı (`node -e ...`) yerine UTF-8 `stdin` (`node -`) üzerinden iletecek şekilde güncellendi.
- **Windows Zorunlu Kilit (`msvcrt.locking`) PID Okuma Düzeltmesi (`src/lock.py`, `tests/verify_all.py`):** `LeaderLock`, kilitli `lock_path` yanında kilitsiz `.pid` sidecar dosyası (`self.pid_path`) yazar ve `read_holder_pid()` Windows'ta `WinError 33` (`PermissionError`) alındığında `.pid` dosyasına düşer; `verify_all.py` UTF-8 subprocess/konsol ve bekleme döngüleriyle sağlamlaştırıldı.
- **Doğrulama:** `make verify` (36/36 birim testi + 8/8 entegrasyon aşaması) ve `--strict-cdp` -> `ALL_OK` (`v1.6.1`).

---

### [2026-12-03 00:11] — 35. Tükenen Kota UX İyileştirmesi (Aktif Grup Odaklı Pulse, Soluk/Kompakt Gösterim ve Tek Seferlik Bildirim)
- **Aktif Grup Odaklı Pulse & Sakin Tükenme Gösterimi (`src/ui_payload.py`):**
  - Kritik yanıp sönme (pulse) efekti artık yalnızca aktif seçili model grubunun (veya aktif grup belirsizse haftalık `0%` olmamış grupların) `0 < pct <= PULSE_THRESHOLD` (bitmek üzere) kotaları için tetikleniyor; pasif veya `0%` olmuş gruplar barı günlerce yanıp söndürmüyor.
  - Haftalık kotası `0%` olan gruplar (ör. Claude/GPT) soluk (`opacity: 0.45`) ve kompakt (yalnızca haftalık sıfırlanma süresi, anlamsız `5h` gizli) görünüyor; aktif seçili model `0%` ise yanıp sönme yerine sabit kırmızı kenarlık gösteriliyor.
- **Tek Seferlik Tükenme Bildirimi (`src/notifier.py`):**
  - `QuotaNotifier` içine `exhausted_notified` takibi eklendi: `0%` olan havuz için tek seferlik `🛑 AI Quota Exhausted` bildirimi gönderilip kota `> 0%` olana kadar susturuluyor; aynı grupta `weekly=0` iken `5h=0` için çift bildirim atılmıyor.
- **Testler (`tests/test_windows_and_v234.py`):** A1–A8 (Node.js headless DOM) ve B1–B5 (Python `QuotaNotifier`) senaryo testleri eklendi.
- **Sürüm & Dokümantasyon (`v1.6.0`):** `v1.6.0` sürümü yayınlandı; `README.md`, `README.tr.md`, `NOTES.md`, `SECURITY.md`, `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json` ve `tests/verify_all.py` tam senkronize edildi (`AGY_TARGET_BAR_SELECTOR`, `0 < pct <= 15` eşiği ve yeni UX özellikleri dahil).

---

### [2026-12-02 23:51] — 34. Şeffaf CDP Onay Akışı ve Geri Alma (`disable-cdp`)
- **Etkileşimli Kurulum, Otomatik `mcp_config.json` Senkronu & Güvenli Non-Interactive Varsayılan (`install.sh`):**
  - `install.sh` kurulum sırasında yerel `127.0.0.1` CDP dengesini ve gerçekçi yerel tehdit modeli bağlamını açıklayan bilgilendirme notu gösterir ve etkileşimli terminalde `[Y/n]` onayı sorar (Enter = canlı rozet dahil kurulum, `n` = sadece MCP + masaüstü bildirimleri).
  - Etkileşimsiz (non-interactive) kabuklarda sessizce CDP açılmaz; otomasyon için `--with-cdp` ve `--no-cdp` (`--no-cdp-launcher` alias) bayrakları eklendi.
  - `--disable-cdp` bayrağı ve `Makefile`'a `make disable-cdp` hedefi eklendi (MCP kaydına dokunmadan yalnızca marker'lı `.desktop` ve `~/.local/bin/antigravity` wrapper'ını temizler, varsa `.bak` yedeğini geri yükler).
  - `sync_mcp_ui_injection()` ile CDP kapatıldığında (`n`, `--no-cdp`, `--disable-cdp`, non-interactive) `mcp_config.json` içine `AGY_UI_INJECTION_ENABLED=false` otomatik yazılır (mevcut kullanıcı env değişkenleri korunur); `--with-cdp` / `make enable-cdp` çalıştırıldığında geri açılır.
- **Aktif Oturum Koruması (`src/mcp_stdio.py`):**
  - `clean_scratch_cache` MCP aracında `older_than_hours` varsayılanı `0` → `24` saate çıkarılarak aktif oturumların ara çıktılarının kazara silinmesi önlendi.
- **Windows CDP Geri Alma (`scripts/disable-cdp.ps1`, `scripts/enable-cdp.ps1`, `src/windows_setup.py`, `main.py`):**
  - Windows `.lnk` kısayollarındaki `--remote-debugging-port` bayrağını yanındaki diğer bayraklara dokunmadan (`(?:=\S+|\s+\d+)?`, `$scArgs`) temizleyen `scripts/disable-cdp.ps1` ve `python -B main.py --disable-cdp-windows` eklendi.
- **Dokümantasyon & Testler:** `README.md`, `README.tr.md`, `SECURITY.md` güncellendi; izole `HOME` üzerinde `install.sh` (`--with-cdp`, `--no-cdp`, `--disable-cdp`, non-interactive) ve `disable_cdp_windows` testleri eklendi.

---

### [2026-12-02 23:25] — 33. v1.5.0 Sonrası Öz-İnceleme Düzeltmeleri
- **MCP Hata Semantiği (`src/mcp_stdio.py`):** MCP 2025-11-25 (SEP-1303) gereği argüman doğrulama hataları artık JSON-RPC `-32602` yerine `isError: true` tool sonucu olarak dönüyor (model hatayı görüp düzeltebilir); bilinmeyen tool adı ise `-32602` protokol hatası. Boolean argümanlar sıkı tip kontrollü (`"false"`/`""`/`0` gibi boolean dışı değerler artık sessizce `bool()` ile dönüştürülemiyor), şemada olmayan argümanlar reddediliyor, `older_than_hours` için `NaN`/`inf`/`bool` engellendi.
- **Rate-Limit Doğruluğu (`src/quota_client.py`, `src/ui_payload.py`):** `force_refresh` bekleme slotu karar anında atomik olarak ayrılıyor (eşzamanlı çağrı yarışı kapandı); hem Python hem rozet tıklamasında başarısız istekler de bekleme süresine tabi.
- **DOM Fallback (`src/ui_payload.py`):** Yüksekliği `0` olan (gizli) yedek başlık elemanları artık reddediliyor; `build_check_badge_js` da `json.dumps` kullanıyor.
- **Windows Bildirimi (`src/notifier.py`):** PowerShell betiği `-Command` yerine `-EncodedCommand` (Base64 UTF-16LE) ile geçiriliyor (komut satırı tırnak sorunları ortadan kalktı); stderr çözümlemesi `errors="replace"`.
- **Testler:** 4 yeni regresyon testi (Node.js headless DOM davranış testi dahil) → toplam 30 birim testi + `verify_all.py --strict-cdp` ALL_OK.

---

### [2026-12-02 23:03] — 32. v1.5.0 Windows Bildirimleri, Protokol Sertleştirme, Ayrıştırılmış Watcher ve DOM Dayanıklılığı
- **Windows 11 Masaüstü Bildirimleri (`src/notifier.py`, `main.py`):**
  - Sıfır harici bağımlılıkla `powershell.exe` üzerinden WinRT `ToastNotificationManager` (`NotifyIcon` balon fallback'li, `CREATE_NO_WINDOW`, ortam değişkeni tabanlı injection korumalı ve XML escape'li) desteği eklendi; `--test-notify` çapraz platform hale getirildi.
- **Ayrıştırılmış Mimari & Rate-Limit Korumaları (`src/ui_watcher.py`, `config.py`, `src/quota_client.py`, `src/ui_payload.py`):**
  - `AGY_UI_INJECTION_ENABLED=false` ayarı artık yalnızca CDP arayüz enjeksiyonunu kapatır; `AGY_ENABLE_NOTIFICATIONS=true` iken arka plan lider bildirimleri bağımsız çalışır.
  - `WATCHER_CHECK_INTERVAL_SEC` varsayılanı `8s` → `20s` yapıldı; `FORCE_REFRESH_COOLDOWN_SEC` (`5s`) hem tarayıcı tıklama (`CLICK_COOLDOWN_MS`) hem de Python `fetch_live_quota(force_refresh=True)` çağrılarına uygulandı.
  - Argon'un `Gemini Models` içine birleştirildiği yanıtlarda eski `Argon: 100%` satırının gizlenmesi sağlandı.
- **Protokol & Güvenlik Sertleştirme (`src/cdp_client.py`, `src/mcp_stdio.py`):**
  - RFC-6455 `Sec-WebSocket-Accept` SHA-1 doğrulaması, HTTP `101` sonrası trailing frame byte'larını koruyan `leftover` tamponu, `16 MiB` frame / `64 KiB` header sınırları ve temiz `Close` (`0x08`) kapanışı eklendi.
  - MCP `initialize` için gerçek sürüm müzakeresi (`SUPPORTED_PROTOCOL_VERSIONS`), standart JSON-RPC 2.0 hata kodları (`-32700`, `-32600`, `-32602`), tool exception koruması, MCP 2025-11-25 `annotations` ve safe-by-default `clean_scratch_cache` (`dry_run=true`) uygulandı.
- **DOM Seçici Dayanıklılığı (`config.py`, `src/ui_payload.py`):**
  - `AGY_TARGET_BAR_SELECTOR` env override desteği, `json.dumps` ile güvenli JS gömme ve `findTargetBar()` fallback seçici zinciri eklendi.
- **Test, Sürüm ve Yayın:**
  - `Makefile` `test`/`verify`/`update` hedefleri 26 birim testini (`tests/test_windows_and_v234.py`) ve 8 aşamalı `tests/verify_all.py` paketini birlikte koşturacak şekilde güncellendi.
  - `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json`, `SECURITY.md`, `README.md`, `README.tr.md` ve `tests/verify_all.py` `1.5.0` sürümüne senkronize edildi.

---

### [2026-11-23 23:35] — 31. v1.4.0 Windows Platform Desteği, Antigravity v2.34.0 Uyumluluğu ve Kararlılık İyileştirmeleri (Issues #1, #2)
- **Windows Çekirdek Uyumluluğu (`config.py`, `src/lock.py`, `src/discovery.py`):**
  - `LOCK_FILE_PATH` için `tempfile.gettempdir()`, `win32` üzerinde `%APPDATA%\Antigravity` / `antigravity` çözümlemesi eklendi.
  - `LeaderLock` içine `msvcrt.locking` (`LK_NBLCK`/`LK_UNLCK` + `seek(0)`) fallback'i ve `read_holder_pid()` için OS seviyesi canlı PID doğrulaması (`os.kill` / `OpenProcess` + `GetExitCodeProcess`) eklendi.
  - `win32` için `CREATE_NO_WINDOW` bayraklı PowerShell CIM (`ConvertTo-Json`) + `netstat -ano -p tcp` süreç/port keşfi ve `get_antigravity_desktop_process_info()` Windows desteği yazıldı.
- **Antigravity v2.34.0 Token Keşfi & Windows CDP Araçları (`src/discovery.py`, `src/windows_setup.py`, `scripts/`, `main.py`):**
  - `--read_host_bridge_token_from_stdin` kullanan v2.34.0+ süreçleri için CDP DOM (`window.__APP_CONFIG__?.csrfToken` / `location.hash`) ve `main.log` / `language_server.log` fallback'i eklendi.
  - `scripts/enable-cdp.ps1`, `main.py --enable-cdp-windows` ve `scripts/install-windows-startup.cmd` eklendi.
- **Argon Grubu Kararlılığı (`src/ui_payload.py`, `src/quota_client.py`):**
  - Aralıklı 2 gruplu backend yanıtlarında `Ar:` rozetinin kaybolmasını önlemek için son bilinen `Gemini 4 Argon` grubu 600 saniye (10 dk) TTL ile korundu.
- **Test, Sürüm ve Yayın:**
  - `tests/test_windows_and_v234.py` (13 birim testi, 13/13 `OK`) eklendi; `@trotthuvud` tarafından Windows 11 + Antigravity v2.34.0 üzerinde doğrulandı.
  - `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json` ve `tests/verify_all.py` `1.4.0` sürümüne güncellendi; `v1.4.0` tag ve GitHub Release yayınlanarak `#1` ve `#2` kapatıldı.

---

### [2026-11-21 02:10] — 30. v1.3.0 Kapsamlı Denetim Düzeltmeleri, Hız Sınırlama, Dinamik Model Eşleme ve İngilizce Kod Tabanı
- **RFC-6455 WebSocket Tam Çerçeve Uyumu (`src/cdp_client.py`, `tests/verify_all.py`):**
  - `_recv_ws_text_frame()` içine parçalı çerçeve (`FIN=0` / `0x00` continuation) birleştirme, `0x08` Close yönetimi ve sunucu `0x09` Ping çerçevelerine maskeli `0x0A` Pong (`_send_ws_control_frame()`) yanıtı eklendi.
  - `tests/verify_all.py` 8. aşamaya `socket.socketpair()` ile parçalı çerçeve + araya giren Ping/Pong testi eklendi.
- **Dinamik Model Eşleme, Kova Bazlı Burn-Rate ve rAF Debounce (`src/ui_payload.py`, `tests/verify_all.py`):**
  - Sabit model listesi yerine `detectActiveModelGroup(quota)` ile `quota.groups[].description` ve `displayName` üzerinden dinamik model eşleştirme (+ anahtar kelime fallback'i) uygulandı.
  - 5 saatlik kotalar için ayrı geçmiş tamponları (`state.history = { g5h: [], c5h: [] }`) kuruldu; kota `> +%5` oranında yenilendiğinde yalnızca ilgili kovanın burn-rate geçmişi sıfırlandı.
  - `MutationObserver` yeniden bağlama yolu `requestAnimationFrame` (`reattachFrameId`) ile debounce edildi ve re-enjeksiyon sırasında `cancelAnimationFrame` temizliği eklendi; Node.js headless VM harness testleri `tests/verify_all.py` 5. aşamaya bağlandı.
- **Bulut Hız Sınırlama & Endpoint Önbelleği (`config.py`, `src/quota_client.py`, `src/ui_watcher.py`):**
  - `BROWSER_FETCH_INTERVAL_MS` varsayılanı `60_000` ms, `WATCHER_NOTIFY_INTERVAL_SEC` varsayılanı `120` saniye olarak güncellendi.
  - Çalışan `(pid, port, scheme, csrf_token)` uç noktası `_CACHED_ENDPOINT` içinde önbelleklendi ve başarısızlıkta otomatik yeniden keşfe düşecek şekilde korundu (`~2-4 ms` önbellek isabeti).
  - `UIWatcherThread.run()` içinde arayüz rozeti aktifken (`cdp_active=True`) çift bulut yenilemesini önlemek için `fetch_live_quota(force_refresh=(not cdp_active))` kullanıldı.
- **Taşınabilir Kurulum & Sadeleştirilmiş Kaldırma (`install.sh`, `Makefile`):**
  - `install.sh` içine `$PATH` ve standart kurulum dizinlerinden yönetilen sarmalayıcıyı atlayarak gerçek `antigravity` ikilisini bulan `resolve_system_antigravity_bin()` eklendi.
  - `Makefile` `remove:` hedefindeki karmaşık iç içe lambda yerine okunabilir `_REMOVE_MCP_PY` Python bloğuna geçildi.
- **İzole İngilizce Kod Tabanı Standardizasyonu (`refactor(i18n)`):**
  - Tüm kaynak kod, loglar, UI rozet/bildirim metinleri, `install.sh`, `Makefile` ve `tests/verify_all.py` (17 dosya) davranış değişikliği olmadan tek izole commit ile %100 İngilizceye geçirildi.
- **Taşınabilir Dokümantasyon & Yerel CDP Güvenlik Politikası (`README.md`, `SECURITY.md`):**
  - `README.md` içindeki kişisel yollar kaldırıldı, yeni polling varsayılanları işlendi; `--remote-debugging-port=0` loopback güvenlik dengesi ile `--no-cdp-launcher` ve `AGY_UI_INJECTION_ENABLED=false` seçenekleri `README.md` Bölüm 8 ve `SECURITY.md` (`1.3.x` destek tablosuyla) içinde belgelendi.
- **Sürüm Senkronizasyonu ve Doğrulama:**
  - `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json` ve `tests/verify_all.py` `1.3.0` sürümüne senkronize edildi; `NOTES.md` ve `README.md` (`Updated: 2026-11-21`) güncellendi.
  - `tests/verify_all.py --strict-cdp` (8 aşamalı tam test zinciri + Node.js headless VM harness + canlı CDP enjeksiyonu) `~55-68 ms` soğuk başlangıç aralığında tüm kontrollerle başarıyla geçti.

---

### [2026-11-19 18:45] — 29. Antigravity 2.33.0+ Uyumluluk, Kalıcı CDP Launcher, Yeni Model Desteği ve Hata Giderimi (v1.2.0)
- **Kök Neden Tespiti (`app.asar` Karşılaştırmalı Analiz):**
  - Antigravity `2.32.1` -> `2.33.0` güncellemesinde `app.commandLine.appendSwitch('remote-debugging-port', '0')` varsayılanının kaldırıldığı ve bayraksız açılışta `removeStaleActivePortFile()` ile `~/.config/Antigravity/DevToolsActivePort` dosyasının silindiği tespit edildi.
- **Keşif ve Tanılama (`src/discovery.py`, `src/ui_watcher.py`, `src/mcp_stdio.py`, `main.py`):**
  - `AGY_BROWSER_ACTIVE_PORT_FILE` ve `AGY_BROWSER_WS_URL` ortam değişkeni desteği eklendi.
  - `/proc` üzerinden ana Antigravity Desktop sürecini inceleyen `get_antigravity_desktop_process_info()` ve kesin hata nedeni (`cdp_disabled_in_antigravity_2_33` vb.) + çözüm önerisi üreten `diagnose_cdp_status()` eklendi; `get_instance_status`, `--status` ve `reinject_badge` çıktılarına bağlandı.
- **Kalıcı Kullanıcı-Seviyesi CDP Launcher (`install.sh`, `Makefile`):**
  - `sudo` gerektirmeyen ve `pacman` yükseltmelerinden etkilenmeyen `~/.local/share/applications/antigravity.desktop` ve `~/.local/bin/antigravity` sarmalayıcısı (`--remote-debugging-port=0`) `install.sh` ve `make enable-cdp` / `make remove` hedeflerine eklendi.
- **UI Payload, Yeni Modeller ve Yarış Koruması (`src/ui_payload.py`, `src/ui_watcher.py`):**
  - Antigravity `2.33.0` modellerine (`Gemini 4 Neon`, `Gemini 4 Hydrogen`, `Orchestrator (Neon)`) ve `button[data-testid="model-selector-trigger"]` seçicisine tam destek eklendi.
  - Monoton `fetchSeq` / `lastAppliedSeq` sıralaması, tıklama sonrası polling sıfırlaması ve eksik kota grubu koruması eklendi.
  - Arka plan bildirim yoklaması `WATCHER_NOTIFY_INTERVAL_SEC` (`AGY_WATCHER_NOTIFY_SEC=60`) ile hız sınırlamasına alındı.
- **Sürüm ve Doğrulama:**
  - `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json` `1.2.0` sürümüne senkronize edildi.
  - `tests/verify_all.py` yeni model/payload ve `cdp_status` kontrolleriyle genişletildi (`--strict-cdp` opsiyonu eklendi); `make verify` başarıyla geçti.

---

### [2026-11-08 03:51] — 28. Kritik Kota ve Kota Yenilenme Masaüstü Bildirimleri (Linux notify-send)
- **Masaüstü Bildirim Motoru (`src/notifier.py`):**
  - Sıfır dış bağımlılıkla saf Python stdlib (`subprocess`, `shutil`) üzerinden sistemin `/usr/bin/notify-send` aracı entegre edildi.
  - **Kritik Eşik Uyarısı:** Model kotalarından herhangi biri `%15` eşiğinin altına indiğinde acil (`urgency=critical`, `dialog-warning`) masaüstü bildirimi gönderir.
  - **Kota Yenilenme Müjdesi:** 5 saatlik sayaç dolup kota %90 üzerine çıktığında bilgilendirici (`urgency=normal`, `emblem-default`) bildirim gönderir.
  - **Anti-Spam & Cooldown:** Aynı eşik için 30 dakika boyunca kullanıcıyı rahatsız etmeyecek akıllı zamanlayıcı koruması eklendi.
  - **Lider Koruması:** Çoklu pencere/süreç durumunda bildirimlerin çift gitmemesi için yalnızca `LEADER` olan süreç bildirim gönderir.
- **Entegrasyon ve CLI:**
  - `UIWatcherThread` arka plan döngüsüne lider bildirim kontrolü bağlandı.
  - `main.py --test-notify` ve `Makefile` içine `make test-notify` hedefleri eklendi.
- **Doğrulama:**
  - `tests/verify_all.py` test paketine 7. aşama olarak `QuotaNotifier` kritik eşik, cooldown anti-spam ve yenilenme mantık testleri eklendi.
  - `make verify`: Soğuk başlangıç, flock, failover, CDP UI, scratch temizliği ve masaüstü bildirimleri dahil **ALL_OK**.
  - `plugin-scanner`: **100/100 (A - Excellent)** 0 bulgu ile korundu.

---

### [2026-11-08 03:35] — 27. Burn-Rate Tüketim Analitiği, Scratch Temizleyici Aracı ve Ajanlar Ortak Bellek Entegrasyonu
- **Burn-Rate Analytics (Tüketim Hızı & Erime Tahmini):**
  - `src/ui_payload.py` içine zaman damgalı kota geçmişi (`state.history`) takip mekanizması eklendi.
  - Ölçümler arası düşüş hızından `% / saat` bazlı erime hızı ve 5 saatlik kota için `~X dk` / `~X s Y dk` tahmini tükenme süresi hesaplanarak rozet tooltip'ine dinamik olarak bağlandı.
  - Re-enjeksiyon ve re-render döngülerinde geçmişin korunması (`prevHistory`) sağlanarak idempotency ve veri sürekliliği garanti altına alındı.
- **Scratch & Brain Temizleyicisi (`src/scratch_cleaner.py`):**
  - `~/.gemini/antigravity/brain/*/scratch` altındaki geçici dosyaları güvenle temizleyen sıfır bağımlılıklı modül yazıldı (asla transcript veya config dosyalarına dokunmaz).
  - MCP JSON-RPC aracı olarak `clean_scratch_cache` şeması `src/mcp_stdio.py` içine eklendi (`dry_run` ve `older_than_hours` destekli).
  - Terminalden çalıştırmak için `main.py --clean-scratch` ve `Makefile` içine `make clean-scratch` hedefleri tanımlandı.
- **Ekosistem & Ortak Bellek Senkronizasyonu:**
  - `~/.config/opencode/data/memory.jsonl` içine `antigravity-desktop-live-quota-mcp` projesinin 100/100 HOL puanı, mimari ilkeleri ve PR durumu işlendi.
- **Doğrulama:**
  - `tests/verify_all.py` test paketine 6. aşama olarak `tools/list` ve `clean_scratch_cache` dry-run doğrulaması eklendi.
  - `make verify`: Soğuk başlangıç (92 ms), flock kilidi, failover, kota, CDP UI ve scratch temizliği dahil **ALL_OK**.
  - `plugin-scanner scan .`: **100/100 (A - Excellent)**, 0 bulgu ile korundu.

---

### [2026-11-08 03:23] — 26. HOL Plugin Scanner'da %100 (100/100 A+) Skora Ulaşılması ve CI/CD Scanner İş Akışının Eklenmesi
- Scanner kuralları (`codex_plugin_scanner.checks.operational_security`) kaynak kod düzeyinde incelendi:
  - Sıfır bağımlılıklı projede `requirements.txt` dosyasının paket pinlemesi içermemesinden kaynaklanan `DEPENDENCY_LOCKFILE_MISSING` bulgusu tespit edildi.
  - Saf `pyproject.toml` (PEP 621) yanına `requirements.lock` eklenerek sıfır harici bağımlılık garantisi deterministik lockfile standardına kavuşturuldu.
  - Önerilen resmi tarayıcı iş akışı `.github/workflows/scanner.yml` (SHA-40 ile pinlenmiş GitHub Actions) eklendi.
- Yerel `pipx run --spec plugin-scanner==3.57.0 plugin-scanner scan . --min-score 75` doğrulaması:
  - **Skor:** **`100 / 100 (A - Excellent)`** (Tüm 5 kategori tam puan: Security 16/16, Operational Security 20/20, Best Practices 6/6, Code Quality 10/10).
  - Findings: `critical:0, high:0, medium:0, low:0, info:0`.
- Proje içi tüm doğrulama testleri (`make verify`) sıfır hata (`ALL_OK`) ile geçti.

---

### [2026-11-08 02:49] — 25. awesome-ai-plugins (1.000+ ⭐) Kataloğuna Resmi PR Açılması ve 92/100 Puanla Yeşil Geçiş
- `hashgraph-online/awesome-ai-plugins` kataloğu fork'landı ve `add-antigravity-desktop-live-quota-mcp` dalı oluşturuldu.
- `README.md` içindeki `Community Plugins > Tools & Integrations` bölümüne standart alfabetik sırada ve resmi MCP formatında kayıt eklendi.
- **[Pull Request #1222](https://github.com/hashgraph-online/awesome-ai-plugins/pull/1222)** açıldı.
- Otomatik HOL Plugin Scanner CI/CD botu repoyu taradı:
  - İlk tarama: `68 / 100` (Eksik güvenlik ve paket meta dosyaları).
  - Giderilen eksikler: `LICENSE` (MIT), `SECURITY.md`, `.github/dependabot.yml`, `pyproject.toml` (PEP 621), `requirements.txt` (Zero-dep bildirimi).
  - İkinci tarama: **`92 / 100 (A+)`** (Güvenlik 16/16, Best Practices 6/6, Code Quality 10/10). Tüm 5 check başarıyla yeşil yandı, merge-ready duruma getirildi.

---

### [2026-11-08 02:38] — 24. Hedef Odaklı Açık Kaynak Topluluk ve Mimari Paylaşımları
- GitHub ekosistemindeki açık issue'lar taranarak doğrudan projemizle örtüşen 4 kritik noktada `@Mefamex` hesabı üzerinden mimari paylaşımlar yapıldı:
  1. **[google-antigravity/antigravity-cli #152](https://github.com/google-antigravity/antigravity-cli/issues/152#issuecomment-6714112495):** Topluluk eklentileri resmi vitrin başlığına Desktop UI kategorisinde tanıtım eklendi.
  2. **[google-antigravity/antigravity-cli #46](https://github.com/google-antigravity/antigravity-cli/issues/46#issuecomment-6714113961):** Masaüstü arayüzünde canlı kota görmek isteyen kullanıcılara harici bağımlılıksız açık kaynak çözüm sunuldu.
  3. **[nickwolf/tokitty #261](https://github.com/nickwolf/tokitty/issues/261#issuecomment-6714562737):** Antigravity kota verisinin nereden çekildiğini araştıran geliştiriciye yerel ConnectRPC `RetrieveUserQuotaSummary` endpoint'i, CSRF doğrulama ve `{ forceRefresh: true }` mimarisi referans kodlarımızla açıklandı.
  4. **[non7top/antigravity-cockpit-cli #1](https://github.com/non7top/antigravity-cockpit-cli/issues/1#issuecomment-6714563555):** Linux'ta sıfır bağımlılıklı kota izleme CLI'ı arayan geliştiriciye `main.py --status` yapısı ve `/proc` keşfi referans olarak sunuldu.

---

### [2026-11-08 00:37] — 23. README.md'nin Kesin Şartnameye (README.standarts.md) Göre Yapılandırılması
- `mfmx-project-conventions/README.standarts.md` şartnamesi referans alınarak [`README.md`](./README.md) baştan aşağı yeniden yapılandırıldı:
  1. **Standart Meta Bloğu:** Author, Website, License, Created, Updated, Stack, Platform, Status ve 2 cümlelik vurucu giriş eklendi.
  2. **1. Mimari ve Görsel Önizleme:** ASCII veri akış diyagramı, özgün arayüz banner'ı ve 4 kritik somut metrik (soğuk başlangıç, RAM, bağımlılık, boyut) konuldu.
  3. **2. Belge Haritası:** Projedeki tüm çekirdek belgelerin sorumluluklarını listeleyen kılavuz tablosu oluşturuldu.
  4. **3–7. Yetenekler, Yığın, Kurulum, Ayar ve Komutlar:** Tam hizalı tablolar, numaralı hızlı adımlar ve MCP araçları referansı tamamlandı.
  5. **8. Güvenlik, Gizlilik ve Kırmızı Çizgiler:** Localhost-only, sıfır dış ağ, stdout izolasyonu ve binary dokunulmazlığı ilkeleri belgelendi.
  6. **9. Lisans:** MIT Lisansı ve Mefamex telif kaydı bağlandı.

---

### [2026-11-08 00:20] — 22. MFMX Proje Konvansiyonlarının Entegrasyonu
- **Teknik Bellek:** [`NOTES.md`](./NOTES.md) eklendi; Zero-dependency Python tercihi, `forceRefresh` bulut önbellek baypası, `fcntl.flock` çekirdek kilidi ve DevToolsActivePort dinamikliği diske sabitlendi. Git standartları merkezi konvansiyon reposuna yönlendirildi.
- **Self-Documenting Makefile:** [`Makefile`](./Makefile) yenilendi; 6 zorunlu hedef (`install`, `reinstall`, `update`, `run`, `clean`, `remove`) ve Marmelab renkli `help` menüsü entegre edildi.
- **TODO.md Hizalaması:** [`TODO.md`](./TODO.md) 5 seviyeli hiyerarşiye ve konvansiyon kurallarına göre düzenlendi.
- **Değerlendirme Sonucu:** `config.yaml` harici bağımlılık (`pyyaml`) gerektireceği için sıfır-bağımlılık ilkesi gereği uygulanmadı (`config.py` korundu); `ASK.md` ve `GIT_STANDARDS.md` ise yerel depoyu şişirmemek adına kapsam dışı bırakıldı.

---

### [2026-11-08 00:11] — 21. Kullanıcının Özgün Masaüstü Ekran Görüntüsünün README'ye Entegrasyonu
- Kullanıcının doğrudan kendi masaüstü oturumundan aldığı özgün başlık çubuğu ekran görüntüsü (`assets/preview.png`) projeye dahil edildi.

---

### [2026-11-08 00:09] — 20. Adaptif Font Ölçekleme ve Retina Ekran Görüntüsü ile README Vitrini
- **İri ve Belirgin Yüzde Tasarımı:** `%92` gibi kota yüzdeleri `font-size: 12px; font-weight: 700;` yapılarak uzaktan ve küçük ekranlardan bile ilk bakışta okunacak düzeye getirildi.
- **Sistemler Arası Adaptif Tasarım:** Farklı ekran çözünürlükleri (Full HD, 2K, 4K) ve Wayland HiDPI / fractional scaling için `clamp(6px, 1vw, 12px)`, `flex-shrink: 0` ve `white-space: nowrap` kuralları eklendi; MCP sunucusunun bağımsız yapısı tamamen korundu.
- **CDP ile Canlı Retina Ekran Görüntüsü:** Chrome DevTools Protocol (`Page.captureScreenshot`, `scale: 2`) kullanılarak doğrudan çalışan Antigravity Desktop penceresinden sol menüler ve canlı rozetin piksel kusursuzluğunda ekran görüntüsü alındı (`assets/preview.png`).
- **README.md Vitrini:** ASCII metin kutusu yerine gerçek arayüz ekran görüntüsü entegre edildi.

---

### [2026-11-08 00:04] — 19. Git Deposu İlklendirme, İlk Sürüm Commit ve GitHub'a Pushlanması
- Temiz `.gitignore` dosyası oluşturuldu; Python bytecode, sanal ortam ve geçici kilit dosyaları kapsam dışı bırakıldı.
- `git init -b main` ile depo başlatıldı ve 20 çekirdek dosya `feat: initial release of antigravity-desktop-live-quota-mcp` mesajıyla commitlendi.
- `gh repo create` aracılığıyla GitHub üzerinde public repository oluşturuldu ve `main` dalı başarıyla pushlandı:  
  👉 **`https://github.com/Mefamex/antigravity-desktop-live-quota-mcp`**

---

### [2026-11-08 00:02] — 18. Geri Sayım Süre Etiketlerinin Parlaklığının ve Okunurluğunun Artırılması
- Rozet içindeki süre etiketlerinin (`0:58h`, `6.8d`, `7.0d`) koyu gri rengi (`#9ca3af`), karanlık arayüzde rahatça okunabilmesi için açık buz beyazı tonuna (`color: #e2e8f0; font-size: 9.5px; font-weight: 500; opacity: 0.95;`) yükseltildi.
- Ayrım çizgileri (`/` ve `|`) `#6b7280` yapılarak hiyerarşik denge sağlandı.
- Değişiklik açık pencereye canlı olarak uygulandı.

---

### [2026-11-07 23:12] — 17. Tıklamada Anında Zorlamalı Yenileme (`forceRefresh: true`) ve Geri Bildirim
- **Sorun Tespiti:** Kullanıcı rozete tıkladığında yerel `language_server` boş gövde `{}` isteklerinde kendi dahili önbelleğini döndürdüğü için buluttaki güncel kotayı anında çekmiyordu; önbellek süresi dolunca gecikmeli yeniliyordu.
- **Çözüm:**
  - `language_server` ikili dosyasındaki protobuf yapısı incelenerek `RetrieveUserQuotaSummaryRequest.forceRefresh` parametresi keşfedildi.
  - Rozete tıklandığında `{ forceRefresh: true }` gönderilerek dil sunucusunun önbelleği temizleyip (`ClearAndRefresh`) doğrudan Google bulutundan anlık kotayı çekmesi sağlandı.
  - Tıklama anında `cursor: wait`, opaklık düşüşü ve yenilenince 350 ms'lik mavi çerçeve parlaması (`border-color: #60a5fa`) ile görsel geri bildirim eklendi.
  - Çift tıklamaları önlemek için `state.isRefreshing` kilit mekanizması kuruldu.
- **MCP Sunucusu Entegrasyonu:** `get_quota_status` ve `fetch_live_quota` fonksiyonlarına `force_refresh: bool` parametresi eklendi.

---

### [2026-11-07 23:06] — 16. Kalıcı Depoya Taşıma ve Mefamex README Standardı Entegrasyonu
- Proje kalıcı GitHub çalışma alanına (`<repo-kökü>`) taşındı.
- `~/.gemini/config/mcp_config.json` dosyası yeni kalıcı mutlak yol ile güncellendi ve doğrulandı.
- `README.md` kullanıcının diğer repolarındaki (`python-GSBwifi-alive`, `python-audio-to-arduino-visualizer`) standart üst başlık tablosu (**Author: Mefamex**, **Website: mefamex.com**, **License: MIT**, **Platform**, **Status**) ve zengin mimari anlatımla yenilendi.
- `make test` ile tüm kilit, failover, 68 ms soğuk başlangıç ve CDP pencere enjeksiyon testleri başarıyla doğrulandı.

---

### [2026-11-07 22:56] — 15. Proje İsminin `antigravity-desktop-live-quota-mcp` Olarak Yenilenmesi
- Proje dizini `<önceki-masaüstü-dizini>/antigravity-desktop-live-quota-mcp` olarak yeniden adlandırıldı.
- `pyproject.toml`, `config.py` (`SERVER_NAME`), `install.sh`, `tests/verify_all.py` ve `README.md` dosyaları yeni isimle tam uyumlu hale getirildi.
- `~/.gemini/config/mcp_config.json` dosyasına yeni isim ve mutlak yol kaydedildi, eski geçici anahtar temizlendi.
- Tüm testler (`make test`) 75 ms soğuk başlangıç ve kusursuz lider seçimiyle doğrulandı.

---

### [2026-11-07 22:48] — 14. Dinamik Kalan Süre Sayacı, Aktif Model Vurgusu ve Nabız Uyarısı
- **Dinamik Kalan Süre Sayacı (Live Countdown Tags):**
  - Rozetteki statik `/w` ve `/5h` etiketleri kaldırıldı.
  - Kalan sıfırlanma süresi `resetTime` verisinden canlı hesaplanarak 5 saatlik kotalar için `1:20h` (saat:dakika), haftalık kotalar için `3.5d` / `6.9d` (gün) formatında entegre edildi.
  - Süreler için 5 saniyede bir hafif yerel render döngüsü eklendi; tarayıcı ağ trafiği yaratmadan sayacı güncel tutuyor.
- **Aktif Model Vurgusu (Active Model Accent Highlight):**
  - DOM'daki model seçici (`button[aria-label*="Select model, current:"]`) incelenerek o an sohbette aktif olan model grubu (`⚡G`, `Ar`, `C`) anlık tespit ediliyor.
  - Aktif grubun rozet etiketi yumuşak renkli bir kapsül, parlak font ve ışıltı (`text-shadow`) efektiyle öne çıkarılıyor; pasif modeller arka planda dengeli kalıyor.
- **Yapılandırılabilir Kritik Eşik Nabız Uyarısı (Subtle Pulse Alert):**
  - Kota kritik eşiğe (`config.PULSE_ALERT_THRESHOLD_PCT`, varsayılan `%15`) indiğinde devreye giren dikkat dağıtmayan zarif bir CSS nabız efekti (`@keyframes agy-quota-pulse`) eklendi.
  - `config.py` ve ortam değişkeni (`AGY_PULSE_ALERT_THRESHOLD_PCT`) üzerinden tam yapılandırılabilir hale getirildi.
- **Test ve Doğrulama:**
  - Tüm özellikler Antigravity Desktop penceresine canlı enjekte edilerek test edildi.
  - `tests/verify_all.py` test paketi çalıştırılarak soğuk başlangıç (~110ms), kilit yarışı, otomatik failover ve CDP enjeksiyonu uçtan uca doğrulandı (`make test` -> PASS).

---

### [2026-11-07 22:16] — 13. Sola Yaslama, 5 Kota Türü ve Ultra-Kompakt Rozet Tasarımı
- **Konumlandırma:** Üst menü çubuğunda (`title-menu-bar`) rozet menülerin hemen yanına (sola) yaslandı (`margin-left: 10px; margin-right: auto;`).
- **5 Kota Türünün Entegrasyonu:**
  1. `⚡G`: Gemini Modelleri (Flash / Pro) — Haftalık (`w`) ve 5 Saatlik (`5h`)
  2. `Ar`: Gemini 4 Argon — Haftalık (`w`)
  3. `C`: Claude / GPT Modelleri — Haftalık (`w`) ve 5 Saatlik (`5h`)
- **Ultra-Kompakt Tasarım:** Genişlik 513px'den ~320px'e çekilerek üst bar ferahlatıldı; üzerine gelindiğinde (hover) tam isimler ve sıfırlanma süreleri detaylı tooltip olarak korunuyor.
- **Doğrulama:** Pencereye canlı olarak uygulandı ve genişlik ölçülerek doğrulandı.

---

### [2026-11-07 21:56] — 12. `mcp_config.json` Kaydı ve Kurulum Otomasyonu
- `~/.gemini/config/mcp_config.json` dosyasına `antigravity-quota` sunucusu resmen eklendi ve doğrulandı.
- Projeyi indiren herkesin tek tıkla kurabilmesi için [`install.sh`](./install.sh) otomatik kurulum betiği yazıldı.

---

### [2026-11-07 21:52] — 11. Otomatik Doğrulama ve Çakışma Testi
- [`tests/verify_all.py`](./tests/verify_all.py) ile 2 eşzamanlı MCP süreci başlatılarak `LEADER`/`STANDBY` seçimi, lider kapandığında otomatik failover ve canlı CDP enjeksiyonu doğrulandı (`make test`).

---

### [2026-11-07 21:51] — 10. Sıfır Bağımlılıklı MCP Stdio Sunucusu
- [`src/mcp_stdio.py`](./src/mcp_stdio.py) ve [`main.py`](./main.py) tamamlandı; `get_quota_status`, `reinject_badge` ve `get_instance_status` araçları eklendi.

---

### [2026-11-07 21:50] — 9. Idempotent Tarayıcı Yükü & Watcher
- [`src/ui_payload.py`](./src/ui_payload.py) ve [`src/ui_watcher.py`](./src/ui_watcher.py) modülleri `MutationObserver` ve `clearInterval` korumasıyla kodlandı.

---

### [2026-11-07 21:49] — 8. Sıfır Bağımlılıklı CDP WebSocket İstemcisi
- [`src/cdp_client.py`](./src/cdp_client.py) saf yerleşik Python `socket` kütüphanesiyle RFC-6455 standartlarında yazıldı.

---

### [2026-11-07 21:49] — 7. ConnectRPC Kota İstemcisi
- [`src/quota_client.py`](./src/quota_client.py) yerel `language_server`'dan `RetrieveUserQuotaSummary` yanıtını çeken ve ham veriyi koruyan istemci tamamlandı.

---

### [2026-11-07 21:48] — 6. Süreç ve CDP Keşif Modülü
- [`src/discovery.py`](./src/discovery.py) `language_server` PID/token/port ve `DevToolsActivePort` keşfini modüler hale getirdi.

---

### [2026-11-07 21:48] — 5. Çoklu Örnek Çakışma Önleyici (Leader Election)
- [`src/lock.py`](./src/lock.py) Linux çekirdeği `fcntl.flock` mekanizması ile tekil liderlik ve otomatik devir (failover) mimarisi kuruldu.

---

### [2026-11-07 21:48] — 4. Tip Güvenli Veri Modelleri
- [`src/models.py`](./src/models.py) veri sınıfları (`QuotaReport`, `GroupQuota`, `BucketQuota`) kodlandı.

---

### [2026-11-07 21:47] — 3. Stderr İzole Loglama
- [`src/logger.py`](./src/logger.py) `stdout`'a asla dokunmayan, 4-karakter hizalı (`INFO`, `WARN`, `ERR `, `DBG `) logger yazıldı.

---

### [2026-11-07 21:47] — 2. Merkezi Yapılandırma
- [`config.py`](./config.py) 3 katmanlı ayar mimarisiyle hazırlandı.

---

### [2026-11-07 21:46] — 1. Mimari Araştırma ve Dil Değerlendirmesi
- Resmi MCP spesifikasyonu, Python stdlib vs resmi SDK karşılaştırması ve sıfır bağımlılık kararı tamamlandı.
