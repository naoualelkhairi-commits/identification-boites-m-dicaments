# Pretraitement de toutes les images (chaine d'evaluation) : correction d'eclairage + binarisation.
#
#   python backend/test_pretraitement.py
#
# Entree : images_sans_fond/ ou images_redressees/ (cree par redressement.py)
# Sortie : resultats/pretraitement/<boite>/<face>_1_eclairage.png, _2_sombre.png, _3_clair.png, _4_ocr.png
from pathlib import Path

import cv2 as cv

from enhancement import ameliorer_image, binarisation_adaptative, image_pour_ocr

RACINE = Path(__file__).resolve().parent.parent

# ===== A CHOISIR =====
# "images_redressees" : boite decoupee ET redressee (etape redressement.py)   <- chaine complete
# "images_sans_fond"  : boite decoupee seulement, perspective non corrigee    <- pour comparer
DOSSIER_IMAGES = RACINE / "images_sans_fond"

DOSSIER_SORTIE = RACINE / "resultats" / "pretraitement"
EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}

if not DOSSIER_IMAGES.is_dir():
    raise SystemExit("Dossier introuvable : " + str(DOSSIER_IMAGES) + "\nLance d'abord redressement.py")

total = 0
for chemin in sorted(DOSSIER_IMAGES.rglob("*")):
    if chemin.suffix.lower() not in EXTENSIONS:
        continue

    image = cv.imread(str(chemin))
    if image is None:
        print("Non lisible :", chemin)
        continue

    # 1. correction d'eclairage (CLAHE) + binarisation adaptative (texte sombre sur fond clair)
    eclairage, binaire_sombre = ameliorer_image(image)
    # 2. meme chose pour le texte clair sur fond colore
    binaire_clair = binarisation_adaptative(eclairage, texte_clair=True)
    # 3. image en niveaux de gris pour l'OCR
    pour_ocr = image_pour_ocr(eclairage)

    dossier = DOSSIER_SORTIE / chemin.parent.name
    dossier.mkdir(parents=True, exist_ok=True)
    nom = chemin.stem
    cv.imwrite(str(dossier / (nom + "_1_eclairage.png")), eclairage)
    cv.imwrite(str(dossier / (nom + "_2_sombre.png")), binaire_sombre)
    cv.imwrite(str(dossier / (nom + "_3_clair.png")), binaire_clair)
    cv.imwrite(str(dossier / (nom + "_4_ocr.png")), pour_ocr)

    total += 1
    print("Traitee :", chemin.parent.name, chemin.name, f"({total})")

print(total, "images traitees. Resultats dans :", DOSSIER_SORTIE)