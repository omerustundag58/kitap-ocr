#!/usr/bin/env python3
"""Kitap Markdown dosyalari icin guvenli Turkce duzeltme.

Katmanlar:
  1) Kural on-temizligi: sekme->bosluk, satir sonu tire birlestirme,
     noktalama bosluklari, coklu bosluk.
  2) TinyFix TR (full, tau=0) — sadece duz metin satirlarinda; matematik,
     tablo, kod, sekil, baslik, link iceren satirlar korunur.
  3) Diff dogrulamasi: sadece Turkce diyakritik degisimi veya bosluk
     ekleme/cikarma kabul edilir; tum kabul/red'ler raporlanir.

Kullanim:
    .venv/bin/python duzelt.py --tara [kitap ...]
    .venv/bin/python duzelt.py --uygula [kitap ...]
Kitap verilmezse markdown/ ve ocr/ altindaki tum 00-kitap.md'ler.
"""
import argparse
import difflib
import re
import sys
import time
from pathlib import Path

KOK = Path.home() / "meb-kitaplar"
MODEL_DIR = Path.home() / ".local/share/tinyfix-tr"
sys.path.insert(0, str(MODEL_DIR))
from tinyfix_tr import TinyFixTR  # noqa: E402

TD_PAIRS = [
    ("i", "ı", "î"), ("s", "ş"), ("c", "ç"), ("g", "ğ"),
    ("o", "ö"), ("u", "ü"), ("a", "â"),
]
DIAKRITIK = {}
for grup in TD_PAIRS:
    for ch in grup:
        for other in grup:
            DIAKRITIK[ch] = other
            DIAKRITIK[ch.upper()] = other.upper()

PROTECT = set("$\\|`<>{}_=*[]/&^%@")
PREFIX_RE = re.compile(
    r"^(\s*(?:[-•·]\s+|\d+[.)]\s+|[a-zçğıöşü]\)\s+)?)(.*)$", re.S)
SENT_RE = re.compile(r"(?<=[.!?…])(\s+)")

# PDF'in bozuk fontundan gelen Private Use Area glyph eslemesi
PUA_MAP = {
    "\uf0f5": "ı",   # dotless i
    "\uf098": "↘",   # falling intonation oku
    "\uf097": "↗",   # rising intonation oku
    "\uf096": "•",   # madde isareti
    "\uf09f": "•",   # madde isareti
    "\uf0fc": "☐",   # onay kutusu
    "\uf092": "→",   # ok
}
PUA_TRANS = str.maketrans(PUA_MAP)
PUA_KALAN = re.compile(r"[\ue000-\uf8ff]")


def ayni_harf(a: str, b: str) -> bool:
    if a == b:
        return True
    return DIAKRITIK.get(a) == b


