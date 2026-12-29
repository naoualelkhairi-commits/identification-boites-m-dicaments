# Evaluation du systeme sur toutes les boites (a lancer apres ocr.py).
# Mesure : nom, dosage, identification complete (nom + dosage), fausses certitudes,
# paires d'emballages similaires, et lecture du nom en arabe (extension).
# Sorties : resultats/evaluation.csv (une ligne par boite) et resultats/evaluation.txt (resume)
import csv
from pathlib import Path

import reconnaissance as rec

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_OCR = RACINE / "resultats" / "ocr"
SORTIE_CSV = RACINE / "resultats" / "evaluation.csv"
SORTIE_TXT = RACINE / "resultats" / "evaluation.txt"

# Boites gardees de cote pour un test honnete : tu ne regles JAMAIS le code sur elles.
# Exemple : BOITES_TEST = ["boite25_xxx", "boite26_yyy"]
BOITES_TEST = ["boite25_duoxol", "boite26_docivox", "boite27_zylax",
               "boite28_divido", "boite29_respiranor", "boite30_novopred"]

# Emballages ou noms proches, analyses separement (cahier des charges)
PAIRES_SIMILAIRES = [("Tobrex", "Tobradex"), ("Tardyferon", "Fumafer"), ("Parantal", "Zyrdol"),
                     ("Rhinofebral", "Rinomicine"), ("Eole dual", "Physiodose")]


def norme(texte):
    return rec.sans_accent(texte).replace(" ", "")


def medicament_attendu(dossier):
    """Medicament de la liste qui correspond au nom du dossier (boite06_rhinofebral)."""
    attendu = norme(dossier.split("_", 1)[-1])
    candidats = [m for m in rec.MA_LISTE if attendu.startswith(norme(m["nom"]))]
    return max(candidats, key=lambda m: len(m["nom"])) if candidats else None


def pourcent(a, b):
    return f"{a}/{b} = {100 * a / b:.0f} %" if b else "aucune boite concernee"


def evaluer(fichier):
    texte = fichier.read_text(encoding="utf-8")
    attendu = medicament_attendu(fichier.stem)
    nom, dosages, _fr, etat, _ar = rec.analyser(texte)
    med, score, mot = rec.chercher_nom(texte)
    latin, arabe = rec.chercher_nom_latin(texte), rec.chercher_nom_arabe(texte)

    r = {"boite": fichier.stem, "attendu": attendu["nom"] if attendu else "(absent de la liste)",
         "lu": nom, "etat": etat, "score": round(score, 2), "mot_lu": mot,
         "dosages": dosages, "test": fichier.stem in BOITES_TEST}
    # boite absente de la liste : la bonne reponse est "inconnu" (nom = None)
    r["nom_ok"] = (nom is None) if not attendu else nom == attendu["nom"]
    r["dosage_evaluable"] = bool(attendu) and attendu["dosage"] is not None
    r["dosage_ok"] = r["dosage_evaluable"] and rec.dosage_present(attendu, dosages)
    r["id_complete"] = r["nom_ok"] and (not r["dosage_evaluable"] or r["dosage_ok"])
    r["certitude_fausse"] = etat == "ok" and not r["nom_ok"]
    r["via_latin"] = bool(attendu) and latin[0] is attendu and latin[1] >= rec.SEUIL_SUR
    r["a_alias_ar"] = bool(attendu) and bool(rec.alias_arabes(attendu))
    r["via_arabe"] = bool(attendu) and arabe[0] is attendu and arabe[1] >= rec.SEUIL_SUR
    return r


