# Quantora liste alarmı

TradingView, koşulu sağlayan her hisse için Quantora’ya bir JSON paketi gönderir. Alıcı hem gelen JSON’u hem de masaüstünün kullanacağı sayısal veriyi SQLite’a kaydeder. Telegram iletisi aynı işlemde sıraya alınır. Masaüstü açıkken yeni sinyaller yerel Qwen ile analiz edilir.

## Windows’ta alıcı

Quantora dosyalarının bulunduğu klasörde PowerShell açın. Webhook anahtarını bir kez üretin ve sonraki çalıştırmalarda aynı değeri kullanın. Alıcı bu anahtarla gelen istekleri doğrular.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:LENS_WEBHOOK_SECRET = Read-Host 'Quantora webhook anahtarı'
$env:TELEGRAM_BOT_TOKEN = Read-Host 'Mevcut Telegram bot tokenı' -MaskInput
$env:TELEGRAM_CHAT_ID = Read-Host 'Telegram sohbet kimliği'
python lens_telegram.py --quantora
```

Alıcı `127.0.0.1:8080` adresinde dinler. TradingView’in ulaşabilmesi için bu porta yönlendiren bir genel HTTPS adresi gerekir. HTTPS yönlendirmesini kurarken uç nokta sertifikasını ve URL’nin erişilebilirliğini doğrulayın. Bot tokenı yalnızca alıcının çalıştığı bilgisayarda kullanılır.

## TradingView’de alarm

1. Güncel `quantora-signal-v2.pine` kodunu Pine Editör’e kaydedip grafiğe ekleyin.
2. İzleme listenizi seçip koşul olarak **Quantora Liste AL** seçin. **Her mum kapanışında bir kez** tetiklemeyi ve 5 dakika gibi bir dakika periyodunu kullanın.
3. Alarmın **Mesaj** alanına otomatik gelen JSON’u olduğu gibi bırakın.
4. Webhook URL’si olarak `https://GENEL-ADRES/quantora?token=WEBHOOK-ANAHTARI` girin. URL’deki anahtar alıcıyı başlatırken kullandığınız değer olmalıdır.
5. Yeni alarmı doğruladıktan sonra aynı hisseleri gönderen eski doğrudan Telegram alarmını duraklatabilirsiniz.

Paket, kapanan sinyal mumunun OHLCV verisini, puanları, RSI, MACD, ADX, ATR, göreli hacim, hızlı EMA, Supertrend, stop ve iki hedefi içerir. XU100 için gün içi grafikte önceki işlem gününün kapanışı ve EMA 50 değeri kullanılır. Liste alarmı geçmiş mumları topluca göndermez. Geçmiş mumlar için grafik CSV’si ayrı bir veri kaynağıdır.
