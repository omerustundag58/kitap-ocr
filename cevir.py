#!/usr/bin/env python3
"""MEB kitap PDF -> temiz Markdown donusturucu.

Kullanim:
    ~/meb-kitaplar/.venv/bin/python ~/meb-kitaplar/cevir.py pdf/FRONT.pdf

Cikti: markdown/<ayni-isim>/  altinda:
    00-kitap.md   -> tum kitap tek dosya
    sayfa-N.md    -> gerekirse parcali
Ayrica istatistik basar (karakter, tahmini token).
"""
import re
import sys
from pathlib import Path

import pymupdf

PDF_DIR = Path.home() / "meb-kitaplar" / "pdf"
MD_DIR = Path.home() / "meb-kitaplar" / "markdown"


def temizle(text: str) -> str:
    """PDF artifaktlarini temizle, okunabilirlik koru."""
    # Bozuk fontlardan gelen U+FFFD '' zincirlerini temizle (cevap bosluk cizgileri vb.)
    text = re.sub(r"[^\S\n]*\ufffd[^\S\n]*", " ", text)
    lines = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            lines.append("")
            continue
        # Satiri kaplayan tek basina tire: "kelime-\ndevami" -> birlesir (asagida)
        # Baslik/altbilgi gurultuleri: sadece sayfa numarasi olan satirlar
        if re.fullmatch(r"\d{1,3}", line.strip()):
            continue
        lines.append(line)
    out = "\n".join(lines)
    # tire ile bolunen kelimeleri birlestir
    out = re.sub(r"(\w)-\n(\w)", r"\1\2", out)
    # 3+ boslugu 1'e indir
    out = re.sub(r"[ \t]{2,}", " ", out)
    # 3+ bos satiri 1'e indir
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def to_markdown(page: pymupdf.Page) -> str:
    """Sayfa metnini cikar; basliklarin buyuklugune gore markdown # ekle."""
    d = page.get_text("dict")
    parts = []
    for block in d["blocks"]:
        if block.get("type") != 0:
            continue
        for span_block in block["lines"]:
            for span in span_block["spans"]:
                size = span["size"]
                txt = span["text"].strip()
                if not txt:
                    continue
                if size >= 20:  # buyuk baslik
                    parts.append(f"\n## {txt}\n")
                elif size >= 16:
                    parts.append(f"\n### {txt}\n")
                else:
                    parts.append(txt)
        parts.append("\n")
    return temizle("".join(parts))


def main() -> None:
    if len(sys.argv) < 2:
        # arguman yoksa pdf/ altindaki tum kitaplari cevir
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

    all_md = [f"# {stem}\n"]
    for i, page in enumerate(doc, 1):
        md = to_markdown(page)
        if md:
            all_md.append(f"\n<!-- sayfa {i} -->\n\n{md}\n")

    full = "\n".join(all_md)
    # tekrarlanan sayfa ustbilgileri (kitap adi her sayfada) temizle
    (out_dir / "00-kitap.md").write_text(full, encoding="utf-8")

    chars = len(full)
    print(f"[OK] {stem}: {doc.page_count} sayfa, {chars:,} karakter, "
          f"~{chars // 4:,} token -> {out_dir / '00-kitap.md'}")


if __name__ == "__main__":
    main()
