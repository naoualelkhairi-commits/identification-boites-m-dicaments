# Etape 4 : trouver le nom et le dosage dans le texte OCR, comparer a ta liste.
# Entree : resultats/ocr/<boite>.txt   (cree par ocr.py)
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

# ===== LISTE DE SECOURS (utilisee seulement si medicaments.xlsx est illisible) =====
# nom    : nom de la boite
# dosage : dose a verifier (None = pas de verification)
# actif  : principe actif, pour reconnaitre la boite si le NOM n'est pas lu
MA_LISTE = [
    {"nom": "Rhinofebral", "dosage": 240, "actif": "chlorphenamine"},
    {"nom": "Parantal", "dosage": 500, "actif": "paracetamol"},
    {"nom": "Tardyferon", "dosage": 80, "actif": "ferreux"},
    {"nom": "Molgam", "dosage": 200, "actif": "tiaprofenique"},
    {"nom": "Zyrdol", "dosage": 500, "actif": "metronidazole"},
    {"nom": "Cataflam", "dosage": None, "actif": "diclofenac"},
    {"nom": "Rinomicine", "dosage": 200, "actif": "salicylamide"},   # 200 mg lu par l'OCR : a verifier sur la boite
]

# unites reconnues : ecriture lue -> unite normalisee
UNITES = {"mg": "mg", "µg": "ug", "μg": "ug", "ug": "ug", "mcg": "ug", "%": "%",
          "ملغ": "mg", "ملغم": "mg", "ملجم": "mg", "مجم": "mg"}      # unites arabes (mg)

# principes actifs connus (le fichier Excel n'a pas cette colonne).
# cle = premier mot du nom de la boite, sans accent. A verifier / completer.
ACTIFS_CONNUS = {
    "rinomicine": "salicylamide", "parantal": "paracetamol", "molgam": "tiaprofenique",
    "rhinofebral": "chlorphenamine", "zyrdol": "metronidazole", "tardyferon": "sulfate ferreux",
    "fumafer": "fumarate ferreux", "nifluril": "niflumique", "azyter": "azithromycine",
    "tobrex": "tobramycine", "tobradex": "tobramycine dexamethasone", "amarel": "glimepiride",
    "levthyrox": "levothyroxine", "levothyrox": "levothyroxine",
    "corneregel": "dexpanthenol", "cataflam": "diclofenac",
    "eole": "hyaluronate hypromellose",          # lu sur la boite : Sodium hyaluronate 0,20 %, Hypromellose 0,20 %
}

# noms ecrits en arabe sur les boites (orthographe lue sur tes photos : a verifier / completer).
# Tu peux aussi ajouter une colonne "Nom arabe" dans medicaments.xlsx (plusieurs noms separes par "/").
ALIAS_AR_CONNUS = {
    "rinomicine": ["رينوميسين"], "rhinofebral": ["رينوفيبرال"], "cataflam": ["كطفلام", "كاتافلام"],
    "parantal": ["بارانتال"], "novopred": ["نوفوبريد"],
    "zylax": ["زيلاكس", "موكسيفلوكساسين"],      # logo arabe stylise : on lit aussi la substance active
    # --- noms arabes lus sur les photos. Azyter, Amarel, Levthyrox, Docivox, Respiranor : pas de nom arabe sur la boite ---
    "molgam": ["مولغام", "مولكام", "مولجام", "مولخام", "مولثام"], "zinaskin": ["زيناسكين"], "physiodose": ["فيزيودوز"],
    "cicatrizen": ["سيكاتريزين", "سيكاتريزان"], "vitac1000": ["فيتاس"],
    "zyrdol": ["زيردول"], "nifluril": ["نيفلوريل"], "corneregel": ["كورنيريجل", "كورنيرجيل", "كورنريجيل"],
    "fumafer": ["فومافير"], "tardyferon": ["تارديفيرون", "تاردييفيرون"], "stopdol": ["ستوبدول"],
    "tobrex": ["توبريكس"], "tobradex": ["توبرادكس"],
    "cotipred": ["كوتيبريد"], "bucco": ["بيكوتيمول"],
    "orexivit": ["اوريكسيفيت"], "duoxol": ["ديوكسول", "دووكسول"],
    "divido": ["ديفيدو"],
}

