# Etape 3 : OCR avec EasyOCR seul (reseau de neurones), sur les images PRETRAITEES.
#
#   python backend/ocr.py                          (les 30 boites)
#   python backend/ocr.py boite14_tardyferon       (une ou plusieurs boites au choix)
#
# Chaine complete :  redressement.py (detourage)  ->  test_pretraitement.py (eclairage + binarisation)
#                    ->  ocr.py (EasyOCR)  ->  reconnaissance.py / evaluation.py
#
# Entree : resultats/pretraitement/<boite>/<face>_1_eclairage.png   (eclairage corrige, en couleur)
#                                          <face>_2_sombre.png      (binarisation, texte sombre)
#                                          <face>_3_clair.png       (binarisation, texte clair)
#                                          <face>_4_ocr.png         (niveaux de gris)
# Sortie : resultats/ocr/<boite>.txt     (le texte lu sur chaque face, lu ensuite par reconnaissance.py)
#          resultats/easyocr/<boite>/<face><version>_fr.txt et _ar.txt   (copie des mots lus : EasyOCR est
#          lent, une image deja lue n'est pas relue. Supprime ce dossier pour tout relire.)
#
# Installation (une seule fois, dans le venv ; telecharge PyTorch, plusieurs centaines de Mo) :
#   pip install easyocr
#
# Deux lectures par image, car EasyOCR ne peut pas melanger le francais et l'arabe dans un meme lecteur :
#   - francais + anglais : noms en lettres latines, dosages (mg, %)
#   - arabe + anglais    : noms ecrits en arabe
import sys
import time
from pathlib import Path

import cv2 as cv
import numpy as np

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_ENTREE = RACINE / "resultats" / "pretraitement"
DOSSIER_SORTIE = RACINE / "resultats" / "ocr"
DOSSIER_CACHE = RACINE / "resultats" / "easyocr"

# Quelle(s) image(s) pretraitee(s) donner a EasyOCR ? Chaque version ajoutee = 2 lectures de plus (lent).
# A comparer avec evaluation.py : ["_1_eclairage"], ["_4_ocr"], ["_2_sombre"], ["_1_eclairage", "_3_clair"]...
VERSIONS = ["_1_eclairage"]

LECTURES = {"fr": ["fr", "en"], "ar": ["ar", "en"]}     # nom de la lecture -> langues d'EasyOCR
TAILLE = 1600            # EasyOCR est lent sur les grandes images : on les reduit (plus petit = plus rapide)
CONFIANCE = 0.2          # entre 0 et 1 : les mots moins surs sont ignores

_lecteurs = {}           # lecteurs EasyOCR, charges une seule fois


def lecteur(nom):
    if nom not in _lecteurs:
        import easyocr
        _lecteurs[nom] = easyocr.Reader(LECTURES[nom], gpu=False)
    return _lecteurs[nom]


def lire(image, nom):
    """Mots lus par EasyOCR (lecture 'fr' ou 'ar') sur une image."""
    k = TAILLE / max(image.shape[:2])
    if k < 1:
        image = cv.resize(image, None, fx=k, fy=k, interpolation=cv.INTER_AREA)
    mots = []
    for _cadre, texte, confiance in lecteur(nom).readtext(image):
        if confiance > CONFIANCE:
            mots += texte.split()
    return mots


def lire_image(chemin, boite, face, version, nom):
    """Meme chose, mais le resultat est garde dans un fichier : une image n'est lue qu'une fois."""
    cache = DOSSIER_CACHE / boite / f"{face}{version}_{nom}.txt"
    if cache.is_file():
        return cache.read_text(encoding="utf-8").split()
    image = cv.imdecode(np.fromfile(str(chemin), dtype=np.uint8), cv.IMREAD_COLOR)
    mots = lire(image, nom) if image is not None else []
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(" ".join(mots), encoding="utf-8")
    return mots


if __name__ == "__main__":
    if not DOSSIER_ENTREE.is_dir():
        raise SystemExit("Lance d'abord test_pretraitement.py : dossier introuvable " + str(DOSSIER_ENTREE))
    DOSSIER_SORTIE.mkdir(parents=True, exist_ok=True)

    choisies = sys.argv[1:]
    for dossier in sorted(p for p in DOSSIER_ENTREE.iterdir() if p.is_dir()):
        if choisies and dossier.name not in choisies:
            continue
        debut = time.time()
        blocs = []
        for fichier in sorted(dossier.glob("*_1_eclairage.png")):          # une face = ce nom, sans le suffixe
            face = fichier.name.replace("_1_eclairage.png", "")
            for version in VERSIONS:
                chemin = dossier / (face + version + ".png")
                mots = []
                for nom in LECTURES:                                       # d'abord francais, puis arabe
                    mots += lire_image(chemin, dossier.name, face, version, nom)
                blocs.append(f"[{face} | easyocr{version}]\n{' '.join(mots)}\n")
        (DOSSIER_SORTIE / (dossier.name + ".txt")).write_text("\n".join(blocs), encoding="utf-8")
        print(f"{dossier.name:30s} {len(blocs)} lecture(s)  {time.time() - debut:.0f} s")

    print("OCR termine. Textes dans :", DOSSIER_SORTIE)