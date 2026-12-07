# Quantora Signal v2 · Grafik CSV’si

TradingView’de **Quantora Signal v2** grafiğe ekliyken grafik menüsünden **Grafik verilerini dışa aktar** seçeneğini kullanın. Daha eski mumlar gerekiyorsa önce grafiği sola kaydırıp geçmişi yükleyin. Dosya adındaki sembolü ve zaman dilimini saklayın. Her satır bir grafik mumudur. Kapanışa dayalı analizde `QS2_bar_confirmed = 1` satırlarını kullanın.

TradingView zaman, açılış, yüksek, düşük ve kapanışı kendi başlıklarıyla verir. Aşağıdaki alanların her biri dosyada `QS2_` ile başlar. Örneğin `buy_score` sütununun tam adı `QS2_buy_score` olur. Görünüm ayarlarından EMA veya seviye çizimlerini kapatabilirsiniz.

| Alanlar (ortak ön ek çıkarılmıştır) | Nasıl okunur? |
|---|---|
| `volume`, `volume_avg`, `relative_volume` | Mum hacmi, seçili dönem ortalaması ve hacmin ortalamaya oranı. |
| `ema_fast`, `ema_mid`, `ema_slow`, `session_vwap` | Üç EMA ve gün içi seans VWAP değeri. |
| `rsi`, `macd`, `macd_signal`, `macd_hist`, `adx`, `di_plus`, `di_minus` | Momentum ve yön gücü. |
| `atr`, `atr_pct_rank`, `regime` | ATR, fiyata oranlanan ATR’nin yüzdelik sırası, piyasa durumu. Durum kodları 1 yükseliş, −1 düşüş, 0 yatay, 2 yüksek oynaklık. |
| `supertrend` | Sürekli Supertrend seviyesi. Grafikte çizginin rengi yöne göre değişir. |
| `prev_day_high`, `prev_day_low` | Önceki işlem gününün yükseği ve düşüğü. Günlük ve gün içi grafiklerde geçerli. |
| `pivot_high`, `pivot_low`, `last_swing_high`, `last_swing_low`, `break_up`, `break_down` | Pivot fiyatı onay mumunda görünür. Son onaylı tepe/dip ileri taşınır. Kırılım bayrakları kapanışta 1 olur. |
| `htf_close`, `htf_ema`, `htf_direction` | Üst zaman diliminin son tamamlanmış kapanışı, EMA’sı ve yönü (1 yukarı, 0 eşit, −1 aşağı). |
| `xu100_close`, `xu100_ema50`, `xu100_above_ema50` | Tamamlanmış referans mumunda XU100 kapanışı, EMA 50 ve üstünde olma durumu (1 üstünde, 0 altında/eşit). Günlük ve gün içi grafikte önceki işlem günü kullanılır. |
| `bar_confirmed`, `buy_score`, `sell_score`, `score_threshold` | Mum kapanış durumu, iki yönün 0–100 puanı ve seçili AL eşiği. |
| `entry_allowed`, `entry_reason` | Son kapanışta tüm giriş koşulları sağlanıyorsa 1. Gerekçe kodu aşağıdaki açıklamaya karşılık gelir. |
| `buy_event`, `sell_event`, `t1_event`, `spot_action` | Yeni AL, model SAT ve modelin ilk hedefe ulaşma olayları. Olaylar aynı mumda çakışabilir. Özet eylemde AL 1, SAT −1, olay yoksa 0; çakışmada AL önceliklidir. |
| `signal_entry`, `signal_stop`, `signal_t1`, `signal_t2`, `t1_est_net_pct` | İlk dört alan AL mumunun kapanışından kurulan referans plandır. Tahmini net ilk hedef yüzdesi her uygun fiyatlı mumda iki yönlü maliyeti içerir. |
| `position_open`, `model_entry`, `model_stop`, `model_t1`, `model_t2` | Simülasyonun pozisyon durumu ve açık işlem seviyeleri. Model, giriş sinyalinden sonraki mumun açılışını kullanır. |
| `classic_action`, `model_net_pct`, `classic_net_pct` | Klasik karşılaştırma kuralının eylemi ve seçili test döneminde kapanan işlemler üzerinden iki yöntemin bileşik net getirileri (%). |

**Giriş gerekçesi** paneldeki ilk gerekçeyi sayısal olarak verir.

| Kod | Anlamı | Kod | Anlamı |
|---:|---|---:|---|
| 0 | AL koşulları sağlandı | 7 | Oynaklık sınırı aşıldı |
| 1 | Standart mum grafiği gerekli | 8 | Supertrend aşağı |
| 2 | Seçilen üst zaman dilimi uygun değil | 9 | Eğilim gücü yetersiz |
| 3 | Gösterge geçmişi veya hacim yetersiz | 10 | Alış puanı eşiğin altında |
| 4 | Mumda hacim veya fiyat aralığı yok | 11 | İlk hedefin net hareketi asgari eşiğin altında |
| 5 | Üst zaman diliminin geçmişi yetersiz | 12 | Zorunlu XU100 verisi eksik |
| 6 | Üst zaman dilimi yükselişi onaylamıyor | 13 | Zorunlu XU100 onayı yok |

Örneğin beş kapanış art arda uygun kalırsa `entry_allowed` beşinde de 1 olabilir. `buy_event` yalnızca koşulların ilk kez birlikte sağlandığı kapanışta 1 olur. Bir AL alarmının geçmişini araştırırken bu alanı kullanın.

Boş hücreler anlam taşır. Günlük grafikte seans VWAP, AL olayı olmayan mumda sinyal planı ve açık işlem yokken model seviyeleri boş kalır. Yeterli geçmişi veya kaynak hacmi olmayan göstergeler de boş gelebilir. CSV okuyucusunda bu hücreleri eksik değer olarak saklayın.
