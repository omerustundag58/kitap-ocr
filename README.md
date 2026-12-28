# Kitaplar → AI ile Okunabilir Markdown

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/OCR-Qwen3--VL%208B-7C3AED" alt="Qwen3-VL OCR">
  <img src="https://img.shields.io/badge/LLM-Qwen3--14B-0EA5E9" alt="Qwen3 14B">
  <img src="https://img.shields.io/badge/llama.cpp-Vulkan-111111" alt="llama.cpp Vulkan">
  <img src="https://img.shields.io/badge/lisans-MIT-green" alt="MIT lisansı">
</p>

Kitap PDF'lerini yapay zekânın doğrudan okuyabileceği temiz Markdown'a çeviren, bölümlere/temalara ayıran ve yerel bir LLM (Qwen3) ile kitap üzerinden sohbet etmeyi sağlayan araç seti.

Formül yoğun kitaplar PDF metin katmanından düzgün çıkmadığı için **Qwen3-VL-8B** görsel dil modeliyle OCR edilir; denklemler LaTeX'e çevrilir. Örnek/başlangıç kümesi olarak MEB 9. sınıf ders kitapları (tymm.meb.gov.tr) üzerinde geliştirilip test edildi.

## Akış

```
PDF (herhangi bir kitap; indir.py ile MEB TYMM kitapları da inebilir)
  ├─ cevir.py   → metin PDF → temiz Markdown (pymupdf)
  └─ vl_ocr.py  → Qwen3-VL ile sayfa sayfa OCR + LaTeX
→ bol.py  → TEMA/ÜNİTE başlıklarından tema dosyaları + index.json
→ oku.py  → seçilen temayı LLM bağlamına koy, kitapla sohbet et
```

## Dosyalar

| Dosya | Görev |
|---|---|
| `indir.py` | (İsteğe bağlı) MEB TYMM API'den 9. sınıf ana ders kitaplarının PDF'lerini indirir |
| `cevir.py` | Metin tabanlı PDF → temiz Markdown (pymupdf) |
| `vl_ocr.py` | Sayfa sayfa Qwen3-VL OCR; döngü tespiti, cache, resume, LaTeX |
| `bol.py` | Markdown/OCR çıktısını temalara böler, `index.json` yazar |
| `oku.py` | Tema seçip kitapla sohbet (llama-server API, port 8090) |
| `vl-sunucu.sh` | Qwen3-VL llama-server (port 8091) |
| `metin-sunucu.sh` | Qwen3-14B llama-server (port 8090) |

## Gereksinimler

- Python 3.12+, `pip install -r requirements.txt`
- [llama.cpp](https://github.com/ggml-org/llama.cpp) (Vulkan/CUDA; bu projede Intel Arc B580'de Vulkan ile test edildi)
- GGUF modeller (varsayılan dizin `~/.local/share/llama/models/`):
  - `qwen3-vl-8b.gguf` + `qwen3-vl-8b-mmproj-f16.gguf` → OCR
  - `Qwen3-14B-Q4_K_M.gguf` → okuma/sohbet
- `llama-server` varsayılan yolu: `~/.local/opt/llama.cpp/` (`LLAMA_DIR`, `MODEL_DIR` env değişkenleriyle değiştirilebilir)

## Kullanım

```bash
# 1) Kitapları indir
python indir.py            # pdf/ altına
python indir.py --liste    # sadece listele

# 2) Metin tabanlı kitaplar (biyoloji, tarih, coğrafya, edebiyat, ingilizce)
python cevir.py

# 3) Formül yoğun kitaplar (mat-1, mat-2, fizik, kimya) — Qwen3-VL OCR
./vl-sunucu.sh &           # 8091'de llama-server (health: curl 127.0.0.1:8091/health)
python vl_ocr.py           # 1000 sayfa; cache'li, kesilirse kaldığı yerden devam eder
python vl_ocr.py --dongu-tara     # tekrar eden (döngülü) sayfaları listele
python vl_ocr.py --dongu-duzelt   # döngülü sayfaları yeniden çevir

# 4) Temalara böl
python bol.py

# 5) Kitapla sohbet
./metin-sunucu.sh &        # 8090'da metin modeli
python oku.py              # kitap → tema → soru
```

## Notlar

- Kitapların telif hakları Millî Eğitim Bakanlığına aittir; bu depo sadece kodu içerir, kitap verileri (`pdf/`, `ocr/`, `markdown/`) `.gitignore` ile dışlanmıştır.
- `vl_ocr.py` sayfaları `ocr/<kitap>/sayfalar/sayfa-NNNN.md` olarak cache'ler; `ocr/<kitap>/00-kitap.md` birleştirilmiş hâlidir.
- `oku.py`, llama-server'ın OpenAI uyumlu `/v1/chat/completions` uç noktasını kullanır; tema 24K token'dan büyükse parçalara bölünür ve devam için onay ister.
- OCR GPU'yu %100 kullanır; oyun oynanacaksa OCR sunucusu durdurulmalıdır.

## Lisans

MIT — bkz. [LICENSE](LICENSE).
