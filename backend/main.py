# Programme complet : photo(s) d'une boite -> nom + dosage -> verification dans la liste -> voix.
#
# Utilisation (dans le terminal, depuis le dossier du projet) :
#   python backend/main.py chemin/vers/photo.jpeg
#   python backend/main.py dataset/images_medicaments/boite06_rhinofebral     (toutes les faces d'une boite)
# Options :
#   --sans-voix            n'ecrit pas et ne joue pas la voix
#   --sans-redressement    ne corrige pas la perspective (decoupe simple de la boite)
#
# La MEME chaine est appliquee a toute photo (les 30 boites ont seulement servi a la regler) :
#   1. detourage de la boite (rembg) + REDRESSEMENT de la perspective (gauche, droite, angle quelconque)
#   2. orientation : si le texte est couche, on tourne la boite de 90 degres (gauche ou droite)
#   3. pretraitement : correction de l'eclairage (CLAHE) + binarisation adaptative + filtre median
#   4. OCR EasyOCR (francais puis arabe) : le plus gros mot = nom probable, plus les dosages
#   5. verification dans medicaments.xlsx : dans la liste / doute / pas dans la liste, puis voix (FR + AR)
# L'OCR lit d'abord l'image a l'eclairage corrige, puis la binarisee : on s'arrete des que le resultat est SUR.
# En dernier recours, la boite sans redressement est relue (le redressement abime parfois le texte).
# Ce systeme est une aide : il ne remplace pas la verification par un professionnel de sante.
import argparse
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

import cv2 as cv
import numpy as np

import enhancement
import reconnaissance
import redressement

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_VOIX = RACINE / "resultats" / "voix"
DOSSIER_ETAPES = RACINE / "resultats" / "etapes_app"     # images de chaque etape (pour le rapport)
EXTENSIONS = (".jpg", ".jpeg", ".png")

TAILLE_PHOTO_MINI = 1800     # photo plus petite (webcam, capture) : on l'agrandit avant le traitement
TAILLE_PHOTO = 2400          # photo de telephone (4000 px...) reduite des le depart
TAILLE_EASYOCR = 1600        # EasyOCR est lent sur les grandes images : on les reduit
TAILLE_MINI = 1200           # boite decoupee plus petite que ca (boite lointaine sur la photo) : on l'agrandit
CONFIANCE_EASYOCR = 0.2      # entre 0 et 1 : les mots moins surs sont ignores
LANGUES = {"fr": ("fr", "en"), "ar": ("ar", "en")}
MOTS_INUTILES = ["lot", "les", "des", "pour", "par", "sur", "une", "the", "and", "for", "ref", "exp", "mfg"]
MOTS_INUTILES_AR = ["مختبرات", "الصيدلة", "اقراص", "أقراص", "مضاد", "للالتهاب", "للإلتهاب", "علبة", "كبسولات",
                    "شراب", "دواء", "الاستعمال", "الجرعة", "التركيب", "قرصا", "قرص"]

_lecteurs = {}               # lecteurs EasyOCR, charges une seule fois


# ---------- outils images ----------
def lecteur_easyocr(langues):
    """Lecteur EasyOCR (charge une seule fois, puis garde en memoire)."""
    if langues not in _lecteurs:
        import easyocr
        _lecteurs[langues] = easyocr.Reader(list(langues), gpu=False)
    return _lecteurs[langues]


def reduire(image, taille):
    """Reduit l'image si son grand cote depasse `taille` pixels."""
    k = taille / max(image.shape[:2])
    if k < 1:
        image = cv.resize(image, None, fx=k, fy=k, interpolation=cv.INTER_AREA)
    return image


def agrandir(image, taille):
    """Agrandit l'image si son grand cote est inferieur a `taille` (les petites lettres deviennent lisibles)."""
    k = taille / max(image.shape[:2])
    if k > 1:
        image = cv.resize(image, None, fx=k, fy=k, interpolation=cv.INTER_CUBIC)
    return image


def agrandir_photo(image):
    """Photo de faible resolution (webcam, capture du cadre guide) : agrandie en bicubique puis legerement
    nette (masque flou), pour que les lettres aient assez de pixels pour le detourage et l'OCR."""
    if max(image.shape[:2]) >= TAILLE_PHOTO_MINI:
        return image
    grande = agrandir(image, TAILLE_PHOTO_MINI)
    flou = cv.GaussianBlur(grande, (0, 0), 2)
    return cv.addWeighted(grande, 1.6, flou, -0.6, 0)


