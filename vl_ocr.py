#!/usr/bin/env python3
"""GPU (Arc B580 / Vulkan) uzerinden Qwen3-VL ile kitap OCR.

Sayfalari goruntuye cevirip llama-server (port 8091) ile transkribe eder.
Denklemler LaTeX olarak cikar. Sayfa basina cache dosyasi -> yarida
kalinirsa tekrar calistirildiginda kaldigi yerden devam eder.

Kullanim:
    vl_ocr.py                     # KITAPLAR listesini cevir (cache'e gore devam)
    vl_ocr.py kitap.pdf           # sadece o kitabi cevir
    vl_ocr.py --dongu-tara        # cache'te tekrar dongusu olan sayfalari listele
    vl_ocr.py --dongu-duzelt      # dongulu sayfalari yeniden cevir + kitabi birlestir
    vl_ocr.py --supheli-tara      # uydurma link/kod/placeholder iceren sayfalari listele
    vl_ocr.py --supheli-duzelt    # onlari yeni prompt'la yeniden cevir + birlestir

Cikti: ocr/<kitap>/00-kitap.md
"""
import base64
import json
import re
import subprocess
import sys
import os
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

BASE = Path.home() / "meb-kitaplar"
PDF_DIR = BASE / "pdf"
OUT_DIR = BASE / "ocr"
API = "http://127.0.0.1:8091/v1/chat/completions"
HEALTH = "http://127.0.0.1:8091/health"
DPI = 150
PARALEL = int(os.environ.get("VL_PARALEL", "4"))

_yerel = threading.local()  # her thread kendi pymupdf.Document'ini acar

KITAPLAR = [
    "matematik-9sinif-ders-kitabi-1kitap_20261006_102913_502.pdf",
    "matematik-9sinif-ders-kitabi-2kitap_20261006_104711_394.pdf",
    "fizik-dersi-9sinif-ders-kitabi_20261006_194425_076.pdf",
    "kimya-9sinif-ders-kitabi_20260908_105401_982.pdf",
]

PROMPT = ("Bu ders kitabı sayfasını Markdown'a transkribe et. "
          "SADECE sayfada yazılı olan metni yaz; görmediğin hiçbir içerik, değer, çözüm veya ölçü uydurma. "
          "Denklemleri, kesirleri ve kökleri LaTeX ($...$) olarak, tam göründükleri gibi yaz. "
          "Türkçe karakterleri doğru kullan (ğ, ş, ı, İ, ç, ö, ü). "
          "Başlıkları Markdown başlığı yap. Sadece sayfa içeriğini ver, yorum ekleme. "
          "Sayfa numarasını yazma. "
          "Resim, şekil, grafik, harita, fotoğraf gibi görsellerin içeriğini anlatma veya tahmin etme; "
          "onların yerine sadece [ŞEKİL] yaz. "
          "Hiçbir görsel bağlantı/URL, placeholder, image linki, TikZ/Mermaid/ASCII çizim kodu veya ``` kodu yazma. "
          "Aynı satırı tekrar etme.")

# deneme basina istek ayarlari (dongu/tasma halinde ceza ve sicaklik artar)
DENEME_AYARLARI = [
    {"temperature": 0.0, "repeat_penalty": 1.05, "repeat_last_n": 256, "max_tokens": 2500},
    {"temperature": 0.3, "repeat_penalty": 1.20, "repeat_last_n": 256, "max_tokens": 2500},
    {"temperature": 0.5, "repeat_penalty": 1.35, "repeat_last_n": 512, "max_tokens": 3000},
]

# tablo/diyagram ayirici satirlari (dongu sayilmaz)
_AYIRICI = re.compile(r"^[\s\-:|=─━═╬╪┼┌┐└┘├┤┬┴▶►•*·]+$")
_DESEN = re.compile(r"(.{6,120}?)\1{5,}")


def dongu_var(metin: str) -> bool:
    """Metinde tekrar dongusu var mi? (tablo/tire ayiricilari haric)"""
    satirlar = [s.strip() for s in metin.splitlines()]
    # ardisik ayni satir (orn. 400 kez "│     │" veya "- ÇİÇEK: HRV")
    run = 1
    for i in range(1, len(satirlar)):
        s = satirlar[i]
        if s and s == satirlar[i - 1]:
            run += 1
            if run >= 10:
                return True
        else:
            run = 1
    # ayni satir icinde desen tekrari (sadece bosluk tekrari sayilmaz)
    for s in satirlar:
        if len(s) < 40 or _AYIRICI.match(s):
            continue
        for m in _DESEN.finditer(s):
            if sum(1 for ch in m.group(1) if ch.isalnum()) >= 4:
                return True
    return False