def resume(lignes, titre, sortie):
    n = len(lignes)
    if not n:
        return
    dans_liste = [r for r in lignes if r["attendu"] != "(absent de la liste)"]
    dos = [r for r in dans_liste if r["dosage_evaluable"]]
    ar = [r for r in dans_liste if r["a_alias_ar"]]
    sortie.append(f"\n=== {titre} ({n} boites) ===")
    sortie.append(f"Nom correct (sur ou avec doute)        : {pourcent(sum(r['nom_ok'] for r in lignes), n)}")
    sortie.append(f"Nom correct ET sur                     : {pourcent(sum(r['nom_ok'] and r['etat'] == 'ok' for r in lignes), n)}")
    sortie.append(f"Dosage lu correctement (si dans liste) : {pourcent(sum(r['dosage_ok'] for r in dos), len(dos))}")
    sortie.append(f"Identification complete nom + dosage   : {pourcent(sum(r['id_complete'] for r in lignes), n)}")
    sortie.append(f"Fausses certitudes (nom faux, 'sur')   : {sum(r['certitude_fausse'] for r in lignes)}")
    sortie.append(f"Nom lu en lettres latines              : {pourcent(sum(r['via_latin'] for r in dans_liste), len(dans_liste))}")
    sortie.append(f"Nom lu en arabe (boites avec nom arabe): {pourcent(sum(r['via_arabe'] for r in ar), len(ar))}")
    etats = {e: sum(r["etat"] == e for r in lignes) for e in ("ok", "warn", "bad")}
    sortie.append(f"Decisions : sur = {etats['ok']}, doute = {etats['warn']}, inconnu/probleme = {etats['bad']}")


if __name__ == "__main__":
    liste = rec.charger_liste_excel()
    if liste:
        rec.MA_LISTE = liste
    fichiers = sorted(DOSSIER_OCR.glob("*.txt"))
    if not fichiers:
        raise SystemExit("Lance d'abord ocr.py : aucun fichier dans " + str(DOSSIER_OCR))

    lignes = [evaluer(f) for f in fichiers]
    sortie = []
    resume(lignes, "TOUTES LES BOITES", sortie)
    if BOITES_TEST:
        resume([r for r in lignes if not r["test"]], "BOITES DE REGLAGE", sortie)
        resume([r for r in lignes if r["test"]], "BOITES DE TEST (non utilisees pour regler)", sortie)

    sortie.append("\n=== ERREURS ===")
    for r in lignes:
        if not r["nom_ok"]:
            sortie.append(f"{r['boite']:28s} attendu={r['attendu']:12s} lu={r['lu']}  "
                          f"[{r['etat']}] score={r['score']} mot='{r['mot_lu']}'")

    sortie.append("\n=== EMBALLAGES SIMILAIRES (analyses separement) ===")
    par_nom = {r["attendu"]: r for r in lignes}
    for a, b in PAIRES_SIMILAIRES:
        if a not in par_nom or b not in par_nom:
            continue
        ra, rb = par_nom[a], par_nom[b]
        confusion = ra["lu"] == b or rb["lu"] == a
        sortie.append(f"{a} / {b} : {a} -> {ra['lu']} [{ra['etat']}], {b} -> {rb['lu']} [{rb['etat']}]"
                      f"  => {'CONFUSION' if confusion else 'pas de confusion'}")

    sortie.append("\nRappel : ce systeme est une aide, il ne remplace pas la verification "
                  "par un professionnel de sante.")

    texte = "\n".join(sortie)
    print(texte)
    SORTIE_TXT.write_text(texte, encoding="utf-8")
    colonnes = ["boite", "attendu", "lu", "etat", "score", "mot_lu", "dosages", "nom_ok",
                "dosage_evaluable", "dosage_ok", "id_complete", "certitude_fausse", "test"]
    with open(SORTIE_CSV, "w", newline="", encoding="utf-8-sig") as f:   # utf-8-sig : ouvre bien dans Excel
        ecrivain = csv.DictWriter(f, fieldnames=colonnes, extrasaction="ignore", delimiter=";")
        ecrivain.writeheader()
        ecrivain.writerows(lignes)
    print("\nFichiers crees :", SORTIE_CSV, "et", SORTIE_TXT)