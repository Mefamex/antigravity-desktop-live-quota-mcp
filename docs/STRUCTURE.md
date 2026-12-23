# STRUCTURE - antigravity-desktop-live-quota-mcp

> Deponun hızlı haritası: hangi klasör ne işe yarar, nereden başlanır. Yalnızca klasör veya temel giriş noktası değişince güncellenir; tam dosya listesi için `git ls-files`. "Neden böyle" soruları [`NOTES.md`](./NOTES.md) dosyasındadır.

<!-- Template: https://github.com/Mefamex/mfmx-project-conventions -->

## 1. Klasörler

```text
- .codex-plugin/         # Plugin kataloğu tanımı (plugin.json)
- .github/               # CI (testler, HOL Plugin Scanner) ve Dependabot
- assets/                # README ve sosyal önizleme görselleri
- docs/                  # Çalışma belgeleri: görevler, notlar, bu harita
    - archive/           # Eski kayıtlar (başlangıçta okunmaz)
- scripts/               # Windows kurulum, CDP kısayolu ve yardımcı betikler
- src/                   # Sunucu modülleri
    - ui/                # Rozet/kart JS kaynakları (js/*.js) ve payload birleştirici
    - update/            # Git, ZIP, kilit/durum ve reload alt modülleri
    - detect/            # Linux/Windows süreç, token ve CDP keşif alt modülleri
- tests/                 # Birim testleri ve verify_all.py entegrasyon zinciri
```

## 2. Temel Giriş Noktaları

```text
- main.py                # MCP stdio sunucusu ve tüm CLI bayrakları
- config.py              # Ayarlar ve SERVER_VERSION
- install.sh             # Linux kurulumu (make install)
- scripts/install.ps1    # Windows kurulumu
- src/mcp_stdio.py       # MCP araçları
- src/ui/payload.py      # Pencereye enjekte edilen rozet ve kota kartı (JS: src/ui/js/*.js)
- src/ui_watcher.py      # Lider arka plan izleyicisi
- Makefile               # make help ile tüm komutlar; commit öncesi make verify
```