RACINE = Path(__file__).resolve().parent.parent
FICHIER_LISTE = RACINE / "dataset" / "medicaments.xlsx"


def charger_liste_excel():
    """Lit dataset/medicaments.xlsx. Cherche les colonnes par leur titre :
    nom (nom / medicament / marque), dosage (dosage / dose / mg),
    principe actif (actif / dci / substance / composition), nom arabe (arabe).
    Retourne la liste, ou None si le fichier est absent ou illisible."""
    try:
        from openpyxl import load_workbook
        feuille = load_workbook(FICHIER_LISTE, data_only=True).active
        lignes = list(feuille.iter_rows(values_only=True))
    except Exception as erreur:
        print("Liste Excel non lue (", erreur, ") -> liste du code utilisee.")
        return None

    titres = [sans_accent(str(t or "")) for t in lignes[0]]

    def colonne(*mots):
        for i, t in enumerate(titres):
            if any(m in t for m in mots):
                return i
        return None

    c_nom = colonne("nom", "medicament", "marque")
    c_dos = colonne("dosage", "dose", "mg")
    c_act = colonne("actif", "dci", "substance", "composition")
    c_ar = colonne("arabe", "arab")
    if c_nom is None:
        print("Colonne du nom introuvable. Titres :", titres, "-> liste du code utilisee.")
        return None

    liste = []
    for ligne in lignes[1:]:
        nom = str(ligne[c_nom] or "").strip()
        if not nom:
            continue
        dosage, unite, tous = None, "mg", []
        if c_dos is not None and ligne[c_dos] is not None:
            # nombres de la cellule + leur unite : "50 µg", "0.20 %", "15 mg/g", "0.3 % + 0.1 %"
            trouves = re.findall(r"(\d+(?:[.,]\d+)?)\s*(mg|µg|μg|mcg|ug|%)", str(ligne[c_dos]).lower())
            tous = [(float(n.replace(",", ".")), UNITES[u]) for n, u in trouves]
            if tous:
                dosage, unite = tous[0]          # le premier : celui dit dans les messages
            # sinon ("Non indiqué", "Illisible") : dosage None = pas de verification
        actif = str(ligne[c_act] or "") if c_act is not None else ""
        if not actif:
            actif = ACTIFS_CONNUS.get(sans_accent(nom).split()[0], "")
        alias = []
        if c_ar is not None and ligne[c_ar]:
            alias = [a.strip() for a in re.split(r"[/,،]", str(ligne[c_ar])) if a.strip()]
        liste.append({"nom": nom, "dosage": dosage, "unite": unite, "actif": actif, "alias_ar": alias,
                      "tous_dosages": tous})
    print(f"Liste chargee depuis {FICHIER_LISTE.name} : {len(liste)} medicaments "
          f"(colonnes : nom={c_nom}, dosage={c_dos}, actif={c_act})")
    return liste


# mots tres frequents sur les boites : on ne les compare pas aux noms de la liste
MOTS_COURANTS = ["paracetamol", "comprime", "comprimes", "pellicule", "pellicules",
                 "gelule", "gelules", "boite", "adultes", "enfants", "composition",
                 "sulfate", "ferreux", "chlorphenamine", "vitamine", "maleate",
                 "indications", "posologie", "therapeutiques", "traitement",
                 "douleurs", "fievre", "tired", "ocular", "drops",
                 "contre", "entre", "notice", "usage", "avant", "apres", "pendant", "orale", "poids"]

SEUIL_SUR = 0.80      # au-dessus : nom reconnu
SEUIL_DOUTE = 0.65    # entre les deux : doute
SEUIL_ARABE = 0.75    # nom arabe : seuil plus haut (le bruit de l'OCR arabe ressemble vite a un nom)


def sans_accent(texte):
    texte = unicodedata.normalize("NFD", texte)
    return "".join(c for c in texte if unicodedata.category(c) != "Mn").lower()


def retirer_en_tetes(texte):
    """ocr.py ecrit une ligne comme '[face_avant | _2_sombre]' avant le texte de chaque face.
    Ce sont des etiquettes, pas du texte lu sur la boite : on les enleve, sinon des mots comme
    'sombre' ou 'avant' sont compares aux noms de la liste (et ressemblent parfois a l'un d'eux)."""
    return re.sub(r"(?m)^\[[^\n\]]*\]\s*$", "", texte)


