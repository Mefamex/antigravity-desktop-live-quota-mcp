# TODO - antigravity-desktop-live-quota-mcp

> **Bağlam ve Amaç (Context Anchor):**
> Google Antigravity Desktop (2.x) uygulamasında menüler altında gizli kalan canlı AI model kotalarını, kalan geri sayım sürelerini ve aktif konuşulan modeli sıfır bağımlılıklı Python MCP sunucusuyla üst başlık çubuğuna (`@container/titlebar` / `[data-testid="title-menu-bar"]`) enjekte eden ve yapay zekâ ajanlarına anlık kota sorgulama araçları sağlayan sistemin geliştirme ve takip listesi.

---

## 📋 Ajan & Geliştirici Kuralları

- **Sıralı İlerleme:** Aktif sprint listesini yukarıdan aşağıya takip et; kapsama girmeyen yan işlere dallanma.
- **Tahmin Yasak:** Varsayımla koda girme; mimari kısıtları ve gerekçeleri [`NOTES.md`](./NOTES.md) dosyasına sabitle.
- **Kırmızı Çizgiler:** `sudo`, veri silme (`rm`), kontrolsüz refaktör veya `git push` izinsiz çalıştırılamaz.
- **Arşivleme Kuralı:** Biten madde `TODO.md`'den çıkarılır; zaman damgası ve doğrulama çıktısıyla [`TODO.DONE.md`](./TODO.DONE.md)'nin **en üstüne** eklenir.
- **Doğrulama Şartı:** `make verify` (`unittest` + `verify_all.py`) veya canlı çalışma kanıtı (Exit code: 0) sunulmadan görev tamamlanamaz.

---

## 🚀 1. Aktif Sprint (Active Sprint)
*Şu anda tüm çekirdek aktif sprint maddeleri tamamlanmış ve `TODO.DONE.md`'ye aktarılmıştır.*

---

## 📌 2. Yüksek Öncelik (High Priority)
*Aktif sprint biter bitmez sırada bekleyen kritik maddeler:*

*(Bekleyen madde yok.)*

---

## 🛠️ 3. Backlog (Medium & Low Priority)
*Sistemi tamamlayıcı geliştirmeler:*

- [ ] **Windows'ta doğrulanacak:** 2.42.0/2.43.x'te exe ve kısayol adı değişti mi? (`antigravity-app.exe` süreç filtresine önlem olarak eklendi, denenmedi.) Windows filtresi `Antigravity IDE.exe`'yi de kabul ediyor, Linux ise IDE'yi dışlıyor; hangisi doğru, bakılmalı.
- [ ] **Eski kota canlı görünüyor:** İstek başarısızsa rozet son değeri yaş ya da hata işareti olmadan çiziyor; Python tarafı `401/403`'ü "No response received" diye gösteriyor. Eskimiş işareti ve token içermeyen ayrı bir yetki hatası (sıradaki en değerli iş).
- [ ] **Takılan portta bekleme:** aday x port x şema x 2 sn; toplam süre sınırı ve `401` sonrası o portu bırakma.
- [ ] **Eski log portları:** süreç portu bulunamazsa eski loglardaki portlara token gönderilebiliyor; yalnız canlı sürecin portları kullanılmalı mı, bakılmalı.
- [ ] **Token adaylarını porta göre süzme (Yusuf, #28):** SSH penceresi ayrı port ve token kullanıyor; sayfa URL portu `language_server` portlarıyla eşlenirse yabancı token hiç denenmez. Aday denemesi durumu zaten çözüyor, bu yalnız iyileştirme.
- [ ] **Elle (tarball) kurulum:** `install.sh` menü girdisini yalnız `/usr/share/applications` altında arıyor.
- [ ] **Rozet eklenemediğinde log uyarısı:** CDP kapalıyken `server.log` sessiz kalıyor; lider süreç nedeni (`diagnose_cdp_status`) bir kez `WARNING` olarak yazmalı.
- [ ] **Kullanıcı Geri Bildirimlerine Göre İnce Ayarlar:** Canlı kullanımda ortaya çıkabilecek font/renk talepleri.

---

## 🔮 4. Gelecek Yol Haritası (Future Roadmap)
*İleride değerlendirilecek uzun vadeli fikir ve genişletmeler (tamamlananlar `TODO.DONE.md`'ye aktarıldı):*

*(Şu anda bekleyen yol haritası maddesi bulunmamaktadır.)*

---

## ❌ 5. İptal / Kapsam Dışı (Rejected)
*Tartışılmış ancak sadelik, arayüz ferahlığı ve mimari tercih gereği vazgeçilmiş kararlar (tekrar gündeme gelmemesi için gerekçesiyle tutulur):*

- ~~**Rozete Tıklayınca Hızlı Menü (Quick Switcher Dropdown):**~~ Basitlik ve kompaktlık ilkesi gereği iptal edildi; tıklama sadece anlık zorlamalı bulut yenilemesi yapmaya odaklandı.
- ~~**Oturum Token Sayacı:**~~ Üst bar alanını gereksiz doldurmamak adına iptal edildi.
- ~~**Bağlam Penceresi (Context Window) Barı:**~~ Odak dağıtmamak adına iptal edildi.
- ~~**Git Durumu & Değişen Dosya Sayacı:**~~ Üst barı gereksiz doldurmamak adına iptal edildi.
- ~~**Ajan Çalışma Durumu (Agent State Spinner):**~~ Gerek görülmediği için iptal edildi.
