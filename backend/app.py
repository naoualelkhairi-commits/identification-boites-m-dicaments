# Application mobile (page web) : le telephone prend la photo, le PC analyse, le telephone affiche
# le message et lit la voix (francais + arabe).
#
# Installation (une seule fois, dans le venv) :  pip install flask gTTS cryptography
# Lancement :   python backend/app.py            (https : obligatoire pour la camera en direct)
#               python backend/app.py --http     (http : le telephone ouvre son appareil photo)
#   -> le terminal affiche une adresse du type  https://192.168.1.20:5000
#   -> ouvre cette adresse dans le navigateur du TELEPHONE (meme Wi-Fi que le PC)
#
# Le traitement est celui de main.py (identifier) : detourage, redressement, pretraitement, EasyOCR (francais
# puis arabe), comparaison avec medicaments.xlsx, voix. Ce systeme est une aide : il ne remplace pas
# la verification par un professionnel de sante.
import socket
import sys
import threading
from pathlib import Path

import cv2 as cv
import numpy as np
from flask import Flask, jsonify, request, send_file

import main
import reconnaissance

VERROU = threading.Lock()      # EasyOCR ne fait qu'une lecture a la fois

DOSSIER_VOIX = main.DOSSIER_VOIX

app = Flask(__name__)

liste = reconnaissance.charger_liste_excel()
if liste:
    reconnaissance.MA_LISTE = liste

PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scanner une boite de medicament</title>
<style>
 body{font-family:sans-serif;margin:0;padding:16px;background:#f4f6f8;color:#1b2a33}
 h1{font-size:1.3rem;margin:0 0 12px}
 label.bouton,button{display:block;width:100%;box-sizing:border-box;padding:18px;margin:10px 0;
   border:0;border-radius:12px;background:#0b6e8a;color:#fff;font-size:1.15rem;text-align:center}
 button.clair{background:#dfe8ec;color:#1b2a33}
 input[type=file]{display:none}
 #camera{display:none;position:relative;width:100%;background:#000;border-radius:12px;overflow:hidden}
 #video{width:100%;display:block}
 #calque{position:absolute;left:0;top:0;width:100%;height:100%}
 #bandeau{display:none;padding:10px;border-radius:8px;margin-top:8px;background:#dfe8ec}
 #photo_prise{display:none;width:100%;border-radius:12px;margin-top:8px}
 #resultat{display:none;margin-top:14px;padding:16px;border-radius:12px;border-left:8px solid}
 .ok{background:#e3f4e8;border-color:#2e8b4f}.warn{background:#fff3d6;border-color:#d99a00}
 .bad{background:#fde4e4;border-color:#c0392b}
 #etat{font-weight:bold;font-size:1.2rem;margin-bottom:8px}
 #ar{direction:rtl;text-align:right;margin-top:10px}
 small{display:block;margin-top:14px;color:#555}
</style></head><body>
<h1>Scanner une boite de medicament</h1>
<div id="camera"><video id="video" autoplay playsinline muted></video><canvas id="calque"></canvas></div>
<img id="photo_prise">
<div id="bandeau"></div>
<button id="scanner">Scanner la boite</button>
<label class="bouton clair" id="galerie">Choisir des photos deja prises (galerie)
 <input id="fichiers" type="file" accept="image/*" multiple></label>
<label class="bouton" id="natif" style="display:none">Scanner la boite
 <input id="photo" type="file" accept="image/*" capture="environment"></label>
<p id="conseil">Pose la boite devant la camera, de face, bien eclairee. Place la boite entierement dans le cadre blanc : un rectangle vert l'entoure, et quand elle est immobile la photo est prise toute seule. Ensuite : redressement, eclairage, binarisation, OCR, verification dans ta liste,
puis la voix repond en francais, puis en arabe.</p>
<div id="resultat"><div id="etat"></div><div id="fr"></div><div id="ar"></div>
 <button class="clair" id="reecouter">Reecouter</button></div>
<audio id="son"></audio>
<small>Cette application est une aide : elle ne remplace pas la verification par un professionnel de sante.</small>
<script>
const q=id=>document.getElementById(id);
const video=q('video'), calque=q('calque'), son=q('son');
const SILENCE='data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
let flux=null, scanEnCours=false, session=0, enAnalyse=false;   // session : une seule boucle de scan a la fois
const cameraPossible=!!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
if(!cameraPossible){ q('scanner').style.display='none'; q('natif').style.display='block'; }  // http : appareil photo du telephone

// ---------- voix : francais, puis arabe (automatique) ----------
function parler(){
  son.src='/voix/fr?t='+Date.now();
  son.onended=()=>{ son.onended=null; son.src='/voix/ar?t='+Date.now(); son.play().catch(()=>{}); };
  son.play().catch(()=>{});
}
q('reecouter').onclick=parler;

// ---------- camera en direct (cadres) ----------
const GUIDE={x:0.12,y:0.08,l:0.76,h:0.84};              // cadre guide (fractions de l'image de la camera)
function image(largeur, qualite=0.8){                                 // image du CADRE GUIDE seulement, reduite a `largeur` pixels
  const sx=GUIDE.x*video.videoWidth, sy=GUIDE.y*video.videoHeight, sl=GUIDE.l*video.videoWidth, sh=GUIDE.h*video.videoHeight;
  const c=document.createElement('canvas'), k=Math.min(1,largeur/sl);
  c.width=sl*k; c.height=sh*k;
  c.getContext('2d').drawImage(video,sx,sy,sl,sh,0,0,c.width,c.height);
  return new Promise(ok=>c.toBlob(ok,'image/jpeg',qualite));
}
function dessiner(coins, progression){
  calque.width=calque.clientWidth; calque.height=calque.clientHeight;
  const g=calque.getContext('2d'); g.clearRect(0,0,calque.width,calque.height);
  const gx=GUIDE.x*calque.width, gy=GUIDE.y*calque.height, gl=GUIDE.l*calque.width, gh=GUIDE.h*calque.height;
  g.lineWidth=3; g.strokeStyle='#fff'; g.setLineDash([12,8]); g.strokeRect(gx,gy,gl,gh); g.setLineDash([]);   // cadre guide
  if(!coins) return;
  g.lineWidth=5; g.strokeStyle=g.fillStyle='#2ecc40';
  g.beginPath(); coins.forEach((p,i)=>{const x=gx+p[0]*gl, y=gy+p[1]*gh; i?g.lineTo(x,y):g.moveTo(x,y);});
  g.closePath(); g.globalAlpha=0.15; g.fill(); g.globalAlpha=1; g.stroke();
  coins.forEach(p=>{                                                       // poignees aux 4 coins, comme une appli de scan
    g.beginPath(); g.arc(gx+p[0]*gl, gy+p[1]*gh, 8, 0, 6.2832); g.fillStyle='#fff'; g.fill(); g.stroke();
  });
  g.fillStyle='#2ecc40'; g.fillRect(0, calque.height-8, calque.width*progression, 8);            // barre : la boite doit rester immobile
}
function bouge(a,b){            // deplacement maximal des 4 coins (entre deux images)
  if(!a||!b||a.length!==b.length) return 1;
  let m=0; for(let i=0;i<a.length;i++) m=Math.max(m,Math.hypot(a[i][0]-b[i][0],a[i][1]-b[i][1])); return m;
}
let precedent=null, stable=0;
async function boucle(id){
  if(!scanEnCours || id!==session) return;
  try{
    const d=new FormData(); d.append('image', await image(480));
    const r=await (await fetch('/direct',{method:'POST',body:d})).json();
    if(!scanEnCours || id!==session) return;
    if(r.coins){
      stable = bouge(r.coins,precedent)<0.07 ? stable+1 : 0;
      precedent=r.coins; dessiner(r.coins, Math.min(1,stable/4));
      q('bandeau').textContent = stable>=4 ? 'Photo...' : 'Boite detectee : ne bouge plus';
      if(stable>=4) return capturer(id);                       // immobile ~1 s : on prend la photo
    }else{
      precedent=null; stable=0; dessiner(null,0); q('bandeau').textContent='Place la boite ENTIEREMENT dans le cadre blanc, de face';
    }
  }catch(e){ q('bandeau').textContent='Connexion perdue...'; }
  setTimeout(()=>boucle(id),100);
}
async function capturer(id){
  if(id!==session || enAnalyse) return;
  scanEnCours=false; session++;                        // la boucle s'arrete : une seule photo par scan
  const blob=await image(2400, 0.97);
  q('photo_prise').src=URL.createObjectURL(blob); q('photo_prise').style.display='block';
  arreter_camera();
  await analyse([blob]);
}
function arreter_camera(){
  if(flux) flux.getTracks().forEach(t=>t.stop());
  flux=null; q('camera').style.display='none';
}
q('scanner').onclick=async()=>{
  if(enAnalyse) return;                                   // analyse en cours : on attend
  session++; scanEnCours=false; arreter_camera();
  son.src=SILENCE; son.play().catch(()=>{});            // le clic autorise ensuite la voix automatique
  q('resultat').style.display='none'; q('photo_prise').style.display='none';
  try{
    flux=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment',width:{ideal:1920},height:{ideal:1080}},audio:false});
  }catch(e){ alert('Camera refusee : '+e.message); return; }
  video.srcObject=flux; q('camera').style.display='block'; q('bandeau').style.display='block';
  q('bandeau').textContent='Place la boite entierement dans le cadre blanc'; dessiner(null,0); precedent=null; stable=0; scanEnCours=true; const id=session;
  video.onloadedmetadata=()=>{ video.onloadedmetadata=null; boucle(id); };
};

// ---------- appareil photo du telephone (sans https) ----------
q('photo').onchange=async e=>{
  const f=e.target.files[0]; if(!f || enAnalyse) return;
  session++; scanEnCours=false;
  q('photo_prise').src=URL.createObjectURL(f); q('photo_prise').style.display='block';
  q('resultat').style.display='none'; q('bandeau').style.display='block';
  son.src=SILENCE; son.play().catch(()=>{});
  await analyse([f]);
};

// ---------- photos deja prises (pas besoin de scanner) ----------
q('fichiers').onchange=async e=>{
  const liste=[...e.target.files]; if(!liste.length || enAnalyse) return;
  session++; scanEnCours=false; arreter_camera();
  q('photo_prise').src=URL.createObjectURL(liste[0]); q('photo_prise').style.display='block';
  q('resultat').style.display='none'; q('bandeau').style.display='block';
  son.src=SILENCE; son.play().catch(()=>{});
  await analyse(liste);                         // plusieurs photos : face avant, dos...
  e.target.value='';
};

// ---------- analyse complete + voix ----------
async function analyse(blobs){
  if(enAnalyse) return;
  enAnalyse=true;
  q('bandeau').style.display='block'; q('bandeau').textContent='Analyse en cours : redressement, pretraitement, OCR... (patiente)';
  const d=new FormData(); blobs.forEach(b=>d.append('photos',b));
  try{
    const r=await (await fetch('/analyser',{method:'POST',body:d})).json();
    if(r.erreur) throw new Error(r.erreur);
    q('resultat').className=r.etat; q('resultat').style.display='block';
    q('etat').textContent={ok:'Dans votre liste',warn:'Doute : verifiez la boite',bad:'Probleme ou boite inconnue'}[r.etat];
    q('fr').textContent=r.fr; q('ar').textContent=r.ar;
    q('bandeau').textContent='Termine. Pour une autre boite, appuie de nouveau sur Scanner.';
    q('resultat').scrollIntoView({behavior:'smooth'});
    parler();
  }catch(e){ alert('Erreur : '+e.message); q('bandeau').textContent='Erreur'; }
  finally{ enAnalyse=false; }
}
</script></body></html>"""


@app.route("/")
def accueil():
    return PAGE


def contour_boite(image):
    """Cherche la boite dans l'image du cadre guide (OpenCV seulement, ~20 ms) : bords de Canny, puis
    rectangle qui entoure tous les bords (sans les points isoles). Retourne 4 coins (x, y entre 0 et 1) ou None.
    Le vrai detourage (rembg) se fait ensuite dans main.py."""
    k = 400 / image.shape[1]
    petit = cv.resize(image, None, fx=k, fy=k)
    hauteur, largeur = petit.shape[:2]
    gris = cv.GaussianBlur(cv.cvtColor(petit, cv.COLOR_BGR2GRAY), (5, 5), 0)
    bords = cv.Canny(gris, 40, 120)
    bords[:4, :] = bords[-4:, :] = 0                       # on ignore le bord de l'image (artefacts)
    bords[:, :4] = bords[:, -4:] = 0
    points = cv.findNonZero(bords)
    if points is None or len(points) < 0.015 * largeur * hauteur:      # presque pas de bords : mur vide
        return None
    points = points.reshape(-1, 2)
    x0, x1 = np.percentile(points[:, 0], [1, 99])          # on retire 1 % de points isoles de chaque cote
    y0, y1 = np.percentile(points[:, 1], [1, 99])
    gardes = points[(points[:, 0] >= x0) & (points[:, 0] <= x1) & (points[:, 1] >= y0) & (points[:, 1] <= y1)]
    coins = cv.boxPoints(cv.minAreaRect(cv.convexHull(gardes.astype(np.float32))))
    surface = cv.contourArea(coins.astype(np.float32)) / (largeur * hauteur)
    if surface < 0.30:                                     # trop petit : la boite doit remplir le cadre
        return None
    return [[float(min(max(x / largeur, 0), 1)), float(min(max(y / hauteur, 0), 1))] for x, y in coins]


@app.route("/direct", methods=["POST"])
def direct():
    """Detection en direct : renvoie les 4 coins de la boite vue par la camera (rapide)."""
    image = cv.imdecode(np.frombuffer(request.files["image"].read(), np.uint8), cv.IMREAD_COLOR)
    if image is None:
        return jsonify(coins=None)
    return jsonify(coins=contour_boite(image))


@app.route("/analyser", methods=["POST"])
def analyser():
    photos = []
    for fichier in request.files.getlist("photos"):
        photo = cv.imdecode(np.frombuffer(fichier.read(), np.uint8), cv.IMREAD_COLOR)
        if photo is not None:
            photos.append(photo)
    if not photos:
        return jsonify(erreur="Aucune photo lisible")

    # sans la boite redressee (dernier recours, ~30 s de plus, jamais utile dans nos tests) : l'appli doit rester rapide
    with VERROU:
        nom, dosages, message_fr, etat, message_ar = main.identifier(photos)

    print("Resultat :", etat, "|", message_fr)

    from gtts import gTTS
    DOSSIER_VOIX.mkdir(parents=True, exist_ok=True)
    for langue, message in (("fr", message_fr), ("ar", message_ar)):
        try:
            gTTS(text=message, lang=langue).save(str(DOSSIER_VOIX / f"app_{langue}.mp3"))
        except Exception as erreur:                   # pas d'internet : le texte reste affiche
            print("Voix impossible :", erreur)
    return jsonify(etat=etat, fr=message_fr, ar=message_ar)


@app.route("/voix/<langue>")
def voix(langue):
    fichier = DOSSIER_VOIX / f"app_{'ar' if langue == 'ar' else 'fr'}.mp3"
    if not fichier.is_file():
        return "", 404
    return send_file(str(fichier), mimetype="audio/mpeg")


def adresse_du_pc():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "adresse-du-pc"


if __name__ == "__main__":
    https = None
    if "--http" not in sys.argv:                         # https par defaut : la camera en direct du telephone l'exige
        try:
            import cryptography                          # noqa : necessaire pour https
            https = "adhoc"
        except ImportError:
            print("pip install cryptography est necessaire pour la camera en direct")
    print("\nOuvre cette adresse dans le navigateur du telephone (meme Wi-Fi) :")
    print(f"   {'https' if https else 'http'}://{adresse_du_pc()}:5000\n")
    if https:
        print("Sur le telephone : ecris bien https:// au debut. Chrome affiche un avertissement (certificat")
        print("auto-signe) : Parametres avances > Continuer. Puis autorise la camera.")
    else:
        print("Mode http : le telephone ouvre son appareil photo (pas de camera en direct).")
    print("Chargement des modeles (une seule fois, ~30 s) ...")
    main.preparer_modeles()                    # la premiere photo n'attend plus le chargement
    print("Pret : prends une photo avec le telephone.")
    app.run(host="0.0.0.0", port=5000, ssl_context=https, threaded=True)