# ---------- etape 2 : orientation ----------
def sens_du_texte(image):
    """Detection des zones de texte (EasyOCR, sans les lire) : retourne (surface couchee, surface droite).
    Un mot horizontal donne une zone large, un mot couche (boite tournee) une zone haute."""
    horizontales, _libres = lecteur_easyocr(LANGUES["fr"]).detect(image)
    larges = hautes = 0
    for x0, x1, y0, y1 in horizontales[0]:
        aire = (x1 - x0) * (y1 - y0)
        if x1 - x0 > 1.3 * (y1 - y0):
            larges += aire
        elif y1 - y0 > 1.3 * (x1 - x0):
            hautes += aire
    return larges, hautes


def note_de_lecture(image, langue):
    """Note de lisibilite : somme (confiance x longueur) des mots lus (lettres latines pour "fr", arabes pour "ar")."""
    lettres = r"[A-Za-z\u00c0-\u00ff]{3,}" if langue == "fr" else r"[\u0621-\u064A]{3,}"
    note = 0
    for _cadre, texte, confiance in lecteur_easyocr(LANGUES[langue]).readtext(image):
        if confiance > 0.3 and re.fullmatch(lettres, texte.strip()):
            note += confiance * len(texte.strip())
    return note


def orienter(boite):
    """Si le texte est couche, tourne la boite de 90 degres vers la droite ou vers la gauche
    (on garde le sens ou le texte est le mieux lu : francais d'abord, arabe si rien n'est lu)."""
    petite = agrandir(reduire(boite, 800), 800)
    larges, hautes = sens_du_texte(petite)
    if hautes <= larges:                           # texte horizontal : rien a faire
        return boite
    petite = reduire(petite, 640)
    sens = (cv.ROTATE_90_CLOCKWISE, cv.ROTATE_90_COUNTERCLOCKWISE)
    notes = {rotation: note_de_lecture(cv.rotate(petite, rotation), "fr") for rotation in sens}
    if max(notes.values()) == 0:                   # aucun mot latin lu : texte arabe ?
        notes = {rotation: note_de_lecture(cv.rotate(petite, rotation), "ar") for rotation in sens}
    return cv.rotate(boite, max(notes, key=notes.get))


# ---------- etape 3 : pretraitement ----------
def pretraiter(boite):
    """Images envoyees a l'OCR : eclairage corrige (CLAHE) et binarisation adaptative (+ filtre median)."""
    boite = agrandir(reduire(boite, TAILLE_EASYOCR), TAILLE_MINI)
    eclairee = enhancement.corriger_eclairage(boite)
    gris = cv.cvtColor(boite, cv.COLOR_BGR2GRAY)
    fond_sombre = gris[gris > 0].mean() < 100 if (gris > 0).any() else False     # le noir du detourage ne compte pas
    binaire = enhancement.binarisation_adaptative(eclairee, texte_clair=fond_sombre)
    return {"eclairage": eclairee, "binarisation": binaire}


# ---------- etape 4 : OCR ----------
def mot_possible(texte):
    """Vrai si le texte peut etre un nom de medicament : des lettres seulement (latines ou arabes), 3 lettres
    ou plus, et pas un mot courant des boites (comprimes, douleurs, اقراص...)."""
    texte = texte.strip()
    if re.fullmatch(r"[\u0621-\u064A]{3,}", texte):                  # nom ecrit en arabe
        return texte not in MOTS_INUTILES_AR
    if not re.fullmatch(r"[A-Za-z\u00c0-\u00ff]{3,}", texte):       # 3 lettres : des noms comme ADO existent
        return False
    mot = reconnaissance.sans_accent(texte)
    if mot in MOTS_INUTILES:
        return False
    return all(SequenceMatcher(None, c, mot).ratio() < 0.8 for c in reconnaissance.MOTS_COURANTS)


def lire_easyocr(image, langues):
    """EasyOCR sur une image deja pretraitee (langues : ("fr", "en") ou ("ar", "en")).
    Retourne (texte, (taille, plus_gros_mot)) : le plus gros mot est le nom probable de la boite."""
    mots, gros = [], (0, None)
    for cadre, texte, confiance in lecteur_easyocr(langues).readtext(image):
        if confiance > CONFIANCE_EASYOCR:
            mots += texte.split()
            xs, ys = [p[0] for p in cadre], [p[1] for p in cadre]
            taille = min(max(xs) - min(xs), max(ys) - min(ys))      # hauteur des lettres (meme si le mot est couche)
            propre = texte.strip()
            seuil = 0.8 if len(propre) <= 3 else (0.7 if re.search(r"[\u0621-\u064A]", propre) else 0.5)
            if confiance > seuil and taille > gros[0] and mot_possible(texte):
                gros = (taille, texte.strip().upper() if len(texte.strip()) <= 3 else texte.strip().capitalize())   # capitalize ne change pas l'arabe
    return " ".join(mots), gros


