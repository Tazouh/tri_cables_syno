import re
import zipfile

CABLE = re.compile(r"C[A-Z]{2}\d+_[A-Z0-9]+_\d+")
BOITIER = re.compile(r"(?:BPE|PBO|PEO)\d+_[A-Z0-9]+_\d+")


def lire_syno(chemin):
    """Texte d'un fichier Excel (.xlsx / .xlsm), sans module supplementaire."""
    with zipfile.ZipFile(chemin) as z:
        return "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist()
                         if n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/sheet"))


def cables(texte):
    return set(CABLE.findall((texte or "").upper()))


def boitiers(texte):
    return set(BOITIER.findall((texte or "").upper()))
