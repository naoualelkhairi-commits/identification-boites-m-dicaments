import cv2 as cv
import numpy as np


def filtrer_median(image, taille_noyau=3):
    """Reduit le bruit poivre et sel."""
    if taille_noyau < 3 or taille_noyau % 2 == 0:
        raise ValueError("La taille du noyau doit etre impaire et >= 3.")
    return cv.medianBlur(image, taille_noyau)


def corriger_eclairage(image):
    """Correction de l'eclairage avec CLAHE (sur la luminosite seulement)."""
    lab = cv.cvtColor(image, cv.COLOR_BGR2LAB)
    L, A, B = cv.split(lab)
    clahe = cv.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    lab_corrige = cv.merge((clahe.apply(L), A, B))
    return cv.cvtColor(lab_corrige, cv.COLOR_LAB2BGR)


def image_pour_ocr(eclairage):
    """Image envoyee a l'OCR : niveaux de gris, SANS seuillage.
    Tesseract binarise lui-meme, bien mieux qu'un seuil global."""
    gris = cv.cvtColor(eclairage, cv.COLOR_BGR2GRAY)
    if max(gris.shape) < 1500:                       # agrandir seulement les petites images
        gris = cv.resize(gris, None, fx=2, fy=2, interpolation=cv.INTER_CUBIC)
    return cv.bilateralFilter(gris, 5, 30, 30)       # rapide, garde les bords des lettres


LARGEUR_REFERENCE = 1200      # taille a laquelle la fenetre 35 est adaptee


def binarisation_adaptative(image, texte_clair=False, flou=3):
    """Seuillage adaptatif (parametres du cours), puis filtre median.

    Fenetre 35 et C = 10 : ces valeurs dependent de la taille de l'image,
    donc on ramene d'abord toutes les images a la meme taille.
    texte_clair=True : pour le texte clair sur fond colore (on inverse l'image).
    flou : taille (impaire) du filtre gaussien avant le seuillage.
    Resultat : texte noir, fond blanc.
    """
    k = LARGEUR_REFERENCE / max(image.shape[:2])
    image = cv.resize(image, None, fx=k, fy=k,
                      interpolation=cv.INTER_AREA if k < 1 else cv.INTER_CUBIC)

    # On seuille CHAQUE canal (B, G, R) : sur une boite coloree, le texte et le
    # fond ont la meme luminosite (gris) mais pas la meme couleur.
    resultat = None
    for canal in cv.split(image):
        if texte_clair:
            canal = 255 - canal
        canal = cv.GaussianBlur(canal, (flou, flou), 0)
        binaire = cv.adaptiveThreshold(canal, 255,
                                       cv.ADAPTIVE_THRESH_GAUSSIAN_C,
                                       cv.THRESH_BINARY,
                                       35, 10)               # fenetre, C
        # ET : un pixel reste blanc seulement s'il est clair dans les 3 canaux
        resultat = binaire if resultat is None else cv.bitwise_and(resultat, binaire)

    # filtrage median APRES le seuillage : enleve les petits points isoles
    resultat = filtrer_median(resultat, 3)

    # ouverture morphologique sur le TEXTE (texte en blanc le temps du calcul) :
    # supprime les petits points et amincit un peu les lettres
    texte = 255 - resultat
    texte = cv.morphologyEx(texte, cv.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return 255 - texte


def ameliorer_image(image):
    """Retourne (eclairage, binaire) comme avant : meme appel que ton script."""
    eclairage = corriger_eclairage(image)
    binaire = binarisation_adaptative(eclairage)
    return eclairage, binaire