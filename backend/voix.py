# Etape 5 : lire le resultat a voix haute, en francais puis en arabe.
# Installation (une seule fois, dans le venv) :
#   pip install gTTS pygame
# gTTS (voix de Google) a besoin d'internet.
from pathlib import Path

import pygame
from gtts import gTTS

import reconnaissance

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_OCR = RACINE / "resultats" / "ocr"
DOSSIER_VOIX = RACINE / "resultats" / "voix"

# ===== A CHOISIR =====
# "une"         : lit une seule boite (celle de BOITE) a voix haute
# "toutes_mp3"  : cree les mp3 de toutes les boites, sans les jouer
# "toutes_son"  : cree les mp3 ET joue toutes les boites, l'une apres l'autre
MODE = "une"
BOITE = "boite14_tardyferon"      # nom du fichier dans resultats/ocr, sans .txt


def enregistrer(texte, langue, fichier):
    """Cree le fichier mp3 de la phrase. langue : 'fr' ou 'ar'."""
    fichier.parent.mkdir(parents=True, exist_ok=True)
    gTTS(text=texte, lang=langue).save(str(fichier))


def jouer(fichier):
    """Joue le mp3 et attend la fin."""
    pygame.mixer.init()
    pygame.mixer.music.load(str(fichier))
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        pygame.time.wait(100)
    pygame.mixer.music.unload()
    pygame.mixer.quit()


def dire(boite, avec_son=True):
    texte = (DOSSIER_OCR / (boite + ".txt")).read_text(encoding="utf-8")
    resultat = reconnaissance.analyser(texte)
    if len(resultat) != 5:
        raise SystemExit("reconnaissance.py est une ancienne version (elle ne donne pas le message arabe). "
                         "Remplace-le par la derniere version.")
    nom, dosages, message_fr, etat, message_ar = resultat
    print(boite, "->", etat)
    print("  FR :", message_fr)
    print("  AR :", message_ar)

    for langue, message in (("fr", message_fr), ("ar", message_ar)):
        fichier = DOSSIER_VOIX / f"{boite}_{langue}.mp3"
        enregistrer(message, langue, fichier)
        if avec_son:
            jouer(fichier)


if __name__ == "__main__":
    liste = reconnaissance.charger_liste_excel()
    if liste:
        reconnaissance.MA_LISTE = liste

    try:
        if MODE == "une":
            dire(BOITE, avec_son=True)
        else:
            for fichier in sorted(DOSSIER_OCR.glob("*.txt")):
                dire(fichier.stem, avec_son=(MODE == "toutes_son"))
        print("Fichiers mp3 dans :", DOSSIER_VOIX)
    except SystemExit:
        raise
    except Exception as erreur:
        print("Erreur :", erreur)
        print("Si c'est un probleme de son ou de reseau : verifie ta connexion internet (gTTS)"
              " et lance : pip install gTTS pygame")