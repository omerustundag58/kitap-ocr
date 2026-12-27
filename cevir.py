#!/usr/bin/env python3
"""PDF -> temiz Markdown donusturucu (pymupdf).

Iyilestirmeler:
- Dikey/egik (rotated) metin satirlarini atlar (harita etiketlerinin
  "KA / RA / DE / NI / Z" diye hece hece bolunmesini onler).
- Ikon-font / noktalama copu satirlarini atar ('¡', '!(', '¡¡' ...).
- Span'lar arasindaki bosluk kaybini (x konum farkina gore) onarir.
- Sayfalarda tekrar eden ustbilgi/altbilgi satirlarini temizler.
- Ayni sayfada ardisik ayni satirlari tekilleştirir.

Kullanim:
    .venv/bin/python cevir.py               # pdf/ altindaki tum kitaplar
    .venv/bin/python cevir.py pdf/X.pdf ... # secili PDF'ler
"""
from collections import Counter
import re
import sys
from pathlib import Path

import pymupdf

PDF_DIR = Path.home() / "meb-kitaplar" / "pdf"
MD_DIR = Path.home() / "meb-kitaplar" / "markdown"

# sadece noktalama/ikon iceren (harf/rakam olmayan) kisa satirlar
_KOP_RE = re.compile(r"^[^\w\s]{1,8}$", re.UNICODE)
_KONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# MEB PDF fontlarindaki private-use glyphler -> anlamli karakter
_PUA_MAP = {
    "\uf0f5": "ı",
    "\uf098": "↘",
    "\uf097": "↗",
    "\uf096": "•",
    "\uf09f": "•",
    "\uf0fc": "☐",
    "\uf092": "→",
}
_PUA_TRANS = str.maketrans(_PUA_MAP)
_PUA_KALAN = re.compile(r"[\ue000-\uf8ff]")


def cop_satir_mi(s: str) -> bool:
    s = s.strip()
    if not s:
        return True
    if _KOP_RE.fullmatch(s):
        return True
    # ayni 1-2 karakterin tekrari ve icinde harf/rakam yok
    if len(set(s)) <= 2 and not any(c.isalnum() for c in s) and len(s) > 1:
        return True
    return False


def temizle(text: str) -> str:
    """PDF artifaktlarini temizle, okunabilirlik koru."""
    # Bozuk fontlardan gelen U+FFFD zincirlerini temizle (cevap bosluk cizgileri vb.)
    text = re.sub(r"[^\S\n]*\ufffd[^\S\n]*", " ", text)
    text = _KONTROL_RE.sub("", text)
    text = text.translate(_PUA_TRANS)
    text = _PUA_KALAN.sub("", text)
    lines = []
    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s:
            lines.append("")
            continue
        # sadece sayfa numarasi olan satirlar
        if re.fullmatch(r"\d{1,3}", s):
            continue
        if cop_satir_mi(s):
            continue
        lines.append(line)
    out = "\n".join(lines)
    # tire ile bolunen kelimeleri birlestir
    out = re.sub(r"(\w)-\n(\w)", r"\1\2", out)
    # PDF metin katmaninda kaybolan bosluklari onar:
    # 1) noktalama+harf yapisikligi: "yol,akarsu" -> "yol, akarsu"
    out = re.sub(r"([,;:!?])(\w)", r"\1 \2", out)
    # 2) kucuk harften buyuk harfe gecis: "AlanÖlçümleri" -> "Alan Ölçümleri"
    out = re.sub(r"([a-zçğıöşü])([A-ZÇĞİÖŞÜ])", r"\1 \2", out)
    # 3+ boslugu 1'e indir
    out = re.sub(r"[ \t]{2,}", " ", out)
    # 3+ bos satiri 1'e indir
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def satir_metni(spanlar: list) -> str:
    """Bir satirdaki span'lari x-konum farkina gore bosluklu birlestir."""
    parcalar = []
    onceki_x1 = None
    for span in spanlar:
        t = span.get("text", "")
        if not t.strip():
            continue
        x0, _, x1, _ = span["bbox"]
        size = span.get("size", 10)
        if onceki_x1 is not None and parcalar:
            if x0 - onceki_x1 > max(1.5, size * 0.18) and not parcalar[-1].endswith(" "):
                parcalar.append(" ")
        parcalar.append(t)
        onceki_x1 = x1
    return "".join(parcalar).strip()


def to_markdown(page: pymupdf.Page, istat: Counter) -> str:
    """Sayfa metnini cikar; basliklarin buyuklugune gore markdown # ekle."""
    d = page.get_text("dict")
    parts = []
    onceki = None
    for block in d["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            dx, dy = line.get("dir", (1.0, 0.0))
            if abs(dy) > 0.05 or dx < 0:
                istat["rotated"] += 1
                continue
            txt = satir_metni(line["spans"])
            if not txt or cop_satir_mi(txt):
                if txt:
                    istat["cop"] += 1
                continue
            if onceki is not None and txt == onceki:
                istat["tekrar"] += 1
                continue
            onceki = txt
            size = max((s.get("size", 0) for s in line["spans"]), default=10)
            if size >= 20:
                parts.append(f"\n## {txt}\n")
            elif size >= 16:
                parts.append(f"\n### {txt}\n")
            else:
                parts.append(txt)
        parts.append("\n")
    return temizle("".join(parts))


def main() -> None:
    if len(sys.argv) < 2:
        pdfs = sorted(PDF_DIR.glob("*.pdf"))
        if not pdfs:
            print(f"PDF yok: {PDF_DIR} icerisine kitaplarin PDF'lerini koy.")
            sys.exit(1)
        for p in pdfs:
            cevir_bir(p)
        return
    for arg in sys.argv[1:]:
        cevir_bir(Path(arg))


def cevir_bir(pdf_path: Path) -> None:
    stem = pdf_path.stem
    out_dir = MD_DIR / stem
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    istat = Counter()

    sayfalar = []
    for i, page in enumerate(doc, 1):
        md = to_markdown(page, istat)
        sayfalar.append(md)

    # Kitaplarda tekrar eden kisa ustbilgi/altbilgi satirlarini bul
    esik = max(5, int(doc.page_count * 0.3))
    frekans = Counter()
    for md in sayfalar:
        for l in {x.strip() for x in md.splitlines() if x.strip()}:
            frekans[l] += 1
    baslik_tekrar = {l for l, c in frekans.items() if c >= esik and len(l) < 70}
    if baslik_tekrar:
        temizlenmis = []
        for md in sayfalar:
            satirlar = [l for l in md.splitlines() if l.strip() not in baslik_tekrar]
            temizlenmis.append("\n".join(satirlar))
        sayfalar = temizlenmis

    all_md = [f"# {stem}\n"]
    for i, md in enumerate(sayfalar, 1):
        if md.strip():
            all_md.append(f"\n<!-- sayfa {i} -->\n\n{md}\n")

    full = "\n".join(all_md)
    (out_dir / "00-kitap.md").write_text(full, encoding="utf-8")

    chars = len(full)
    print(f"[OK] {stem}: {doc.page_count} sayfa, {chars:,} karakter, ~{chars // 4:,} token | "
          f"atilan: rotated={istat['rotated']} cop={istat['cop']} tekrar={istat['tekrar']} "
          f"ustbilgi={len(baslik_tekrar)}")


if __name__ == "__main__":
    main()