def mots_du_texte(texte):
    """Mots d'au moins 5 caracteres qui commencent par une lettre
    (un mot de 4 lettres comme 'para' ressemble trop a n'importe quel nom)."""
    return re.findall(r"[a-z][a-z0-9]{4,}", sans_accent(retirer_en_tetes(texte)))


def mots_colles(texte):
    """Mots voisins colles ensemble : 'Vita C 1000' -> 'vitac1000' (un nom ecrit en plusieurs morceaux)."""
    jetons = re.findall(r"[a-z0-9]+", sans_accent(retirer_en_tetes(texte)))
    colles = [a + b for a, b in zip(jetons, jetons[1:])] + \
             [a + b + c for a, b, c in zip(jetons, jetons[1:], jetons[2:])]
    return [m for m in colles if m[0].isalpha() and len(m) >= 5]


def normaliser_arabe(texte):
    """Enleve voyelles courtes, tatweel, marques invisibles ; unifie alef, ya, ta marbuta."""
    texte = re.sub(r"[\u064B-\u065F\u0670\u0640\u200e\u200f]", "", texte)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ى", "ي"), ("ة", "ه"),
                 ("ڤ", "ف"), ("ڭ", "ك"), ("گ", "ك"), ("ک", "ك"), ("ی", "ي"), ("پ", "ب")):
        texte = texte.replace(a, b)
    return texte


def alias_originaux(med):
    """Noms arabes tels qu'ils sont ecrits (colonne Excel, sinon ALIAS_AR_CONNUS)."""
    return med.get("alias_ar") or ALIAS_AR_CONNUS.get(sans_accent(med["nom"]).split()[0], [])


def alias_arabes(med):
    """Noms arabes du medicament, normalises pour la comparaison."""
    return [normaliser_arabe(a).replace(" ", "") for a in alias_originaux(med)]


def nom_pour_la_voix_arabe(med):
    """Nom a lire dans la phrase arabe : le nom arabe s'il existe (la voix arabe
    prononce mal un nom ecrit en lettres latines), sinon le nom latin."""
    alias = alias_originaux(med)
    return alias[0] if alias else med["nom"]


def mots_arabes(texte):
    """Mots arabes du texte + paires de mots voisins collees ('رينو' + 'ميسين')."""
    mots = re.findall(r"[\u0621-\u064A]{3,}", normaliser_arabe(retirer_en_tetes(texte)))
    return mots + [a + b for a, b in zip(mots, mots[1:])]


def mots_arabes_combines(texte):
    """Deux morceaux colles ensemble, dans les deux ordres : l'OCR coupe parfois un nom en deux morceaux
    separes par d'autres mots ('ستوب' ... 'دول'), les range a l'envers ('ميسين' 'رينو'),
    ou isole une lettre du logo ('فيتا' + 'س'). Un des deux morceaux a au moins 3 lettres."""
    mots = re.findall(r"[\u0621-\u064A]+", normaliser_arabe(retirer_en_tetes(texte)))
    courts = sorted({m for m in mots if len(m) <= 6})
    return {a + b for a in courts for b in courts
            if a != b and (len(a) >= 3 or len(b) >= 3) and 5 <= len(a + b) <= 12}


def chercher_nom_latin(texte):
    """Compare chaque mot latin du texte a chaque nom de la liste (fuzzy matching)."""
    mots = mots_du_texte(texte) + mots_colles(texte)
    mots = [m for m in mots
            if all(SequenceMatcher(None, c, m).ratio() < 0.8 for c in MOTS_COURANTS)
            and not any(c.startswith(m) for c in MOTS_COURANTS if len(m) >= 5)]   # 'paracet' = debut de 'paracetamol'
    meilleur = (None, 0.0, "")
    for med in MA_LISTE:
        nom = sans_accent(med["nom"])
        # le nom entier, et chacun de ses mots (ex : "Bucco Thymol")
        variantes = {nom.replace(" ", "")} | {w for w in nom.split() if len(w) >= 5}
        for variante in variantes:
            for mot in mots:
                score = SequenceMatcher(None, variante, mot).ratio()
                if score > meilleur[1]:
                    meilleur = (med, score, mot)
    return meilleur         # (medicament ou None, score entre 0 et 1, mot du texte qui y ressemble)


