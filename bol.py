#!/usr/bin/env python3
"""Kitap markdown'ini tema/unitelere boler.

MEB kitaplarinda basliklar parcali satirlardir: "1." / "TEMA" / "Yaşam".
Ayirici: sayi satiri ile TEMA/UNITE/THEME kelimesi birbirine ~4 satir
mesafedeyse yeni tema baslangici sayar.
"""
import json
import re
from pathlib import Path

MD_DIR = Path.home() / "meb-kitaplar" / "markdown"
OCR_DIR = Path.home() / "meb-kitaplar" / "ocr"
TEMA_KELIME = re.compile(r"^\s*(TEMA|ÜNİTE|UNITE|THEME|TEMAS?)\s*:?\s*$", re.I)
SADECE_SAYI = re.compile(r"^\s*(\d{1,2})\.?\s*$")
# VL-OCR cikti: tema acilis sayfalari "# 1. Tema / Sayılar" (H1/H2) ile baslar;
# sayfa ustbilgileri duz metin oldugu icin onlari yakalamaz.
OCR_TEMA = re.compile(r"^#{1,2}\s*(\d+)\s*[.)]?\s*Tema\b", re.I)


def sayfa_sil(metin: str) -> str:
    return re.sub(r"\n<!-- sayfa \d+ -->\n", "\n", metin)


def tema_baslangicları(metin: str) -> list[int]:
    lines = metin.splitlines()
    # markdown baslik isaretlerini (#) soyerek esles
    ciplak = [re.sub(r"^[#\s]+", "", ln).strip() for ln in lines]
    ofsetler = []  # her satirin karakter ofseti
    pos = 0
    for ln in lines:
        ofsetler.append(pos)
        pos += len(ln) + 1

    tema_idx = [i for i, ln in enumerate(ciplak) if TEMA_KELIME.match(ln)]
    baslangiclar = set()
    for i in tema_idx:
        yakin_sayi = None
        for j in range(max(0, i - 4), min(len(lines), i + 5)):
            m = SADECE_SAYI.match(ciplak[j])
            if m:
                yakin_sayi = j
                break
        # baslangic ofseti: sayi satiri varsa ondan, yoksa tema kelimesinden
        hedef = yakin_sayi if yakin_sayi is not None else i
        baslangiclar.add(ofsetler[hedef])
    return sorted(baslangiclar)


def baslik_cek(metin: str, baslangic: int, bitis: int) -> str:
    """Tema baslangicindaki ilk ~6 satirdan okunur baslik uretir."""
    parca = metin[baslangic:bitis]
    satirlar = [ln.strip() for ln in parca.splitlines()[:6] if ln.strip()]
    temiz = [re.sub(r"^[#\s]+", "", s) for s in satirlar]
    temiz = [s for s in temiz if s and s not in ("TEMA", "ÜNİTE")]
    return re.sub(r"\s+", " ", " ".join(temiz))[:60]


