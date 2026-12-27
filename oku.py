#!/usr/bin/env python3
"""MEB kitap okuyucu — Qwen3-14B ile kitabi direkt okuyan sohbet arayuzu.

Kullanim:
    qwen3 &                      # once sunucuyu baslat (port 8090)
    ~/meb-kitaplar/.venv/bin/python ~/meb-kitaplar/oku.py

Tema 32K baglamdan buyukse otomatik parcalara bolunur; 'devam' yazinca
sonraki parcaya gecer.
"""
import json
import sys
import urllib.request
from pathlib import Path

MD_DIR = Path.home() / "meb-kitaplar" / "markdown"
OCR_DIR = Path.home() / "meb-kitaplar" / "ocr"
API = "http://127.0.0.1:8090/v1/chat/completions"
PARCA_TOKEN = 24000  # tema parca boyutu (baglam: 32K)


def sec(menuler: list, baslik: str) -> int:
    print(f"\n{baslik}")
    for i, m in enumerate(menuler, 1):
        print(f"  {i:>2}. {m}")
    while True:
        try:
            n = int(input("Numara: "))
            if 1 <= n <= len(menuler):
                return n - 1
        except ValueError:
            pass
        print("Gecersiz.")


def tema_parcala(metin: str, token_limit: int = PARCA_TOKEN) -> list[str]:
    if len(metin) // 4 <= token_limit:
        return [metin]
    # sayfa yerinde kesmeye calis: paragraf sinirindan bol
    parcalar = []
    hedef = token_limit * 4
    kalan = metin
    while len(kalan) > hedef * 1.1:
        kes = kalan.rfind("\n", 0, hedef)
        if kes < hedef // 2:
            kes = hedef
        parcalar.append(kalan[:kes])
        kalan = kalan[kes:]
    if kalan.strip():
        parcalar.append(kalan)
    return parcalar


def sohbet(mesajlar: list, kitap_adi: str, tema_adi: str) -> None:
    print(f"\n=== {kitap_adi} | {tema_adi}")
    print("Sorularini yaz. Komutlar: /cikis\n")

    while True:
        try:
            soru = input("Sen> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not soru:
            continue
        if soru == "/cikis":
            return

        mesajlar.append({"role": "user", "content": soru})
        req = urllib.request.Request(
            API,
            data=json.dumps({"messages": mesajlar, "temperature": 0.4, "max_tokens": 2048}).encode(),
            headers={"Content-Type": "application/json"},
        )
        print("AI> ", end="", flush=True)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                cevap = json.load(r)["choices"][0]["message"]["content"]
        except Exception as e:
            print(f"\n[!] Sunucu hatasi: {e}\n    'qwen3' sunucusu calisiyor mu?  (curl 127.0.0.1:8090/health)")
            mesajlar.pop()
            continue
        print(cevap.strip(), "\n")
        mesajlar.append({"role": "assistant", "content": cevap})


def kitap_gosterim_adi(d: Path) -> str:
    ad = d.name.split("_2026")[0]
    ad = ad.replace("-ders-kitabi", "").replace("-9sinif", "")
    ad = ad.replace("-1kitap", " (1. Kitap)").replace("-2kitap", " (2. Kitap)")
    ad = ad.replace("-", " ")
    tr = {"turk dili ve edebiyati": "Türk Dili ve Edebiyatı", "cografya": "Coğrafya",
          "biyoloji": "Biyoloji", "ingilizce": "İngilizce", "matematik": "Matematik",
          "fizik": "Fizik", "kimya": "Kimya", "tarih": "Tarih"}
    for k, v in sorted(tr.items(), key=lambda x: -len(x[0])):
        if ad.startswith(k):
            return f"{v} 9. Sınıf{ad[len(k):]}"
    return ad


def main() -> None:
    ocr = {d.name: d for d in OCR_DIR.iterdir() if d.is_dir() and (d / "index.json").exists()} if OCR_DIR.exists() else {}
    md = {d.name: d for d in MD_DIR.iterdir() if d.is_dir() and (d / "index.json").exists()}
    # OCR surumu olan kitabin eski markdown surumunu gosterme
    kitaplar = [(kitap_gosterim_adi(ocr[k]) + "  [OCR]", ocr[k]) for k in sorted(ocr)]
    kitaplar += [(kitap_gosterim_adi(md[k]), md[k]) for k in sorted(md) if k not in ocr]
    if not kitaplar:
        print("once 'bol.py' calistir.")
        sys.exit(1)

    isimler = [i for i, _ in kitaplar]
    k = sec(isimler, "Kitap sec:")
    kitap = kitaplar[k][1]
    indeks = json.loads((kitap / "index.json").read_text(encoding="utf-8"))

    t = sec([f"{u['baslik']}  (~{u['tahmini_token']:,} token)" for u in indeks], "Tema sec:")
    tema = indeks[t]
    metin = (kitap / tema["dosya"]).read_text(encoding="utf-8")
    parcalar = tema_parcala(metin)

    for pi, parca in enumerate(parcalar, 1):
        etiket = f" (Parca {pi}/{len(parcalar)})" if len(parcalar) > 1 else ""
        mesajlar = [
            {"role": "system", "content":
                "Sen omer'in ders calisma asistanisin. Asagida MEB ders kitabindan bir bolum var. "
                "Sorulari SADECE bu metne dayanarak cevapla; metinde olani uydurma, sayfa/konu bilgisi ver. "
                "Ogrenci 9. sinifa gidiyor, anlasilir Turkce konus.\n\n"
                f"KITAP: {kitap.name}\nBOLUM: {tema['baslik']}{etiket}\n\n---\n{parca}\n---"}
        ]
        if len(parcalar) > 1 and pi > 1:
            print(f"[Parca {pi} yuklendi]")
        sohbet(mesajlar, isimler[k], tema["baslik"] + etiket)
        if len(parcalar) > 1:
            devam = input("Sonraki parcaya gec? [e/H]: ").strip().lower()
            if devam != "e":
                return


if __name__ == "__main__":
    main()