def chercher_nom_arabe(texte):
    """Meme chose avec le nom ecrit en arabe."""
    mots = [m for m in mots_arabes(texte) if len(m) >= 5]      # un mot court ressemble a tout
    meilleur = (None, 0.0, "")
    for med in MA_LISTE:
        for alias in alias_arabes(med):
            for mot in mots:
                score = SequenceMatcher(None, alias, mot).ratio()
                if score > meilleur[1]:
                    meilleur = (med, score, mot)
    if meilleur[1] < SEUIL_ARABE:                 # trop faible : bruit, on ne le garde pas
        meilleur = (None, 0.0, "")
    # morceaux recolles : seuil plus haut, car on essaie beaucoup de combinaisons
    for med in MA_LISTE:
        for alias in alias_arabes(med):
            for mot in mots_arabes_combines(texte):
                if abs(len(alias) - len(mot)) > 1:          # trop different : inutile de comparer
                    continue
                score = SequenceMatcher(None, alias, mot).ratio()
                if score >= 0.85 and score > meilleur[1]:
                    meilleur = (med, score, mot)
    return meilleur


def chercher_nom(texte):
    """Le meilleur des deux : nom latin ou nom arabe."""
    latin, arabe = chercher_nom_latin(texte), chercher_nom_arabe(texte)
    return arabe if arabe[1] > latin[1] else latin


def chercher_dosages(texte):
    """Liste de (valeur, unite) : '240 mg', '500mg', '0,3 %', '50 µg',
    et aussi 'mg 500' (l'arabe inverse parfois l'ordre dans la lecture)."""
    t = retirer_en_tetes(texte).lower().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    # lettres espacees sur la boite : "5 0 0 ملغ" -> "500 ملغ" (chiffres isoles juste avant une unite)
    t = re.sub(r"(?<!\d)((?:\d ){1,2}\d)(?=\s*(?:mg|µg|μg|mcg|ug|%))",
               lambda m: m.group(1).replace(" ", ""), t)
    # avant une unite arabe, l'OCR donne les chiffres dans l'ordre inverse : "0 0 5 ملغ" -> 500
    t = re.sub(r"(?<!\d)((?:\d ){1,2}\d)(?=\s*(?:ملغم|ملغ|ملجم|مجم))",
               lambda m: m.group(1).replace(" ", "")[::-1], t)
    # "mg" mal lu "m 9" apres un nombre : "500 m 9" -> "500 mg"
    t = re.sub(r"(?<=\d) ?m ?9\b", " mg", t)
    trouves = re.findall(r"(\d+(?:[.,]\d+)?)\s*(mg|µg|μg|mcg|ug|%|ملغم|ملغ|ملجم|مجم)", t)
    trouves += [(n, u) for u, n in re.findall(r"(mg|µg|μg|mcg|ملغم|ملغ|ملجم|مجم)\s*(\d+(?:[.,]\d+)?)", t)]
    dosages = [(float(n.replace(",", ".")), UNITES[u]) for n, u in trouves]
    # on ecarte les valeurs impossibles (bruit de l'OCR) : 0, plus de 100 %, plus de 5000 mg ou ug
    return [(v, u) for v, u in dosages if v > 0 and not (u == "%" and v > 100) and not (u != "%" and v > 5000)]


def dosage_present(med, dosages):
    """Vrai si un des dosages de la liste est lu (certaines boites en ont deux : 0.3 % + 0.1 %)."""
    if med["dosage"] is None:
        return False
    attendus = med.get("tous_dosages") or [(med["dosage"], med.get("unite", "mg"))]
    return any(d in dosages for d in attendus)


def nombre_present(med, texte):
    """Vrai si le dosage attendu est ecrit dans le texte SANS son unite (ex : '200' lu, 'mg' manquant)."""
    if med["dosage"] is None:
        return False
    nombre = f"{med['dosage']:g}"
    return re.search(rf"(?<![\d.,]){re.escape(nombre)}(?![\d.,])", retirer_en_tetes(texte)) is not None