SUPHELI_RE = re.compile(r"placeholder|tikzpicture|\\begin\{tikz|```|!\[[^\]]*\]\(|https?://|mermaid", re.I)


def supheli_var(metin: str) -> bool:
    """Uydurma gorsel linki / kod / placeholder iceren sayfa mi?"""
    return bool(SUPHELI_RE.search(metin))


def _doc_al(pdf_yolu: str) -> pymupdf.Document:
    """Thread'e ozel Document (pymupdf thread-safe degil)."""
    if getattr(_yerel, "pdf", None) != pdf_yolu:
        _yerel.doc = pymupdf.open(pdf_yolu)
        _yerel.pdf = pdf_yolu
    return _yerel.doc


def _gonderi(b64: str, ayar: dict) -> bytes:
    return json.dumps({
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            {"type": "text", "text": PROMPT}]}],
        **ayar,
    }).encode()


def transkribe(i: int, pdf_yolu: str, cache_diz: Path, zorla: bool = False) -> str:
    cache = cache_diz / f"sayfa-{i+1:04d}.md"
    if not zorla and cache.exists() and cache.stat().st_size > 20:
        return cache.read_text(encoding="utf-8")
    try:
        doc = _doc_al(pdf_yolu)
        pix = doc[i].get_pixmap(dpi=DPI)
        b64 = base64.b64encode(pix.tobytes("png")).decode()
    except Exception as e:
        print(f"  [!] sayfa {i+1} render hatasi: {e!r}", flush=True)
        return f"<!-- sayfa {i+1}: render hatasi -->"
    son_hata = ""
    for deneme, ayar in enumerate(DENEME_AYARLARI):
        try:
            gonderi = _gonderi(b64, ayar)
            req = subprocess.run(["curl", "-s", "-m", "600", API, "-H", "Content-Type: application/json", "-d", "@-"],
                                 input=gonderi, capture_output=True)
            veri = json.loads(req.stdout)
            secim = veri["choices"][0]
            cevap = unicodedata.normalize("NFC", (secim["message"]["content"] or "").strip())
            if not cevap:
                raise ValueError("bos cevap")
            if secim.get("finish_reason") == "length":
                raise ValueError("finish=length (tasma/dongu)")
            if dongu_var(cevap):
                raise ValueError("tekrar dongusu tespit edildi")
            if cevap.startswith("```markdown"):
                cevap = cevap.removeprefix("```markdown").removesuffix("```").strip()
            cache.write_text(cevap, encoding="utf-8")
            return cevap
        except Exception as e:
            son_hata = f"{type(e).__name__}: {e}"
            if deneme < len(DENEME_AYARLARI) - 1:
                time.sleep(3)
    print(f"  [!] sayfa {i+1} OCR hatasi ({len(DENEME_AYARLARI)} deneme): {son_hata}", flush=True)
    return f"<!-- sayfa {i+1}: OCR hatasi -->"


def birlestir(stem: str, cache_diz: Path, out_diz: Path) -> None:
    dosyalar = sorted(cache_diz.glob("sayfa-*.md"),
                      key=lambda f: int(re.search(r"sayfa-(\d+)", f.name).group(1)))
    parcalar = [f"# {stem}\n"]
    for f in dosyalar:
        no = int(re.search(r"sayfa-(\d+)", f.name).group(1))
        parcalar.append(f"\n<!-- sayfa {no} -->\n\n{f.read_text(encoding='utf-8')}\n")
    (out_diz / "00-kitap.md").write_text("\n".join(parcalar), encoding="utf-8")
    print(f"[OK] {stem}: {len(dosyalar)} sayfa birlestirildi", flush=True)


