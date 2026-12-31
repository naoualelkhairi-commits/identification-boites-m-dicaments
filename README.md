# Identification de boîtes de médicaments à domicile

Mini-projet de Vision par Ordinateur (Master ISERT, FST Mohammedia) — Naoual ELKHAIRI.

À partir d'une photo (ou de la caméra du téléphone), le programme identifie le **nom** et le **dosage** d'une boîte
de médicament, les compare à une **liste personnelle** et annonce le résultat **à voix haute, en français puis en
arabe**, avec un message clair en cas de doute.

> **Avertissement.** Ce programme est une aide à l'identification. Il ne remplace en aucun cas la vérification
> par un médecin ou un pharmacien. En cas de doute, demandez conseil à un professionnel de santé.

## Ce que fait le programme

La même chaîne s'applique à toute photo (les 30 boîtes du jeu de données ont servi à la mettre au point, pas à
écrire un cas particulier par boîte) :

1. **Détourage** de la boîte (rembg, deux modèles pré-entraînés) et **redressement de la perspective**
   (4 coins, `warpPerspective`).
2. **Orientation** : si le texte est couché (boîte posée sur le côté), l'image est tournée de 90°.
3. **Prétraitement** : correction d'éclairage (CLAHE sur le canal L de l'espace LAB), puis binarisation adaptative.
4. **OCR** avec EasyOCR (français, puis arabe si le nom latin n'est pas sûr).
5. **Nom et dosage** : le plus gros mot de la boîte est le nom probable ; les dosages (`500 mg`, `50 µg`, `0,3 %`,
   et leurs équivalents arabes) sont extraits du texte.
6. **Comparaison avec la liste** (`dataset/medicaments.xlsx`) par similarité de chaînes (appariement approximatif).
7. **Décision** : dans la liste (vert), doute (orange), inconnu (rouge) ou **hors liste** — « Ce médicament semble
   être X, mais il n'est pas dans votre liste ».
8. **Voix** (gTTS) : le message est lu en français puis en arabe, automatiquement.

L'**application web** (Flask) ouvre la caméra du téléphone avec un cadre blanc : on place la boîte dedans, un
rectangle vert l'entoure, et la photo est prise toute seule quand la boîte est immobile. On peut aussi choisir des
photos déjà prises.

## Installation

Python 3.12 recommandé.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

Le premier lancement télécharge les modèles EasyOCR et rembg (une connexion internet est nécessaire).
La voix utilise gTTS (voix de Google) : internet est aussi nécessaire pour l'entendre.

## Utilisation

**Application pour téléphone** (le PC et le téléphone sur le même Wi-Fi) :

```bash
python backend/app.py            # https par défaut (obligatoire pour la caméra en direct)
python backend/app.py --http     # http : le téléphone ouvre son appareil photo à la place
```

Le terminal affiche une adresse du type `https://192.168.x.x:5000`. L'ouvrir dans le navigateur du téléphone
(écrire `https://` au début ; Chrome signale un certificat auto-signé : *Paramètres avancés* puis *Continuer*).
Si le téléphone n'atteint pas le PC, autoriser le port 5000 dans le pare-feu Windows :

```powershell
New-NetFirewallRule -DisplayName "Flask 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow
```

Les modèles se chargent une seule fois au démarrage (environ 40 s). Une analyse prend ensuite 10 à 90 s selon la
boîte (EasyOCR tourne sur processeur).

**Une photo ou un dossier, en ligne de commande** :

```bash
python backend/main.py chemin/vers/une_photo.jpeg
python backend/main.py dataset/images_medicaments/boite06_rhinofebral --sans-voix
```

**Évaluation sur les 30 boîtes** :

```bash
Évaluation sur les 30 boîtes :

python backend/etape1_final.py        # détourage        -> images_sans_fond/     ← CETTE LIGNE
python backend/test_pretraitement.py  # prétraitement    -> resultats/pretraitement/
python backend/ocr.py                 # lecture du texte -> resultats/ocr/
python backend/evaluation.py          # taux             -> resultats/evaluation.txt
```

## Organisation du dépôt

```
backend/
  app.py              application web (caméra, rectangle vert, résultat, voix)
  main.py             chaîne complète : identifier(photos)
  redressement.py     détourage et redressement de la perspective
  enhancement.py      correction d'éclairage (CLAHE) et binarisation adaptative
  reconnaissance.py   nom, dosage, appariement approximatif, messages français et arabes
  voix.py             synthèse vocale
  ocr.py              lecture de tout le jeu de données
  evaluation.py       taux d'identification (nom, dosage, complet, arabe, paires similaires)
dataset/
  images_medicaments/boiteNN_nom/face_*.jpeg   30 boîtes, plusieurs faces
  medicaments.xlsx                             liste personnelle
```

## Liste de médicaments (`dataset/medicaments.xlsx`)

Colonnes lues par leur titre : `Nom du médicament`, `Dosage` (ex. `500 mg`, `50 µg`, `0,3 %` ; `Non indiqué` =
pas de vérification du dosage) et, en option, `Nom arabe` (plusieurs noms séparés par `/`). Les principes actifs
servent de repli quand le nom n'est pas lu (voir `reconnaissance.py`).

## Résultats (30 boîtes, évaluation du 26 décembre 2026)

| Mesure | Résultat |
| --- | --- |
| Nom correct (certain ou avec doute) | 30 / 30 = 100 % |
| Nom correct et certain | 29 / 30 = 97 % |
| Dosage lu correctement (19 boîtes dosées en mg, µg ou %) | 18 / 19 = 95 % |
| Identification complète (nom + dosage) | 29 / 30 = 97 % |
| Boîtes annoncées avec certitude sous un faux nom | 0 |
| Nom arabe lu (24 boîtes avec nom arabe) | 22 / 24 = 92 % |

L'objectif indicatif était de 85 %. **Ces chiffres sont optimistes** : les règles ont été réglées en regardant ces
mêmes boîtes, et les 6 boîtes de test ont ensuite servi à corriger le code. Il n'y a pas de jeu indépendant.
Détails, progression de la méthode et analyse des erreurs : voir le rapport.

## Limites

- Mesure obtenue sur le jeu de réglage ; pas de jeu de boîtes jamais vues.
- Boîte posée à l'envers (180°) non gérée ; dosages en millilitres non vérifiés ; unités minuscules mal lues
  (le système doute au lieu d'affirmer).
- Les noms arabes ne sont reconnus que s'ils figurent dans la liste (colonne `Nom arabe`).
- Lent sur processeur (EasyOCR) ; la voix demande internet.
- Sur une photo qui n'est pas une boîte, le plus gros mot lu peut être pris pour un nom.
