# TODO.DONE - antigravity-desktop-live-quota-mcp

> **Kayıt Mantığı:** Tamamlanan tüm adımlar zaman damgalı olarak, en son yapılan iş en yukarıda (ters kronolojik) olacak şekilde arşivlenir. Burada son 10-15 kayıt durur; daha eskileri [`archive/todo.done/`](./archive/todo.done/) altındadır.

---

### [2026-12-13 02:11] - 45. v1.10.1 Güncelleme Sonrası `disk_version`/`restart_required` ve Taze Alt Süreç UI Enjeksiyonu (Issue #18, PR #19)
- **Durum görünürlüğü (`src/update_check.py`, `src/mcp_stdio.py`):** `get_disk_version()` ve `is_restart_required()` eklendi; `get_instance_status` artık `disk_version` ve `restart_required` alanlarını döndürerek güncelleme sonrası yeniden başlatma gereğini netleştiriyor.
- **Taze alt süreç enjeksiyonu (`src/ui_watcher.py`):** Diskteki sürüm bellekteki `config.SERVER_VERSION`'dan yeniyse, hem `reinject_badge` (`force=True`) hem de yeni pencere / `Ctrl+R` sonrası eksik rozet enjeksiyonu (`force=False`) eski bellek içi JS'i basmak yerine taze `main.py --inject` alt sürecine (`AGY_FRESH_INJECT_SUBPROCESS=1` özyineleme korumalı) delege ediyor.
- **Doğrulama:** `make verify` (`117` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK` (`v1.10.1`).

---

### [2026-12-13 01:46] - 44. Kopyalanabilir 1 sn Hover Kartı ve `src/` Modülerleştirmesi (`src/ui/`, `src/update/`, `src/detect/`)
- **Kopyalanabilir 1 sn hover kartı (`src/ui/payload.py`, `src/ui/js/`):** Kart her zaman `pointer-events: auto` ve `user-select: text` ile metin seçimine açık; fare ayrılınca `1 sn` görünür kalır, kart dışına tıklayınca (`document` `mousedown`) veya `Escape` basınca anında kapanır (re-injection'da dinleyiciler temizlenir).
- **Modüler `src/` klasör yapısı:**
  - `src/ui/`: `src/ui_payload.py` (1.534 satır → 31 satır köprü) `src/ui/payload.py` + `src/ui/js/01_state.js`..`05_badge_lifecycle.js` gerçek JS modüllerine bölündü.
  - `src/update/`: `src/self_update.py` (876 satır → 195 satır orkestratör) `state.py`, `git_updater.py`, `zip_updater.py` ve `reload.py` alt modüllerine ayrıldı.
  - `src/detect/`: `src/discovery.py` (621 satır → 156 satır orkestratör) `processes.py`, `tokens.py` ve `cdp.py` alt modüllerine ayrıldı.
  - Yeni klasör adları eski dosya adlarıyla çakışmayacak şekilde seçildi; tüm eski import ve test patch yolları %100 korundu.
- **Doğrulama:** `make verify` (`114` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK`.

---

### [2026-12-13 01:22] - 43. v1.10.0 Tek Tık Hibrit Güncelleme (Git + ZIP), Linux/Windows Sertleştirme ve Hover Kart İyileştirmeleri (PR #15, #16)
- **Tek tık güncelleme arayüzü (`src/ui_payload.py`, PR #15 + #16):** Rozette `↑` göstergesi, oturum başına 1 kez 5 sn baloncuk ve hover kartta **Click to Update** düğmesi eklendi. Etkileşimsiz kartta `pointer-events: none` ve anında kapanma korunurken, güncelleme düğmesi varken `320 ms` kısa hover köprüsü, 20 sn `localUpdatePending` zaman aşımı, `card.onfocusout`, `in_progress` kilidi, `updated` sonrası `↑`/notice temizliği ve İngilizce çekirdek (`"update live-quota"`) sağlandı.
- **Git + ZIP hibrit güncelleme çekirdeği (`src/self_update.py`, `src/mcp_stdio.py`):** Hem `.git` kurulumlarında güvenli `git fetch origin main` + `git merge --ff-only` (dal/dirty/diverged korumalı) hem de Git dışı ZIP kurulumlarında HTTPS/redirect/path-traversal (`..`/`%2e%2e`), Zip-Slip/symlink/boyut limitli, POSIX `+x` izin korumalı atomik `os.replace` + rollback akışı birleştirildi. Eşzamanlı çağrıların aktif `"updating"` durumunu ezmesi önlendi.
- **Linux & Windows uyumluluk (`src/self_update.py`, `src/ui_watcher.py`, `src/update_check.py`, `main.py`):** Windows `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` düzeltmesi, `WindowsApps` stub filtresi, Linux `os.execv` öncesi `logging.shutdown()`, `SIGTERM` sırasında respawn engeli ve shutdown'da update worker `join(5s)` eklendi. `check_js` + `poll_req_js` tek CDP gidiş-dönüşünde birleştirildi; 1.5 sn hızlı döngü yalnızca aktif `"updating"` sırasında çalışır; `maybe_notify_update()` başarısız backend'de 5 sn'lik tekrar döngüsüne girmeyecek şekilde korundu.
- **Doğrulama:** 3 bağımsız alt ajan incelemesi (Güvenlik, Linux/Windows Çapraz Platform, UI/UX) + `make verify` (`114` birim testi + `8/8` entegrasyon aşaması) + `verify_all.py --strict-cdp` -> `ALL_OK` (`v1.10.0`).

---

### [2026-12-13 00:15] - 42. v1.9.2 Kart Yaşam Döngüsü, Klavye Desteği ve Kurulum/Log Güvenliği (PR #13, #14)
- **Arka planda kalan sorgu döngüsü (`src/ui_payload.py`, PR #13):** Tıklama yenilemesi sürerken yeniden enjeksiyon olursa eski kopya temizlenemeyen bir döngü başlatıyordu; artık `state.active` denetleniyor.
- **Kart (`src/ui_payload.py`, PR #13):** Pencereye sığmazsa yukarı açılıyor veya sınırlanıyor, pencere odağı kaybolunca kapanıyor; bozuk `remainingFraction` değerleri `NaN%` göstermiyor. Rozet klavyeyle kullanılabiliyor (Tab, Enter/Space, Escape) ve `aria-label` taşıyor.
- **Odak düzeltmesi (PR #13'e eklendi):** Rozete tıklayıp pencere değiştirince kart dönüşte kendiliğinden açılıyordu; kart artık yalnızca klavye odağında (`:focus-visible`) açılıyor ve tıklama odağı sohbet kutusundan almıyor.
- **Kurulum ve log (`install.sh`, `src/logger.py`, PR #14):** Bozuk `mcp_config.json` sağlam `.bak` yedeğini ezmiyor; başarısız log döndürme 60 sn sonra yeniden deneniyor.
- **Keşif ve güncelleme (`src/discovery.py`, `src/self_update.py`, PR #14):** Başarısız kota sorgusunda süreç taraması 2 sn içinde yeniden kullanılıyor; `git pull` yerine `fetch` + `merge --ff-only`, `diverged` yalnızca `fetch` başarılıysa bildiriliyor.
- **Doğrulama:** `make verify` -> `ALL_OK` (111 birim testi); odak davranışı ayrı bir Chrome'da gerçek sekme geçişiyle denendi.

---

### [2026-12-12 22:30] - 41. v1.9.1 Kota Kartı, Denetim Düzeltmeleri ve Belge Düzeni
- **Kota kartı (`src/ui_payload.py`):** Uzun `title` ipucu yerine hizalı tablo; Google'ın açıklama cümleleri ve `%0` iken çıkan anlamsız tükenme tahmini kaldırıldı, tüketim uyarısı yalnızca kota sıfırlanmadan bitecekse görünüyor. Haftalık süre son 24 saatte `3:39h` biçiminde.
- **Çift sorgu döngüsü (`src/ui_payload.py`):** Yeniden enjeksiyonda eski rozet ve tıklama işleyicisi kaldığı için tıklama ikinci bir döngü başlatıyordu; rozet artık baştan kuruluyor, önceki kota verisi devralınıyor.
- **Güncelleme (`src/self_update.py`):** Geçmişi ayrışmış klonlar için `diverged` durumu ve tek seferlik çözüm mesajı.
- **Pencere kapalıyken kota (`src/discovery.py`, `src/quota_client.py`):** Log'daki maskeli `#t=REDACTED` artık token sanılmıyor; hata mesajı pencerenin açılması gerektiğini söylüyor, geçici kesintide bilinen uç nokta korunuyor.
- **Log (`src/logger.py`):** Aynı dosya için tek ortak handler; Windows'ta dosya kilitliyken döndürme başarısız olsa da kayıt sürüyor.
- **Kurulum (`src/windows_setup.py`, `install.sh`):** BOM'lu config okunuyor; bozuk veya UTF-8 olmayan `mcp_config.json` üzerine yazılmıyor.
- **Belgeler:** README'lere kota kartı, Windows bayrakları ve v1.7.0 güncelleme çözümü eklendi; kırık konvansiyon bağlantısı ve var olmayan `AGY_QUOTA_POLL_SEC` örneği düzeltildi.
- **Belge düzeni:** `mfmx-project-conventions` çekirdeği uygulandı: `TODO`, `TODO.DONE` ve `NOTES` `docs/` altına taşındı, eski kayıtlar `docs/archive/todo.done/2026-11.md` dosyasına ayrıldı, `docs/STRUCTURE.md` ve `.gitattributes` eklendi.
- **Doğrulama:** `make verify` -> `ALL_OK` (107 birim testi); canlı Antigravity 2.39.0'da kart ve 130 sn'lik sorgu sayımı. Windows'a özel düzeltmeler gerçek Windows'ta denenmedi.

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

### [2026-12-03 23:02] - 36. AGENTS.md & Windows v1.6.1 Düzeltmeleri (Issue #5)
- **Ajan Kılavuzu (`AGENTS.md`):** Yapay zekâ ajanları için proje kuralları ve kurulum/kullanım sırasında karşılaşılan hata veya geliştirme önerileri için GitHub Issue bildirim rehberi İngilizce olarak eklendi (`README.md` ve `README.tr.md` belge haritasına işlendi).
- **Windows MCP Stdio UTF-8 / `cp1254` Çökme Düzeltmesi (`src/mcp_stdio.py`, `main.py`):** `configure_utf8_stdio()` ile `stdin`/`stdout`/`stderr` UTF-8'e zorlandı (`stdout` `newline="\n"`) ve `_write_jsonrpc` içinde `ensure_ascii=True` ile ikinci savunma katmanı eklendi; `TOOLS_SCHEMA` içindeki em-dash (`U+2014`) ve emojilerin Windows yerel kod sayfalarında (`cp1254`) geçersiz bayt (`\x97`) veya `UnicodeEncodeError` üretmesi engellendi.
- **Windows Testlerde `WinError 206` Düzeltmesi (`tests/test_windows_and_v234.py`, `tests/verify_all.py`):** Tüm headless Node.js testleri uzun JS payload'ını komut satırı argümanı (`node -e ...`) yerine UTF-8 `stdin` (`node -`) üzerinden iletecek şekilde güncellendi.
- **Windows Zorunlu Kilit (`msvcrt.locking`) PID Okuma Düzeltmesi (`src/lock.py`, `tests/verify_all.py`):** `LeaderLock`, kilitli `lock_path` yanında kilitsiz `.pid` sidecar dosyası (`self.pid_path`) yazar ve `read_holder_pid()` Windows'ta `WinError 33` (`PermissionError`) alındığında `.pid` dosyasına düşer; `verify_all.py` UTF-8 subprocess/konsol ve bekleme döngüleriyle sağlamlaştırıldı.
- **Doğrulama:** `make verify` (36/36 birim testi + 8/8 entegrasyon aşaması) ve `--strict-cdp` -> `ALL_OK` (`v1.6.1`).

---

### [2026-12-03 00:11] - 35. Tükenen Kota UX İyileştirmesi (Aktif Grup Odaklı Pulse, Soluk/Kompakt Gösterim ve Tek Seferlik Bildirim)
- **Aktif Grup Odaklı Pulse & Sakin Tükenme Gösterimi (`src/ui_payload.py`):**
  - Kritik yanıp sönme (pulse) efekti artık yalnızca aktif seçili model grubunun (veya aktif grup belirsizse haftalık `0%` olmamış grupların) `0 < pct <= PULSE_THRESHOLD` (bitmek üzere) kotaları için tetikleniyor; pasif veya `0%` olmuş gruplar barı günlerce yanıp söndürmüyor.
  - Haftalık kotası `0%` olan gruplar (ör. Claude/GPT) soluk (`opacity: 0.45`) ve kompakt (yalnızca haftalık sıfırlanma süresi, anlamsız `5h` gizli) görünüyor; aktif seçili model `0%` ise yanıp sönme yerine sabit kırmızı kenarlık gösteriliyor.
- **Tek Seferlik Tükenme Bildirimi (`src/notifier.py`):**
  - `QuotaNotifier` içine `exhausted_notified` takibi eklendi: `0%` olan havuz için tek seferlik `🛑 AI Quota Exhausted` bildirimi gönderilip kota `> 0%` olana kadar susturuluyor; aynı grupta `weekly=0` iken `5h=0` için çift bildirim atılmıyor.
- **Testler (`tests/test_windows_and_v234.py`):** A1–A8 (Node.js headless DOM) ve B1–B5 (Python `QuotaNotifier`) senaryo testleri eklendi.
- **Sürüm & Dokümantasyon (`v1.6.0`):** `v1.6.0` sürümü yayınlandı; `README.md`, `README.tr.md`, `NOTES.md`, `SECURITY.md`, `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json` ve `tests/verify_all.py` tam senkronize edildi (`AGY_TARGET_BAR_SELECTOR`, `0 < pct <= 15` eşiği ve yeni UX özellikleri dahil).

---

### [2026-12-02 23:51] - 34. Şeffaf CDP Onay Akışı ve Geri Alma (`disable-cdp`)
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

### [2026-12-02 23:25] - 33. v1.5.0 Sonrası Öz-İnceleme Düzeltmeleri
- **MCP Hata Semantiği (`src/mcp_stdio.py`):** MCP 2025-11-25 (SEP-1303) gereği argüman doğrulama hataları artık JSON-RPC `-32602` yerine `isError: true` tool sonucu olarak dönüyor (model hatayı görüp düzeltebilir); bilinmeyen tool adı ise `-32602` protokol hatası. Boolean argümanlar sıkı tip kontrollü (`"false"`/`""`/`0` gibi boolean dışı değerler artık sessizce `bool()` ile dönüştürülemiyor), şemada olmayan argümanlar reddediliyor, `older_than_hours` için `NaN`/`inf`/`bool` engellendi.
- **Rate-Limit Doğruluğu (`src/quota_client.py`, `src/ui_payload.py`):** `force_refresh` bekleme slotu karar anında atomik olarak ayrılıyor (eşzamanlı çağrı yarışı kapandı); hem Python hem rozet tıklamasında başarısız istekler de bekleme süresine tabi.
- **DOM Fallback (`src/ui_payload.py`):** Yüksekliği `0` olan (gizli) yedek başlık elemanları artık reddediliyor; `build_check_badge_js` da `json.dumps` kullanıyor.
- **Windows Bildirimi (`src/notifier.py`):** PowerShell betiği `-Command` yerine `-EncodedCommand` (Base64 UTF-16LE) ile geçiriliyor (komut satırı tırnak sorunları ortadan kalktı); stderr çözümlemesi `errors="replace"`.
- **Testler:** 4 yeni regresyon testi (Node.js headless DOM davranış testi dahil) → toplam 30 birim testi + `verify_all.py --strict-cdp` ALL_OK.

---

### [2026-12-02 23:03] - 32. v1.5.0 Windows Bildirimleri, Protokol Sertleştirme, Ayrıştırılmış Watcher ve DOM Dayanıklılığı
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

### [2026-11-23 23:35] - 31. v1.4.0 Windows Platform Desteği, Antigravity v2.34.0 Uyumluluğu ve Kararlılık İyileştirmeleri (Issues #1, #2)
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

### [2026-11-21 02:10] - 30. v1.3.0 Kapsamlı Denetim Düzeltmeleri, Hız Sınırlama, Dinamik Model Eşleme ve İngilizce Kod Tabanı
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
