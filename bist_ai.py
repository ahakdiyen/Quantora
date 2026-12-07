"""Quantora'nın yerel Ollama bağlantısı ve örnek sinyal analizi."""

from http.client import HTTPConnection, HTTPException
import json

from bist_lens_db import DB_PATH, chart_context, custom_prompt, dashboard_data, record_analysis, record_chart_result


DEFAULT_PROMPT = """Quantora Signal'in gönderdiği kısa vadeli hisse AL sinyalini Türkçe değerlendir.
Alış puanını, giriş, stop ve hedef seviyelerini, ilk hedefin tahmini net hareketini
ve sinyal anındaki XU100 durumunu tart. Endeksi tek başına karar sebebi yapma.
Yalnızca paketteki verileri kullan. Kaynak demo ise örnek veri olduğunu belirt.
TradingView liste paketinde OHLCV tek bir sinyal mumuna aittir; bu mumu geçmiş seri gibi yorumlama.
Mum geçmişi, hacim, teknik gösterge veya güncel fiyat verilmediyse bunları uydurma.
Veri yetersizse BEKLE de ve hangi bilginin eksik olduğunu belirt.
Kararı, kısa gerekçeyi ve en önemli veri sınırlamasını ayrı alanlarda ver."""

MODEL = "qwen3.5:9b"
HOST = "127.0.0.1"
PORT = 11434

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["AL", "BEKLE", "SAT"]},
        "reason": {"type": "string", "description": "En fazla üç kısa cümle, Türkçe."},
        "limitation": {"type": "string", "description": "Bir kısa cümle, Türkçe."},
    },
    "required": ["decision", "reason", "limitation"],
    "additionalProperties": False,
}


def request_json(path, body, timeout):
    connection = HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        connection.request("POST", path, body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                           headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 404:
            raise ValueError(f"Ollama {MODEL} modelini bulamadı. Kurulu modelleri ollama list ile kontrol et.")
        if response.status != 200:
            detail = response.read(2048).decode("utf-8", errors="replace")
            try:
                detail = json.loads(detail)["error"]
            except (KeyError, TypeError, ValueError):
                detail = response.reason
            raise ValueError(f"Ollama HTTP {response.status} · {detail}")
        data = json.load(response)
        if not isinstance(data, dict):
            raise ValueError("Ollama yanıtı okunamadı.")
        return data
    except TimeoutError as error:
        raise ValueError("Yerel Ollama zamanında yanıt vermedi. Model yükleniyor olabilir.") from error
    except (OSError, HTTPException) as error:
        raise ValueError("Yerel Ollama’ya ulaşılamadı. Ollama uygulamasını açıp tekrar dene.") from error
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Ollama yanıtı okunamadı.") from error
    finally:
        connection.close()


def check_connection():
    details = request_json("/api/show", {"model": MODEL}, timeout=10)
    if details.get("remote_model") or details.get("remote_host"):
        raise ValueError("Seçilen model bulutta çalışıyor. Yerel Qwen modelini kullan.")
    if "completion" not in (details.get("capabilities") or []):
        raise ValueError("Kurulu model metin analizi desteklemiyor.")


def analyze_signal(signal, prompt, chart=None):
    data = {"alarm": json.loads(signal["payload"]), "sinyal_aninda_xu100": signal["index_state"]}
    if chart is not None:
        data["grafik_csv"] = chart
        prompt += ("\nSinyali grafik_csv içindeki kapanmış mumlar ve gösterge değerleriyle yeniden değerlendir. "
                   "Kararını etkileyen somut değişimleri belirt. CSV başlıklarını veri olarak oku. "
                   "Anlamı bilinmeyen göstergeye alım veya satım kuralı atfetme.")
    response = request_json("/api/chat", {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
        "format": RESULT_SCHEMA,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_predict": 768, **({"num_ctx": 16384} if chart is not None else {})},
    }, timeout=240)
    try:
        result = json.loads(response["message"]["content"])
        if not response.get("done") or response.get("done_reason") == "length":
            raise ValueError
        if result["decision"] not in ("AL", "BEKLE", "SAT") or any(
            not isinstance(result[field], str) or not result[field].strip() for field in ("reason", "limitation")
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Qwen beklenen biçimde tamamlanmış bir analiz döndürmedi.") from error
    return {**result, "provider": "Ollama", "model": MODEL, "prompt": prompt}


def analyze_examples(path=DB_PATH, *, repeat=False):
    return analyze_signals(path, source="demo", repeat=repeat)


def analyze_chart(signal, revision, path=DB_PATH):
    chart = chart_context(signal["id"], revision, path)
    check_connection()
    result = analyze_signal(signal, custom_prompt(path) or DEFAULT_PROMPT, chart)
    record_chart_result(signal["id"], revision, result, path)


def analyze_signals(path=DB_PATH, *, source, repeat=False, pending_only=False):
    check_connection()
    prompt = custom_prompt(path) or DEFAULT_PROMPT
    _, signals = dashboard_data(path, source=source)
    completed = 0
    errors = []
    for signal in signals:
        if pending_only and signal["status"] not in (None, "pending"):
            continue
        if signal["status"] == "complete" and not repeat:
            continue
        try:
            result = analyze_signal(signal, prompt)
        except ValueError as error:
            record_analysis(signal, "error", {"error": str(error)}, path)
            errors.append(str(error))
        else:
            record_analysis(signal, "complete", result, path)
            completed += 1
    return completed, errors