def degisim_guvenli(eski: str, yeni: str):
    """TinyFix degisikligi kabul edilebilir mi? (bool, sebep)"""
    if eski == yeni:
        return True, ""
    sm = difflib.SequenceMatcher(None, eski, yeni, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        a, b = eski[i1:i2], yeni[j1:j2]
        if op == "replace":
            if len(a) != len(b):
                return False, f"farkli uzunlukta harf degisimi: {a!r}->{b!r}"
            for ca, cb in zip(a, b):
                if not ayni_harf(ca, cb):
                    return False, f"harf degisimi: {ca!r}->{cb!r}"
        elif op == "insert":
            if b.strip() != "":
                return False, f"ekleme: {b!r}"
        elif op == "delete":
            # bosluk silme ("sen de" -> "sende") anlami bozabilir: asla kabul etme
            return False, f"silme: {a!r}"
    return True, ""


def satir_korunur(s: str) -> bool:
    t = s.strip()
    if not t or t.startswith("#") or t.startswith("<!--"):
        return True
    if "ŞEKİL" in t or "http" in t.lower() or "www." in t.lower():
        return True
    if any(ch in t for ch in PROTECT):
        return True
    harf = sum(ch.isalpha() for ch in t)
    if harf < 3 or harf / max(len(t), 1) < 0.55:
        return True
    buyuk = sum(ch.isupper() for ch in t)
    if buyuk / max(harf, 1) > 0.35:
        return True
    return False


def kural_temizle(metin: str) -> str:
    """Metin geneline uygulanan guvenli kural duzeltmeleri."""
    # PUA glyph'leri gercek karakterlere cevir, bilinmeyenleri sil
    metin = metin.translate(PUA_TRANS)
    metin = PUA_KALAN.sub("", metin)
    # satir sonu tire: "kelime-\ndevami" -> "kelimedevami" (kucuk harfle devam)
    metin = re.sub(r"([A-Za-zÇĞİÖŞÜçğıöşü]+)-[ \t]*\n[ \t]*([a-zçğıöşü]{2,})",
                   r"\1\2", metin)
    # sekme -> bosluk
    metin = metin.replace("\t", " ")
    # noktalama oncesi bosluk, sonrasi eksik bosluk
    metin = re.sub(r"[ ]+([,.;:!?])", r"\1", metin)
    metin = re.sub(r"([,;:])(?=[A-Za-zÇĞİÖŞÜçğıöşü])", r"\1 ", metin)
    metin = re.sub(r"([.!?])(?=[A-ZÇĞİÖŞÜ])", r"\1 ", metin)
    # coklu bosluk
    metin = re.sub(r"[ ]{2,}", " ", metin)
    return metin


def cumlelere_bol(metin: str):
    parts = SENT_RE.split(metin)
    out = []
    i = 0
    while i < len(parts):
        seg = parts[i]
        sep = parts[i + 1] if i + 1 < len(parts) else ""
        out.append((seg, sep))
        i += 2
    return out


def duzelt_satir(tf, satir: str, kitap: str, no: int, log):
    """Bir satiri kurallara gore duzeltir; (yeni_satir, kabul, red) doner."""
    if satir_korunur(satir):
        return satir, 0, 0
    m = PREFIX_RE.match(satir)
    prefix, body = m.group(1), m.group(2)
    kabul = red = 0
    yeni_body = []
    for seg, sep in cumlelere_bol(body):
        if not seg.strip():
            yeni_body.append(seg + sep)
            continue
        yeni, skor = tf.fix_with_meta(seg, tau=0.0)
        yeni = yeni.rstrip()
        ok, neden = degisim_guvenli(seg, yeni)
        if ok:
            if yeni != seg:
                kabul += 1
                log.append((kitap, no, "KABUL", skor, seg, yeni, ""))
            yeni_body.append(yeni + sep)
        else:
            red += 1
            log.append((kitap, no, "RED", skor, seg, yeni, neden))
            yeni_body.append(seg + sep)
    return prefix + "".join(yeni_body), kabul, red


def kitaplar_bul(verilen):
    if verilen:
        out = []
        for v in verilen:
            p = Path(v).expanduser()
            if not p.is_absolute():
                p = KOK / v
            out.append(p)
        return out
    out = []
    for ust in (KOK / "markdown", KOK / "ocr"):
        if ust.exists():
            out += [d for d in sorted(ust.iterdir())
                    if d.is_dir() and (d / "00-kitap.md").exists()]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kitaplar", nargs="*")
    ap.add_argument("--tara", action="store_true")
    ap.add_argument("--uygula", action="store_true")
    ap.add_argument("--limit", type=int, default=0,
                    help="ilk N satirla sinirla (hizli test)")
    args = ap.parse_args()
    if not args.tara and not args.uygula:
        args.tara = True

    tf = TinyFixTR(str(MODEL_DIR), mode="full")
    toplam_k = toplam_r = 0
    for d in kitaplar_bul(args.kitaplar):
        dosya = d / "00-kitap.md"
        if not dosya.exists():
            print(f"[!] yok: {dosya}")
            continue
        kitap = d.name.split("_2026")[0]
        metin = dosya.read_text(encoding="utf-8")
        satirlar = kural_temizle(metin).splitlines()
        if args.limit:
            satirlar = satirlar[: args.limit]
        log = []
        t0 = time.time()
        yeni_satirlar = []
        for i, s in enumerate(satirlar, 1):
            y, k, r = duzelt_satir(tf, s, kitap, i, log)
            yeni_satirlar.append(y)
            toplam_k += k
            toplam_r += r
        sure = time.time() - t0
        yeni_metin = "\n".join(yeni_satirlar) + ("\n" if metin.endswith("\n") else "")
        rapor = d / "duzeltme-raporu.tsv"
        with rapor.open("w", encoding="utf-8") as f:
            f.write("kitap\tsatir\tdurum\tskor\tonce\tsonra\tneden\n")
            for row in log:
                f.write("\t".join(str(x) for x in row) + "\n")
        print(f"[{'UYGULANDI' if args.uygula else 'TARA'}] {kitap}: "
              f"{len(satirlar)} satir, kabul={sum(1 for r in log if r[2]=='KABUL')}, "
              f"red={sum(1 for r in log if r[2]=='RED')}, {sure:.1f} sn -> {rapor}")
        if args.uygula:
            yedek = d / "00-kitap.orijinal.md"
            if not yedek.exists():
                yedek.write_text(metin, encoding="utf-8")
            dosya.write_text(yeni_metin, encoding="utf-8")
    print(f"TOPLAM: kabul={toplam_k}, red={toplam_r}")


if __name__ == "__main__":
    main()
