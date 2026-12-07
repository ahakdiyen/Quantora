# Quantora

Quantora, Borsa İstanbul hisseleri için TradingView sinyallerini toplayan ve yerel Qwen modeliyle yorumlayan bir Windows masaüstü prototipidir.

- **Quantora Signal** TradingView’de kapanan mumları değerlendirir. Liste alarmı, sinyal mumu ve teknik göstergeleri JSON olarak gönderir.
- **Masaüstü uygulaması** gelen sinyalleri SQLite’ta saklar. Qwen, sinyali otomatik yorumlar. Aynı hisse ve periyoda ait grafik CSV’si yüklenince ikinci bir yorum üretir. İki sonuç ayrı sekmelerde görünür.
- **BIST Smart Screener** TradingView Pine Takipçisi’nde hisse adaylarını filtreleyen ayrı bir araçtır.

## Masaüstünü çalıştırma

Windows’ta Python 3 ve Ollama kurulu olmalı. Ollama çalışırken PowerShell’de proje klasöründen şu komutları çalıştırın.

```powershell
ollama pull qwen3.5:9b
python bist_masaustu.pyw
```

Uygulama ilk açılışta yerel bir SQLite veritabanı oluşturur. **Örnekleri analiz et** ile yerel modeli deneyebilirsiniz. **AI Ayarları** bölümünden analiz komutunu değiştirebilirsiniz.

**Manuel CSV analizi** ile istediğiniz tarih aralığındaki grafiği yerel Ollama ile yorumlatabilirsiniz. Dakika, günlük ve haftalık TradingView dosyalarında grafik periyodu dosya adından okunur. Uygulama mumların fiyat aralığını ve değişimini hesaplar. CSV'deki göstergeler aynı satırdaki fiyatla birlikte değerlendirilir. **AI Ayarları** içinden modele gönderilecek mum limitini değiştirebilirsiniz (varsayılan 200). Sonuç ekranındaki **Debug** düğmesi gerçek komutu ve gönderilen veriyi açar.

Canlı alarmlar ve Telegram bildirimi için [webhook kurulum adımlarını](quantora-webhook.md) izleyin. Grafik dışa aktarımındaki alanlar [CSV sütun rehberinde](quantora-signal-csv.md) açıklanır.

## Kaynak ve lisans

Quantora Signal, roan-maverick tarafından geliştirilen [AI Agent Lens](https://github.com/roan-maverick/tradingview-indicator-for-ai-agents) göstergesinden BIST’e uyarlanmıştır. Türetilen kod için orijinal [MIT bildirimi](LICENSE-AI-Agent-Lens) dahildir.