def bol(kitap_dizini: Path) -> None:
    full = (kitap_dizini / "00-kitap.md").read_text(encoding="utf-8")
    full = sayfa_sil(full)

    baslar = tema_baslangicları(full)
    if not baslar:
        print(f"[!] Tema bulunamadi: {kitap_dizini.name}")
        return

    # birbirine cok yakin (<500 karakter) baslangiclari birlestir
    tek = [baslar[0]]
    for b in baslar[1:]:
        if b - tek[-1] > 500:
            tek.append(b)

    indeks = []
    for i, b in enumerate(tek):
        e = tek[i + 1] if i + 1 < len(tek) else len(full)
        parca = full[b:e].strip()
        if len(parca) < 5000:  # cok kucuk parcalar (icindekiler vb.) atla
            continue
        baslik = baslik_cek(full, b, e)
        guvenli = re.sub(r"[^a-zA-Z0-9çğıöşüÇĞİÖŞÜ -]", "", baslik).replace(" ", "-").lower()[:40].strip("-")
        dosya = kitap_dizini / f"tema-{len(indeks)+1:02d}-{guvenli or 'bolum'}.md"
        dosya.write_text(parca, encoding="utf-8")
        indeks.append({"dosya": dosya.name, "baslik": baslik, "tahmini_token": len(parca) // 4})

    if not indeks:
        print(f"[!] Gecerli tema yok: {kitap_dizini.name}")
        return
    (kitap_dizini / "index.json").write_text(json.dumps(indeks, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {kitap_dizini.name}: {len(indeks)} tema")
    for u in indeks:
        print(f"     {u['dosya']:<50} ~{u['tahmini_token']:>7,} token")


def ocr_bol(kitap_dizini: Path) -> None:
    """VL-OCR ciktisini (sayfalar/sayfa-NNNN.md) tema dosyalarina boler."""
    sayfa_dosyalari = sorted((kitap_dizini / "sayfalar").glob("sayfa-*.md"))
    if not sayfa_dosyalari:
        print(f"[!] OCR sayfa yok: {kitap_dizini.name}")
        return
    sayfalar = [f.read_text(encoding="utf-8") for f in sayfa_dosyalari]

    baslangiclar = []
    son_no = 0
    for i, t in enumerate(sayfalar):
        satirlar = [s.strip() for s in t.splitlines() if s.strip()]
        if not satirlar:
            continue
        m = OCR_TEMA.match(satirlar[0])
        if m and int(m.group(1)) > son_no:
            # sayfa ustbilgileri de "# 1. Tema ..." olabiliyor: ayni tema no
            # tekrar gelirse (ustbilgi) yeni tema sayma, sadece artan no kabul et
            son_no = int(m.group(1))
            baslangiclar.append(i)

    if not baslangiclar:
        print(f"[!] OCR tema bulunamadi: {kitap_dizini.name}")
        return

    # eski tema dosyalarini temizle
    for eski in kitap_dizini.glob("tema-*.md"):
        eski.unlink()

    indeks = []
    for k, b in enumerate(baslangiclar):
        e = baslangiclar[k + 1] if k + 1 < len(baslangiclar) else len(sayfalar)
        parca = "\n".join(
            f"<!-- sayfa {b + j + 1} -->\n\n{p.strip()}\n" for j, p in enumerate(sayfalar[b:e])
        ).strip()
        if len(parca) < 5000:
            continue
        ilk = [s.strip() for s in sayfalar[b].splitlines() if s.strip()][0]
        baslik = re.sub(r"^[#\s]+", "", ilk)[:60].strip()
        guvenli = re.sub(r"[^a-zA-Z0-9çğıöşüÇĞİÖŞÜ -]", "", baslik).replace(" ", "-").lower()[:40].strip("-")
        dosya = kitap_dizini / f"tema-{len(indeks)+1:02d}-{guvenli or 'bolum'}.md"
        dosya.write_text(parca, encoding="utf-8")
        indeks.append({"dosya": dosya.name, "baslik": baslik, "tahmini_token": len(parca) // 4})

    if not indeks:
        print(f"[!] OCR gecerli tema yok: {kitap_dizini.name}")
        return
    (kitap_dizini / "index.json").write_text(json.dumps(indeks, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] OCR {kitap_dizini.name}: {len(indeks)} tema")
    for u in indeks:
        print(f"     {u['dosya']:<50} ~{u['tahmini_token']:>7,} token")


def main() -> None:
    import sys
    hedefler = [Path(a) for a in sys.argv[1:]]
    if hedefler:
        for d in hedefler:
            (ocr_bol if (d / "sayfalar").exists() else bol)(d)
        return
    for d in sorted(MD_DIR.iterdir()):
        if d.is_dir() and (d / "00-kitap.md").exists():
            bol(d)
    if OCR_DIR.exists():
        for d in sorted(OCR_DIR.iterdir()):
            if d.is_dir() and (d / "sayfalar").exists():
                ocr_bol(d)


if __name__ == "__main__":
    main()