def preparer_modeles():
    """Charge tous les modeles (rembg, EasyOCR) UNE FOIS, au demarrage : la premiere photo n'attend plus."""
    debut = time.time()
    redressement.enlever_fond(np.full((64, 64, 3), 128, np.uint8))     # charge les 2 modeles rembg
    lecteur_easyocr(LANGUES["fr"])
    lecteur_easyocr(LANGUES["ar"])
    print(f"Modeles charges en {time.time() - debut:.0f} s")


# ---------- identification ----------
def identifier(photos, noms=None, avec_redressement=True, affichage=True):
    """photos : liste d'images (BGR). noms : noms des fichiers (pour lire la face avant en premier).
    Retourne (nom, dosages, message_fr, etat, message_ar)."""
    def dire(texte):
        if affichage:
            print(texte)

    photos = [agrandir_photo(reduire(p, TAILLE_PHOTO)) for p in photos]
    noms = noms or [""] * len(photos)
    ordre = sorted(range(len(photos)), key=lambda i: "avant" not in noms[i].lower())   # face avant d'abord
    decoupes, pretes, redressees = {}, {}, set()

    def decoupe(i):                                  # etape 1a : detourage (la partie lente, une seule fois par face)
        if i not in decoupes:
            debut = time.time()
            contour = redressement.trouver_boite(photos[i])[0]
            sans_fond = photos[i] if contour is None else redressement.decouper(photos[i], contour)
            decoupes[i] = (sans_fond, contour)
            dire(f"[detourage] face {noms[i] or i + 1} : {time.time() - debut:.0f} s")
        return decoupes[i]

    def boite_prete(i):                              # etapes 1b, 2, 3 : redressement, orientation, pretraitement
        if i not in pretes:
            sans_fond, contour = decoupe(i)
            boite = sans_fond
            if avec_redressement and contour is not None:
                redressee, _coins = redressement.redresser(photos[i], contour)
                if redressee is not None:
                    boite = redressee
                    redressees.add(i)
            debut = time.time()
            boite = orienter(boite)
            pretes[i] = pretraiter(boite)
            dire(f"[redressement + orientation + pretraitement] face {noms[i] or i + 1} : {time.time() - debut:.0f} s")
            DOSSIER_ETAPES.mkdir(parents=True, exist_ok=True)          # images de chaque etape, pour le rapport
            for version, image in pretes[i].items():
                cv.imwrite(str(DOSSIER_ETAPES / f"face{i + 1}_{version}.png"), image)
        return pretes[i]

    def boite_sans_redressement(i):                  # dernier recours : le redressement a pu abimer le texte
        sans_fond = decoupe(i)[0]
        return pretraiter(orienter(sans_fond))["eclairage"]

    etapes = [("eclairage", "fr"), ("eclairage", "ar"), ("binarisation", "fr"), ("binarisation", "ar")]
    textes, resultat, nom_probable = [], None, (0, None)

    def lire_face(nom_etape, debut, i, image, langues):
        nonlocal resultat, nom_probable
        texte, gros_mot = lire_easyocr(image, langues)
        textes.append(texte)
        if gros_mot[0] > nom_probable[0]:            # le mot le plus gros vu jusqu'ici = nom probable
            nom_probable = gros_mot
        resultat = reconnaissance.analyser(" ".join(textes))
        dire(f"[{nom_etape}] face {noms[i] or i + 1} : {time.time() - debut:.0f} s -> {resultat[3]}")
        return resultat[3] == "ok"

    def nom_latin_sur():                             # le nom ecrit en lettres latines est deja retrouve avec certitude ?
        med, score, _mot = reconnaissance.chercher_nom_latin(" ".join(textes))
        return med is not None and score >= reconnaissance.SEUIL_SUR

    for version, langue in etapes:
        if langue == "ar" and nom_latin_sur():       # inutile de lire l'arabe : le nom est deja sur (gain ~1 min)
            dire(f"[OCR ar sur {version}] ignore : nom latin deja sur")
            continue
        debut = time.time()
        for i in ordre:                              # face par face : on s'arrete des que c'est "sur"
            if lire_face(f"OCR {langue} sur {version}", debut, i, boite_prete(i)[version], LANGUES[langue]):
                return resultat
    if redressees and not nom_latin_sur() and not (nom_probable[1] and reconnaissance.chercher_nom(nom_probable[1])[1] < reconnaissance.SEUIL_DOUTE
                                                   and resultat[3] != "ok" and len(nom_probable[1]) >= 5):
        # dernier recours : sans redressement (inutile si le nom est sur, ou si un vrai nom hors liste est deja lu)
        debut = time.time()
        for i in ordre:
            if i in redressees and lire_face("OCR fr sans redressement", debut, i,
                                             boite_sans_redressement(i), LANGUES["fr"]):
                return resultat

    tout = " ".join(textes)
    med, score, mot = reconnaissance.chercher_nom(tout)
    if med is not None:
        dire(f"[nom le plus proche] mot lu '{mot}' ~ {med['nom']} (score {score:.2f})")
    dire(f"[plus gros mot] {nom_probable[1]}")
    dire(f"[texte lu] {tout[:400]}")
    if resultat[3] == "warn" and nom_probable[1] and med is not None and reconnaissance.SEUIL_DOUTE <= score < reconnaissance.SEUIL_SUR \
            and not reconnaissance.chercher_par_actif(tout, resultat[1]):
        # doute fonde sur un petit mot qui ressemble vaguement a un nom de la liste ("mg fer" ~ Fumafer), alors que le plus
        # gros mot de la boite (le vrai nom) n'y ressemble pas : c'est une boite hors liste
        if reconnaissance.chercher_nom(nom_probable[1])[1] < reconnaissance.SEUIL_DOUTE:
            dire(f"[hors liste] le plus gros mot '{nom_probable[1]}' n'est pas dans la liste")
            return reconnaissance.hors_liste(nom_probable[1], resultat[1])
    if resultat[3] == "bad" and nom_probable[1]:     # rien ne correspond a la liste, mais un nom est lisible
        dire(f"[hors liste] nom lu : {nom_probable[1]}")
        return reconnaissance.hors_liste(nom_probable[1], resultat[1])
    return resultat