def kitap_ocr(pdf_adi: str) -> None:
    stem = pdf_adi.removesuffix(".pdf")
    out_diz = OUT_DIR / stem
    cache_diz = out_diz / "sayfalar"
    cache_diz.mkdir(parents=True, exist_ok=True)
    pdf_yolu = str(PDF_DIR / pdf_adi)
    doc = pymupdf.open(pdf_yolu)
    n = doc.page_count
    doc.close()

    hazir = len(list(cache_diz.glob("sayfa-*.md")))
    print(f"[BASLA] {stem}: {n} sayfa ({hazir} cache'te), paralel={PARALEL}", flush=True)

    done = 0
    with ThreadPoolExecutor(max_workers=PARALEL) as ex:
        for _ in ex.map(lambda i: transkribe(i, pdf_yolu, cache_diz), range(n)):
            done += 1
            if done % 25 == 0:
                print(f"  {stem}: {done}/{n}", flush=True)

    birlestir(stem, cache_diz, out_diz)


def dongu_tara(duzelt: bool = False) -> None:
    """Tum OCR cache'lerinde dongulu sayfalari bul; duzelt=True ise yeniden cevir."""
    for pdf_adi in KITAPLAR:
        stem = pdf_adi.removesuffix(".pdf")
        out_diz = OUT_DIR / stem
        cache_diz = out_diz / "sayfalar"
        if not cache_diz.exists():
            continue
        bozuk = [f for f in sorted(cache_diz.glob("sayfa-*.md"))
                 if dongu_var(f.read_text(encoding="utf-8"))]
        if not bozuk:
            continue
        numaralar = [int(re.search(r"sayfa-(\d+)", f.name).group(1)) for f in bozuk]
        print(f"[DONGU] {stem}: {len(bozuk)} sayfa -> {numaralar}", flush=True)
        if not duzelt:
            continue
        pdf_yolu = str(PDF_DIR / pdf_adi)
        with ThreadPoolExecutor(max_workers=min(len(bozuk), PARALEL)) as ex:
            for no in numaralar:
                ex.submit(transkribe, no - 1, pdf_yolu, cache_diz, True)
        # sonucu dogrula
        kalan = [f.name for f in bozuk if dongu_var(f.read_text(encoding="utf-8"))]
        print(f"  {'[!] hala dongulu: ' + str(kalan) if kalan else '[OK] hepsi temiz'}", flush=True)
        birlestir(stem, cache_diz, out_diz)


def supheli_tara(duzelt: bool = False) -> None:
    """Uydurma link/kod/placeholder iceren sayfalari bul; duzelt=True ise yeniden cevir."""
    for pdf_adi in KITAPLAR:
        stem = pdf_adi.removesuffix(".pdf")
        out_diz = OUT_DIR / stem
        cache_diz = out_diz / "sayfalar"
        if not cache_diz.exists():
            continue
        bozuk = [f for f in sorted(cache_diz.glob("sayfa-*.md"))
                 if supheli_var(f.read_text(encoding="utf-8"))]
        if not bozuk:
            continue
        numaralar = [int(re.search(r"sayfa-(\d+)", f.name).group(1)) for f in bozuk]
        print(f"[SUPHELI] {stem}: {len(bozuk)} sayfa -> {numaralar}", flush=True)
        if not duzelt:
            continue
        pdf_yolu = str(PDF_DIR / pdf_adi)
        with ThreadPoolExecutor(max_workers=min(len(bozuk), PARALEL)) as ex:
            for no in numaralar:
                ex.submit(transkribe, no - 1, pdf_yolu, cache_diz, True)
        kalan = [f.name for f in bozuk if supheli_var(f.read_text(encoding="utf-8"))]
        print(f"  {'[!] hala supheli: ' + str(kalan) if kalan else '[OK] hepsi temiz'}", flush=True)
        birlestir(stem, cache_diz, out_diz)


def main() -> None:
    r = subprocess.run(["curl", "-s", "-m", "5", HEALTH], capture_output=True, text=True)
    if '"ok"' not in r.stdout:
        print(f"[!] llama-server ayakta degil ({HEALTH}). Once VL sunucusunu baslat.", flush=True)
        sys.exit(1)
    if "--dongu-tara" in sys.argv:
        dongu_tara(duzelt=False)
        return
    if "--dongu-duzelt" in sys.argv:
        dongu_tara(duzelt=True)
        return
    if "--supheli-tara" in sys.argv:
        supheli_tara(duzelt=False)
        return
    if "--supheli-duzelt" in sys.argv:
        supheli_tara(duzelt=True)
        return
    kitaplar = [a for a in sys.argv[1:] if not a.startswith("--")] or KITAPLAR
    for k in kitaplar:
        kitap_ocr(k)


if __name__ == "__main__":
    main()