def chercher_par_actif(texte, dosages):
    """Nom non lu : on cherche le principe actif (+ le dosage s'il est connu).
    On ne garde le resultat que s'il n'y a qu'un seul candidat."""
    mots = mots_du_texte(texte)
    candidats = []
    for med in MA_LISTE:
        actifs = [w for w in sans_accent(med["actif"]).replace(",", " ").split() if len(w) >= 5]
        actif_lu = any(SequenceMatcher(None, a, m).ratio() >= 0.8 for a in actifs for m in mots)
        dosage_ok = med["dosage"] is None or dosage_present(med, dosages)
        if actif_lu and dosage_ok:
            candidats.append(med)
    return candidats[0] if len(candidats) == 1 else None


# Phrases : (francais, arabe). {nom} = nom du medicament, {dose} = dosage ecrit en toutes lettres
PHRASES = {
    "ok_dose":   ("Ce médicament est {nom} {dose}. Il est dans votre liste.",
                  "هذا الدواء هو {nom} {dose}. إنه موجود في قائمتك."),
    "ok":        ("Ce médicament est {nom}. Il est dans votre liste.",
                  "هذا الدواء هو {nom}. إنه موجود في قائمتك."),
    "mauvaise_dose": ("Attention : c'est {nom}, mais le dosage lu ne correspond pas à votre liste ({dose}). "
                      "Vérifiez avec un pharmacien.",
                      "انتبه: هذا هو {nom}، لكن الجرعة المقروءة لا تطابق قائمتك ({dose}). تحقق مع الصيدلي."),
    "dose_illisible": ("Le nom est {nom}, mais je n'ai pas pu lire le dosage. Votre liste indique {dose}. "
                       "Vérifiez la boîte.",
                       "الاسم هو {nom}، لكنني لم أستطع قراءة الجرعة. قائمتك تشير إلى {dose}. تحقق من العلبة."),
    # nom non lu, principe actif ET dosage retrouves
    "par_actif": ("Je n'ai pas pu lire le nom, mais la composition et le dosage correspondent à {nom} "
                  "dans votre liste. Vérifiez la boîte.",
                  "لم أتمكن من قراءة الاسم، لكن التركيبة والجرعة تطابقان {nom} في قائمتك. تحقق من العلبة."),
    # nom non lu, seul le principe actif est retrouve (pas de dosage dans la liste : rien a verifier)
    "par_actif_sans_dose": ("Je n'ai pas pu lire le nom, mais la composition correspond à {nom} "
                            "dans votre liste. Vérifiez la boîte.",
                            "لم أتمكن من قراءة الاسم، لكن التركيبة تطابق {nom} في قائمتك. تحقق من العلبة."),
    "doute":     ("Je ne suis pas sûr. Cela ressemble à {nom}. Vérifiez avec un pharmacien.",
                  "لست متأكدا. يشبه هذا الدواء {nom}. تحقق مع الصيدلي."),
    # nom lu sur la boite mais absent de la liste
    "hors_liste": ("Ce médicament semble être {nom}{dose}, mais il n'est pas dans votre liste. "
                   "vérifiez avec un pharmacien.",
                   "يبدو أن هذا الدواء هو {nom}{dose}، لكنه غير موجود في قائمتك. "
                   "، تحقق مع الصيدلي"),
    "inconnu":   ("Je n'arrive pas à identifier ce médicament. Demandez conseil à un pharmacien.",
                  "لا أستطيع التعرف على هذا الدواء. اطلب نصيحة الصيدلي."),
}
UNITE_FR = {"mg": "milligrammes", "ug": "microgrammes", "%": "pour cent"}
UNITE_AR = {"mg": "ميليغرام", "ug": "ميكروغرام", "%": "بالمائة"}


def phrase(cas, nom="", med=None, nom_ar=None):
    """Retourne (message francais, message arabe) pour un cas.
    med : medicament dont on lit le dosage dans la phrase (ou None)."""
    fr, ar = PHRASES[cas]
    dose_fr = dose_ar = ""
    if med and med["dosage"] is not None:
        u = med.get("unite", "mg")
        dose_fr = f"{med['dosage']:g} {UNITE_FR[u]}"
        dose_ar = f"{med['dosage']:g} {UNITE_AR[u]}"
    return fr.format(nom=nom, dose=dose_fr), ar.format(nom=nom_ar or nom, dose=dose_ar)


