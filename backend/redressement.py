# Etape 1 : detourage de la boite (rembg, 2 modeles) + redressement de la perspective.
#
#   python backend/redressement.py
#
# Entree : dataset/images_medicaments/<boite>/<photo>
# Sorties :
#   images_controle/<boite>/<photo>    photo avec le contour vert
#   images_sans_fond/<boite>/<photo>   boite decoupee, fond noir (perspective NON corrigee)
#   images_redressees/<boite>/<photo>  boite redressee (perspective corrigee)
#
# Installation (une seule fois) :  pip install "rembg[cpu]"
import os

import cv2 as cv
import numpy as np

_modeles = []                     # les 2 modeles rembg, charges une seule fois


def masque_modele(img, modele):
    """Reseau pre-entraine (rembg) -> masque : 255 = boite, 0 = fond."""
    from rembg import remove
    rgb = cv.cvtColor(img, cv.COLOR_BGR2RGB)
    masque = remove(rgb, session=modele, only_mask=True)
    return np.uint8(masque > 127) * 255


def masque_boite(img):
    """Deux modeles : ce que l'un oublie, l'autre le reprend (union des masques)."""
    if not _modeles:
        from rembg import new_session
        _modeles.extend([new_session("isnet-general-use"), new_session("u2net")])
    h, l = img.shape[:2]
    # modele 1 avec une marge ajoutee autour de la photo (utile si la boite remplit la photo)
    m = int(0.25 * max(h, l))
    grande = cv.copyMakeBorder(img, m, m, m, m, cv.BORDER_REPLICATE)
    masque1 = masque_modele(grande, _modeles[0])[m:m + h, m:m + l]
    masque2 = masque_modele(img, _modeles[1])
    return cv.bitwise_or(masque1, masque2)


def contour_boite(masque):
    noyau = np.ones((9, 9), np.uint8)
    masque = cv.morphologyEx(masque, cv.MORPH_OPEN, noyau)
    masque = cv.morphologyEx(masque, cv.MORPH_CLOSE, noyau)
    contours, _ = cv.findContours(masque, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    aire_max = max(cv.contourArea(c) for c in contours)
    zones = [c for c in contours if cv.contourArea(c) > 0.05 * aire_max]
    return cv.convexHull(np.vstack(zones))


def trouver_boite(original):
    """Contour de la boite (dans la photo ORIGINALE) + photo de controle + methode."""
    # chercher la boite sur une petite copie (plus rapide)
    k = 800 / max(original.shape[:2])
    img = cv.resize(original, None, fx=k, fy=k)

    boite = contour_boite(masque_boite(img))
    methode = "rembg"
    if boite is None:
        return None, None, "echec"

    controle = img.copy()
    cv.drawContours(controle, [boite], -1, (0, 255, 0), 3)
    return (boite / k).astype(np.int32), controle, methode


def decouper(original, contour):
    """Garde seulement l'interieur du contour (le reste devient noir), puis recadre."""
    # decouper dans la photo ORIGINALE pour garder les petits caracteres
    masque = np.zeros(original.shape[:2], np.uint8)
    cv.drawContours(masque, [contour], -1, 255, -1)
    sans_fond = cv.bitwise_and(original, original, mask=masque)
    x, y, w, h = cv.boundingRect(contour)
    return sans_fond[y:y + h, x:x + w]


def enlever_fond(original):
    """Boite decoupee sans le fond (perspective non corrigee). Retourne (image, controle, methode)."""
    contour, controle, methode = trouver_boite(original)
    if contour is None:
        return None, None, "echec"
    return decouper(original, contour), controle, methode


# ---------- redressement de la perspective ----------
def ordonner_points(points):
    """Range les 4 coins : haut-gauche, haut-droit, bas-droit, bas-gauche."""
    points = np.array(points, dtype="float32")
    centre = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0])
    points = points[np.argsort(angles)]
    depart = np.argmin(points.sum(axis=1))            # haut-gauche = plus petit x + y
    return np.roll(points, -depart, axis=0)


def quatre_coins(contour):
    """4 coins de la boite : approxPolyDP, sinon le plus petit rectangle qui l'entoure."""
    approx = cv.approxPolyDP(contour, 0.02 * cv.arcLength(contour, True), True)
    if len(approx) == 4:
        return approx.reshape(4, 2).astype("float32")
    return cv.boxPoints(cv.minAreaRect(contour)).astype("float32")


def redresser(original, contour=None):
    """Boite redressee. Retourne (image, coins) ou (None, None) si la boite n'a pas une forme de rectangle."""
    if contour is None:
        contour, _controle, _methode = trouver_boite(original)
        if contour is None:
            return None, None
    coins = quatre_coins(contour)
    # on ne redresse que si la boite ressemble vraiment a un quadrilatere
    # (sinon, par exemple deux faces visibles : la deformation abimerait le texte)
    if cv.contourArea(coins) == 0 or cv.contourArea(contour) / cv.contourArea(coins) < 0.85:
        return None, None
    tl, tr, br, bl = rect = ordonner_points(coins)
    largeur = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    hauteur = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    if largeur < 50 or hauteur < 50:
        return None, None
    arrivee = np.array([[0, 0], [largeur - 1, 0], [largeur - 1, hauteur - 1], [0, hauteur - 1]], dtype="float32")
    matrice = cv.getPerspectiveTransform(rect, arrivee)
    return cv.warpPerspective(original, matrice, (largeur, hauteur)), rect


if __name__ == "__main__":
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    entree = os.path.join(racine, "dataset", "images_medicaments")
    sortie = os.path.join(racine, "images_sans_fond")
    sortie_controle = os.path.join(racine, "images_controle")
    sortie_redressee = os.path.join(racine, "images_redressees")

    total = nb_redressees = deja = 0
    for boite in sorted(os.listdir(entree)):
        dossier = os.path.join(entree, boite)
        if not os.path.isdir(dossier):
            continue
        for nom in sorted(os.listdir(dossier)):
            sorties = [os.path.join(d, boite, nom) for d in (sortie, sortie_controle, sortie_redressee)]
            if all(os.path.isfile(f) for f in sorties):      # deja fait : on saute (supprime les dossiers pour refaire)
                deja += 1
                continue
            img = cv.imread(os.path.join(dossier, nom))
            if img is None:
                print("Non lisible :", boite, nom)
                continue
            contour, controle, methode = trouver_boite(img)      # la partie lente (rembg) : une seule fois
            if contour is None:
                print("ECHEC :", boite, nom)
                continue
            sans_fond = decouper(img, contour)
            redressee, _coins = redresser(img, contour)
            if redressee is None:                    # forme irreguliere : on garde la decoupe simple
                redressee = sans_fond
            else:
                nb_redressees += 1
            for fichier, image in zip(sorties, (sans_fond, controle, redressee)):
                os.makedirs(os.path.dirname(fichier), exist_ok=True)
                cv.imwrite(fichier, image)
            total += 1
            print("Traitee :", boite, nom, "(" + methode + ")")

    print(total, "images traitees,", nb_redressees, "redressees,", deja, "deja faites")
    