# TODO.DONE - antigravity-desktop-live-quota-mcp

> **Kayıt Mantığı:** Tamamlanan tüm adımlar zaman damgalı olarak, en son yapılan iş en yukarıda (ters kronolojik) olacak şekilde arşivlenir. Burada son 10-15 kayıt durur; daha eskileri [`archive/todo.done/`](./archive/todo.done/) altındadır.

---

### [2026-12-26 22:45] - 53. `antigravity-app` Adı: Rozetin Kaybolması (CDP Launcher ve Süreç Algılama)
- **Belirti:** Antigravity açıkken rozet yoktu, kota "access token is unavailable" veriyor, `--status` "antigravity_not_running" diyordu.
- **Kök neden:** `2.42.0` ikilinin adını `antigravity-app` yaptı, AUR paketi menü girdisini `antigravity-app.desktop` olarak kurdu; `antigravity.desktop` override'ı ve süreç taraması eski adlara bağlıydı.
- **Düzeltme (`install.sh`, `src/detect/processes.py`):** İki girdi adı da kurulup kaldırılıyor, eski yönetilen girdi gizleniyor, süreç taraması `antigravity-app` adını tanıyor. `AGY_SYSTEM_APP_DIR` testler için eklendi.
- **Testler (`tests/test_windows_and_v234.py`):** Yeniden adlandırılan menü girdisi ve süreç taraması için 2 regresyon testi (eski kodda kalıyor). 38. kayıt `2026-12` arşivine taşındı.
- **Doğrulama:** `143` birim testi `OK`; iki bağımsız alt ajan incelemesi. Antigravity `2.42.0` görev çubuğundan yeniden açıldıktan sonra rozet başlık barında göründü (`badge_mounted: true`); `make verify` ve `verify_all.py --strict-cdp` -> `ALL_OK`.
- **Belgeler:** README'ler (kısayol adı, tema uyumu, `disk_version`/`restart_required`), `NOTES` revizyonları, `TODO` açık işler (Issue #28).

---