# ---------- voix ----------
def parler(message_fr, message_ar, nom_fichier):
    try:
        import voix
        for langue, message in (("fr", message_fr), ("ar", message_ar)):
            fichier = DOSSIER_VOIX / f"{nom_fichier}_{langue}.mp3"
            voix.enregistrer(message, langue, fichier)
            voix.jouer(fichier)
    except Exception as erreur:
        print("Voix impossible :", erreur)
        print("(verifie internet et : pip install gTTS pygame)")


def lister_images(chemin):
    chemin = Path(chemin)
    if chemin.is_file():
        return [chemin]
    return sorted(p for p in chemin.iterdir() if p.suffix.lower() in EXTENSIONS)


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Identifier une boite de medicament")
    lecteur.add_argument("chemin", nargs="?", help="photo, ou dossier contenant les photos d'une boite",
                         default=str(RACINE / "dataset" / "images_medicaments" / "boite06_rhinofebral"))
    lecteur.add_argument("--sans-voix", action="store_true")
    lecteur.add_argument("--sans-redressement", action="store_true")
    args = lecteur.parse_args()

    liste = reconnaissance.charger_liste_excel()
    if liste:
        reconnaissance.MA_LISTE = liste

    photos, noms = [], []
    for chemin in lister_images(args.chemin):
        photo = cv.imdecode(np.fromfile(str(chemin), dtype=np.uint8), cv.IMREAD_COLOR)
        if photo is None:
            print("Image illisible :", chemin.name)
        else:
            photos.append(photo)
            noms.append(chemin.stem)
    if not photos:
        raise SystemExit("Aucune image trouvee : " + args.chemin)

    debut = time.time()
    nom, dosages, message_fr, etat, message_ar = identifier(photos, noms, avec_redressement=not args.sans_redressement)
    print("\nResultat :", {"ok": "SUR", "warn": "DOUTE", "bad": "PROBLEME / INCONNU"}[etat],
          f"(temps total : {time.time() - debut:.0f} s)")
    print("FR :", message_fr)
    print("AR :", message_ar)
    print("Rappel : cette application est une aide, elle ne remplace pas un professionnel de sante.")

    if not args.sans_voix:
        parler(message_fr, message_ar, Path(args.chemin).stem)