def hors_liste(nom_lu, dosages):
    """Boite dont on a lu le nom, mais qui n'est pas dans la liste : 'Ce medicament semble etre Ferplex 40 mg,
    mais il n'est pas dans votre liste.' Meme format que analyser() ; etat 'warn' (orange)."""
    dose_fr = dose_ar = ""
    if dosages:
        valeur, unite = max(set(dosages), key=dosages.count)         # le dosage lu le plus souvent
        dose_fr = f" {valeur:g} {UNITE_FR.get(unite, unite)}"
        dose_ar = f" {valeur:g} {UNITE_AR.get(unite, unite)}"
    fr, ar = PHRASES["hors_liste"]
    return nom_lu, dosages, fr.format(nom=nom_lu, dose=dose_fr), "warn", ar.format(nom=nom_lu, dose=dose_ar)


def analyser(texte):
    """Retourne (nom, dosages lus, message francais, etat, message arabe)
    etat : 'ok', 'warn' (doute) ou 'bad' (probleme / inconnu)."""
    med, score, _mot = chercher_nom(texte)
    dosages = chercher_dosages(texte)

    def reponse(cas, etat, medicament=None, avec_dose=False):
        nom = medicament["nom"] if medicament else ""
        nom_ar = nom_pour_la_voix_arabe(medicament) if medicament else None
        fr, ar = phrase(cas, nom, medicament if avec_dose else None, nom_ar)
        return (nom or None), dosages, fr, etat, ar

    if med is None or score < SEUIL_SUR:
        # nom absent ou douteux : on regarde le principe actif + le dosage
        par_actif = chercher_par_actif(texte, dosages)
        if par_actif:
            cas = "par_actif" if par_actif["dosage"] is not None else "par_actif_sans_dose"
            return reponse(cas, "warn", par_actif, avec_dose=False)
    if med is None or score < SEUIL_DOUTE:
        return reponse("inconnu", "bad")
    if score < SEUIL_SUR:
        return reponse("doute", "warn", med)

    if med["dosage"] is None:
        return reponse("ok", "ok", med)
    if dosage_present(med, dosages):
        return reponse("ok_dose", "ok", med, avec_dose=True)
    if dosages and not nombre_present(med, texte):
        return reponse("mauvaise_dose", "bad", med, avec_dose=True)
    # sinon : aucun dosage lu, ou le bon nombre est la mais son unite est illisible -> doute, pas "mauvais dosage"
    return reponse("dose_illisible", "warn", med, avec_dose=True)


if __name__ == "__main__":
    liste_excel = charger_liste_excel()
    if liste_excel:
        MA_LISTE = liste_excel
    dossier = RACINE / "resultats" / "ocr"
    if not dossier.is_dir():
        raise SystemExit("Lance d'abord ocr.py : " + str(dossier))

    bons = surs = total = 0
    absents = []
    for fichier in sorted(dossier.glob("*.txt")):
        texte = fichier.read_text(encoding="utf-8")
        nom, dosages, message, etat, message_ar = analyser(texte)

        attendu = sans_accent(fichier.stem.split("_", 1)[-1]).replace(" ", "")
        if not any(attendu.startswith(sans_accent(m["nom"]).replace(" ", "")) for m in MA_LISTE):
            absents.append(fichier.stem)            # cette boite n'est pas dans la liste
        ok = nom is not None and attendu.startswith(sans_accent(nom).replace(" ", ""))
        total += 1
        bons += ok
        surs += ok and etat == "ok"
        print(f"{'OK ' if ok else 'NON'} [{etat:4s}] {fichier.stem:26s} lu={nom}  dosages={dosages}")
        print("    ->", message)
        print("    ->", message_ar)
        if etat != "ok" or not ok:                      # diagnostic pour regler les seuils
            m, sc, mot = chercher_nom(texte)
            print(f"    [diagnostic] meilleur nom = {m['nom'] if m else None}, "
                  f"score = {sc:.2f}, mot lu = '{mot}'  (seuils : doute {SEUIL_DOUTE}, sur {SEUIL_SUR})")

    print(f"\nIdentification : {bons}/{total} = {100 * bons / total:.0f} %"
          f"  (dont {surs} sures, {bons - surs} avec doute)")
    if absents:
        print("Boites du dataset ABSENTES de la liste (donc 'inconnues') :")
        print("  ", ", ".join(absents))