### [2026-12-24 02:08] - 52. Antigravity 2.43.0 Hazırlık: `Extra`/`Extra High` + i18n Seçici & Otomatik Light/Dark Tema Uyumu (PR #26, PR #27)
- **Model seçici sertleştirmesi (`src/ui/js/03_quota.js`, `tests/test_v243_model_selector.py`, PR #26):** Antigravity Desktop `2.43.0` ile gelen `Extra` / `Extra High` thinking sonekleri `normalizeModelLabel()` içine eklendi; `stripTrailingSentence()` ile `. ...` ve CJK `。...` cümleleri `lastColon` (`:` / `：`) öncesinde temizlenir, yerelleştirilmiş önekler izole edilip eşleşme yoksa `btn.innerText` yedeğine düşülür.
- **Otomatik Light/Dark tema uyumu (`src/ui/js/01_state.js`, `02_card.js`, `05_badge_lifecycle.js`, `tests/test_v243_theme_adaptation.py`, PR #27):** Antigravity `2.43.0` Custom Theme Plugins (`/theme`) ve açık tema preset'leri için `detectLightTheme(bar)` ve `getThemePalette(isLight)` eklendi; koyu tema renkleri birebir korunurken açık temada yüksek kontrastlı rozet/kart/baloncuk paleti ve WCAG uyumlu yüzde renkleri (`#15803d`, `#a16207`, `#dc2626`) uygulanır (özel kullanıcı renkleri korunur, canlı tema geçişinde mevcut rozet ve kart anında güncellenir).
- **Çapraz kontrol & test düzeltmesi (`tests/test_v243_theme_adaptation.py`):** Sabit `qa-reviewer` (`Pro`) incelemeleri + `13/13` CI sonrası yeni bir `Pro` alt ajanla yapılan çapraz kontrolde yakalanan compound selector mock açığı kapatıldı (`activeGroup === "gemini"` ve kart `>active<` çipi doğrulaması eklendi). 37. kayıt `2026-12` arşivine taşındı.
- **Doğrulama:** `make verify` (`141` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK`.

---

### [2026-12-23 21:10] - 51. Markdown Denetimi, v1.10.4 Kalıntı Atıfları ve Antigravity CLI Kota Notu
- **Kaldırılan Windows başlangıç özelliğine eski atıflar (`README.md`, `README.tr.md`, `docs/NOTES.md`):** Belge haritasındaki `scripts/install.ps1` satırından "isteğe bağlı başlangıç kurulumu" çıkarıldı; NOTES v1.4.0 ve v1.7.0 maddelerine VBS başlatıcının `v1.10.4`'te kaldırıldığı notu düşüldü.
- **`update_server` açıklaması (`README.md`, `README.tr.md`, `docs/NOTES.md`):** Eski "`git pull --ff-only`" ifadesi gerçek davranışla (`git fetch` + `git merge --ff-only`, Git dışı kurulumlarda doğrulanmış ZIP) eşlendi.
- **Diğer:** `docs/STRUCTURE.md` rozet giriş noktası `src/ui/payload.py` olarak güncellendi; README'lerdeki uzun tireler kısa tireye çevrildi, `Updated` tarihi `2026-12-23` yapıldı; NOTES'a Google'ın `antigravity-cli#46` ile CLI'a yerleşik kota göstergesi eklediği ve Desktop rozetinin hâlâ gerekli olduğu notu eklendi. 36. kayıt `2026-12` arşivine taşındı.
- **Doğrulama:** `132` birim testi (repo bütünlüğü, Markdown bağlantı/anchor ve sürüm senkronu dahil) -> `OK`; `verify_all.py` 1-2. aşamalar geçti, 3. aşama Antigravity Desktop açık olmadığı için (`language_server` yok) çalıştırılamadı. Yalnızca belge değişikliği.

---

### [2026-12-21 23:38] - 50. Repo Bütünlük Testleri, 2.42.0 Model Regresyonları ve Markdown Denetimi
- **Repo bütünlük birim testleri (`tests/test_repo_integrity.py`):** `config.SERVER_VERSION` değerinin `pyproject.toml`, `.codex-plugin/plugin.json`, `SECURITY.md`, `README.md`, `README.tr.md` ve `tests/verify_all.py` ile senkron olduğunu; izlenen tüm Markdown dosyalarındaki yerel dosya/görsel bağlantıları ile iç `#anchor` başlık referanslarının kırık olmadığını ve `README.md` / `README.tr.md` yerel görsel sırasının birebir eşleştiğini CI üzerinde otomatik doğrulayan 3 test eklendi.
- **2.42.0 model algılama regresyon testi (`tests/test_v241_enhancements.py`):** `Gemini Hydrogen (High)`, `Orchestrator (Neon)`, `Orchestrator (Carbon)`, `Claude Opus 5.5 (XHigh)`, `Claude Sonnet 5.5` ve `Hydrogen XHigh` için `detectActiveModelGroup` Node.js regresyon testi eklendi.
- **Dokümantasyon & arşivleme (`docs/TODO.DONE.md`, `docs/archive/todo.done/2026-12.md`, `AGENTS.md`):** Tüm `.md` dosyaları link/anchor/görsel paritesi açısından doğrulandı (`0` kırık bağlantı); 35. kayıt `2026-12` arşivine taşındı.
- **Doğrulama:** `make verify` (`132` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK`.

---

### [2026-12-20 14:58] - 49. v1.10.4 Saf MCP Yaşam Döngüsü: Windows Startup `.vbs` ve `--watch-only` Kaldırıldı
- **Bağımsız arka plan başlatıcısı kaldırıldı (`scripts/install-windows-startup.cmd`, `scripts/install.ps1`, `main.py`, `src/ui_watcher.py`, `src/self_update.py`, `src/update/`):** Eski Windows login `.vbs` başlatıcısı (`-WithStartup`, `--with-startup`) ve `--watch-only` / `respawn_watch_only_daemon()` kodu tamamen kaldırıldı; sunucu artık tüm platformlarda yalnızca host (Antigravity Desktop) tarafından başlatılıp kapatılan standart bir MCP stdio süreci olarak çalışır.
- **Eski kurulumlar için güvenli temizlik & uyarı (`src/windows_setup.py`, `src/update/reload.py`):** Ortak `detect_legacy_windows_startup_vbs()` (`os.lstat` + `OSError` korumalı) ve `remove_legacy_windows_startup_vbs()` (symlink reddi, `FileNotFoundError` TOCTOU koruması) eklendi; `--install-windows` eski `.vbs` dosyasını otomatik temizler, `update_server` ise diskte varsa kullanıcıyı uyarır.
- **Belgeler & sürüm (`v1.10.4`):** `README.md`, `README.tr.md`, `SECURITY.md`, `AGENTS.md`, `docs/NOTES.md` ve `docs/STRUCTURE.md` altına geçiş/kaldırma notu ve PowerShell temizleme komutu eklendi; tüm sürüm dosyaları `1.10.4`'e senkronize edildi.
- **Doğrulama:** Bağımsız Pro kod incelemesi bulguları giderildi; `make verify` (`128` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK`.

---

### [2026-12-20 14:23] - 48. Antigravity 2.42.0 Rutin Kontrolü ve `Gemini Helium` / `XHigh` Model Algılama (Issue #23, PR #24)
- **Model & efor soneki desteği (`src/ui/js/03_quota.js`, PR #24):** Antigravity Desktop `2.42.0` ile gelen `Gemini Helium` modeli `fallbackBtnRe` ve Gemini anahtar kelime yedeğine, `XHigh` efor seviyesi ise `normalizeModelLabel()` sonek temizleme regex'lerine eklendi.
- **Testler (`tests/test_v241_enhancements.py`):** Boş grup açıklaması altında hem `aria-label` (`Helium (XHigh)`) hem buton-tarama yedeği (`Helium XHigh`) için `test_helium_and_xhigh_active_model_detection` eklendi.
- **Rutin kontrol & doğrulama:** Antigravity `2.42.0` ikilisindeki RPC/proto sembolleri, DOM başlık barı (`@container/titlebar`), sürüm senkronu ve markdown bağlantıları doğrulandı; `make verify` (`128` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK`. Yalnızca kenar durum düzeltmesi olduğu için yeni release (`v1.10.4`) bir sonraki anlamlı değişiklikle birleştirilmek üzere bekletildi.

---

### [2026-12-19 20:06] - 47. v1.10.3 Split-Pane Ping-Pong, Yerleşik Tarayıcı Kart Kırpılması ve CDP Hedef Filtresi Düzeltmeleri
- **Split-pane osilasyon (ping-pong) düzeltmesi (`src/ui/js/04_layout.js`, `src/ui/js/05_badge_lifecycle.js`):** Sağda yerleşik tarayıcı veya belge açıkken badge'in `side-panel-drag-spacer`'ı daraltıp sol ↔ sağ zıplaması çözüldü (`effectiveSpacerWidth` artık badge genişliği + margin + flex/grid `gap` değerini hesaba katarak badge'in varlığından bağımsız ölçülür, `16px` histerezis uygulanır ve `syncBadgeMarginRight` ile spacer yanında `marginRight: "4px"` korunur).
- **Çoklu sohbet penceresinde en geniş başlık barı seçimi (`src/ui/js/04_layout.js`):** `queryWidestBar()` eklendi; yan yana 2+ sohbet penceresi açıkken `isVisibleHeaderRect` ile görünür ve en geniş `@container/titlebar` (`+16px` histerezis) seçilir, ekran dışı veya `0` genişlikli adaylar elenir. Özel `AGY_TARGET_BAR_SELECTOR` ilk DOM eşleşmesini korur.
- **Yerleşik tarayıcı `WebContentsView` kart/balon koruması (`src/ui/js/02_card.js`):** `getBrowserOcclusionRight()` ile `[data-testid="builtin-browser-pane"]` görünür ve çakışıyorsa hover kartı ve güncelleme baloncuğu `pane.left - 8` soluna clamp edilir; dar sol panellerde `maxWidth` + `overflowX: auto` uygulanır.
- **CDP hedef filtresi sıkılaştırması (`src/detect/cdp.py`):** `_is_antigravity_app_target()` eklendi; yalnızca loopback (`127.0.0.1`/`localhost`/`::1`) veya `file:`/`vscode-file:` URL'li ve başlığında `antigravity` geçen gerçek pencere hedefleri kabul edilir, bozuk URL (`ValueError`) ve yerleşik tarayıcı sekmeleri (`google.com`, yerel dev sunucular) güvenle reddedilir.
- **Doğrulama:** Bağımsız kod incelemesi bulguları giderildi, `tests/test_v241_enhancements.py` içine 5 yeni regresyon testi eklendi; `make verify` (`127` birim testi + `8/8` entegrasyon) -> `ALL_OK`.

---

### [2026-12-17 00:59] - 46. v1.10.2 Antigravity 2.41.1 Uyumluluk İyileştirmeleri (`@container/titlebar`, `bankedResets`/`overageInfo`, `GetUserQuotaSummary` Fallback, Dinamik Kart Başlıkları)
- **Varsayılan başlık barı seçicisi & split-view önceliği (`config.py`, `src/ui/payload.py`, `src/ui/js/04_layout.js`, `README*.md`):** `DEFAULT_TARGET_BAR_SELECTOR` `[class*="@container/titlebar"]` olarak güncellendi (`[data-testid="title-menu-bar"]` fallback listesinde korundu). Varsayılan seçicide split-view `side-panel-drag-spacer` önceliği korunurken, özel `AGY_TARGET_BAR_SELECTOR` geçersiz kılmalarında özel seçici önce değerlendirilir (`--dom-report` artık `target_bar_selector_matches: true`).
- **İsteğe bağlı `bankedResets` & `overageInfo.enabled` desteği (`src/models.py`, `src/quota_client.py`, `src/ui/js/02_card.js`, `src/ui/js/03_quota.js`):** Antigravity 2.41.1 `language_server` proto şemasından doğrulanan `bankedResets` ve dış zarf `overageInfo.enabled` alanları defansif olarak ayrıştırılıp yalnızca aktif/mevcut olduğunda hover kartında (`escapeHtml` korumalı) ve `QuotaReport` içinde gösterilir; yokken arayüz değişmez.
- **`RetrieveUserQuotaSummary` → `GetUserQuotaSummary` RPC yedeği (`src/quota_client.py`, `src/ui/js/01_state.js`, `src/ui/js/03_quota.js`):** Yalnızca HTTP `404`/`501` veya ConnectRPC `unimplemented` yanıtında `GetUserQuotaSummary` (`summary` sarmalayıcısı açılarak) denenir ve geçiş bir kez loglanır; bağlantı/zaman aşımı hatalarında çift bekleme yapılmaz.
- **Dinamik hover kartı grup başlıkları (`src/ui/js/02_card.js`):** Sabit `NAMES` eşlemesi yerine `formatGroupTitle()` ile `displayName` üzerinden sondaki `models` temizlenir (`Claude and GPT` → `Claude / GPT`, ayrı `Claude Models` / `GPT Models` gruplarında kendi adları korunur).
- **Doğrulama:** `make verify` (`122` birim testi + `8/8` entegrasyon) ve `verify_all.py --strict-cdp` -> `ALL_OK`.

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
