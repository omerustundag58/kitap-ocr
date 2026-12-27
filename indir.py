#!/usr/bin/env python3
"""MEB TYMM ders kitaplarini indirir (tymm.meb.gov.tr).

Kullanim:
    python indir.py --liste    # 9. sinif kitaplarini listeler
    python indir.py            # ana derslerin PDF'lerini pdf/ altina indirir
"""
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://tymm.meb.gov.tr"
API = BASE + "/Kitap/GetDersKitaplariList"
PDF_DIR = Path(__file__).resolve().parent / "pdf"

# 9. sinif ana dersler (9. sinif ID = 11; kademe = 3)
IDLER = [41, 42, 38, 39, 36, 43, 37, 45, 408]


def liste_cek() -> list[dict]:
    kitaplar, sayfa, seed = [], 1, None
    while True:
        url = f"{API}?page={sayfa}&kademe=ortaogretim"
        if seed:
            url += f"&seed={seed}"
        req = urllib.request.Request(url, headers={"X-Requested-With": "XMLHttpRequest"})
        with urllib.request.urlopen(req, timeout=30) as r:
            veri = json.load(r)
        items = veri.get("items") or []
        if not items:
            break
        kitaplar += items
        seed = veri.get("seed")
        if sayfa >= veri.get("totalPages", 1):
            break
        sayfa += 1
    return kitaplar


def dokuzuncu_sinif(kitaplar: list[dict]) -> list[dict]:
    return [
        k for k in kitaplar
        if 11 in k.get("sinifIds", []) and k.get("kademe") == 3
        and "Öğretmen" not in k["title"] and "Çalışma" not in k["title"]
    ]


def main() -> None:
    kitaplar = dokuzuncu_sinif(liste_cek())
    if "--liste" in sys.argv:
        for k in sorted(kitaplar, key=lambda x: x["title"]):
            print(f"{k['id']:>4}  {k['title']}")
        return
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for k in kitaplar:
        if k["id"] not in IDLER:
            continue
        pdf_url = k["pdfUrl"]
        url = pdf_url if pdf_url.startswith("http") else BASE + pdf_url
        dosya = PDF_DIR / url.rsplit("/", 1)[-1]
        if dosya.exists() and dosya.stat().st_size > 0:
            print(f"[var] {dosya.name}")
            continue
        print(f"[indir] {k['title']} ...")
        try:
            urllib.request.urlretrieve(url, dosya)
            print(f"  -> {dosya.name} ({dosya.stat().st_size // 1_000_000} MB)")
        except Exception as e:
            print(f"  [!] hata: {e}")


if __name__ == "__main__":
    main()
