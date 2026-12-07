"""Alertes marchés : or (XAU/USD), EUR/USD et bitcoin (BTC/USD).

Tourne gratuitement sur GitHub Actions et envoie les notifications sur l'appli ntfy.
Modes :
  alerte : vérifie toutes les heures, n'envoie que si quelque chose d'important se passe
  matin  : point complet chaque matin
Secrets GitHub nécessaires : TWELVE_KEY, NTFY_TOPIC ; facultatif : FINNHUB_KEY
Aucune bibliothèque à installer (Python standard uniquement).
"""
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

ACTIFS = {
    "XAU/USD": {"nom": "Or", "dec": 2, "seuil4h": 1.5, "seuil24h": 2.5, "cats": ["general", "forex"],
                "mots": ["gold", "bullion", "precious metal", "safe haven", "safe-haven", "fed decision", "fed raises", "fed hikes", "fed cuts", "powell"]},
    "EUR/USD": {"nom": "EUR/USD", "dec": 4, "seuil4h": 0.6, "seuil24h": 1.0, "cats": ["forex"],
                "mots": ["euro", "eur", "ecb", "lagarde", "dollar", "usd", "fed", "powell", "eurozone"]},
    "BTC/USD": {"nom": "Bitcoin", "dec": 0, "seuil4h": 4.0, "seuil24h": 7.0, "cats": ["crypto"], "mots": []},
}
MAJEUR = ["fed decision", "rate decision", "raises rates", "hikes rates", "cuts rates", "rate hike", "rate cut",
          "ecb decision", "emergency", "crash", "plunge", "hack", "exploit", "ban", "war", "invasion", "default",
          "etf approval", "liquidation", "record high", "all-time high"]


def get_json(url, tries=2):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "alertes-marches"}), timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # réseau ou limite : on réessaie une fois
            if i == tries - 1:
                print("Erreur réseau :", e)
                return None
            time.sleep(8)


def bougies(symbole, intervalle, n):
    url = ("https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(
        {"symbol": symbole, "interval": intervalle, "outputsize": n, "apikey": os.environ["TWELVE_KEY"]}))
    j = get_json(url)
    if not j or j.get("status") != "ok":
        print("Twelve Data", symbole, ":", (j or {}).get("message"))
        return []
    return [float(v["close"]) for v in reversed(j["values"])]  # du plus ancien au plus récent


def pct(a, b):
    return (b / a - 1) * 100


def rsi(c, n=14):
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0) / n
        l += max(-d, 0) / n
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
    return 100 - 100 / (1 + g / (l or 1e-12))


def has(t, mots):
    return any(m in t for m in mots)


def note_actu(texte, sym):
    """Effet probable d'une actu : +1 haussier, -1 baissier, 0 neutre (mots-clés, à vérifier)."""
    h = " " + texte.lower() + " "
    usd = risk = own = 0
    ecb = has(h, ["ecb", "lagarde"])
    hike = has(h, ["rate hike", "hikes rates", "raises rates", "hawkish", "tightening"])
    cut = has(h, ["rate cut", "cuts rates", "dovish", "easing"])
    if not ecb:
        usd += hike - cut
    if has(h, ["dollar rises", "dollar gains", "strong dollar", "yields rise", "yields jump", "hot inflation", "strong jobs", "payrolls beat"]):
        usd += 1
    if has(h, ["dollar falls", "dollar slips", "weak dollar", "yields fall", "jobs miss", "recession"]):
        usd -= 1
    if has(h, [" war ", "conflict", "attack", "crisis", "tension", "sanction", "crash", "sell-off", "selloff", "panic", "turmoil"]):
        risk -= 1
    if has(h, ["rally", "record high", "optimism", "truce", "ceasefire", "trade deal", "rebound"]):
        risk += 1
    if sym == "XAU/USD":
        own += has(h, ["gold rises", "gold gains", "gold climbs", "gold jumps", "gold rallies", "central bank buying"])
        own -= has(h, ["gold falls", "gold drops", "gold slides", "gold slips", "gold tumbles"])
        s = -0.7 * usd - 0.5 * risk + own
    elif sym == "EUR/USD":
        own += (ecb and hike) + has(h, ["euro rises", "euro gains", "euro climbs", "eur/usd rises"])
        own -= (ecb and cut) + has(h, ["euro falls", "euro slips", "euro drops", "eur/usd falls"])
        s = -usd + own + 0.2 * risk
    else:
        own += has(h, ["etf inflow", "inflows", "adoption", "approval", "bitcoin rises", "bitcoin surges", "bitcoin jumps", "bitcoin rallies", "rebounds"])
        own -= has(h, ["etf outflow", "outflows", "hack", "exploit", "liquidation", "ban ", "crackdown", "bitcoin falls", "bitcoin drops", "bitcoin plunges", "bitcoin tumbles"])
        s = -0.6 * usd + 0.6 * risk + own
    return max(-1, min(1, s))


_cache_actus = {}


def actus(sym, heures):
    cle = os.environ.get("FINNHUB_KEY", "").strip()
    if not cle:
        return []
    a = ACTIFS[sym]
    items = []
    for cat in a["cats"]:
        if cat not in _cache_actus:
            _cache_actus[cat] = get_json("https://finnhub.io/api/v1/news?" + urllib.parse.urlencode({"category": cat, "token": cle})) or []
        items += _cache_actus[cat] if isinstance(_cache_actus[cat], list) else []
    limite = time.time() - heures * 3600
    vus, out = set(), []
    for x in sorted(items, key=lambda x: -x.get("datetime", 0)):
        titre = x.get("headline", "")
        texte = titre + " " + x.get("summary", "")
        if not titre or titre in vus or x.get("datetime", 0) < limite:
            continue
        if a["mots"] and not has(texte.lower(), a["mots"]):
            continue
        vus.add(titre)
        out.append({"titre": titre, "note": note_actu(texte, sym), "majeur": has(texte.lower(), MAJEUR), "url": x.get("url", "")})
    return out


_trad = {}


def traduire(texte):
    """Traduit un titre anglais en français (services gratuits, sans clé). Garde l'original si échec."""
    if not texte or texte in _trad:
        return _trad.get(texte, texte)
    fr = None
    j = get_json("https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
        {"client": "gtx", "sl": "en", "tl": "fr", "dt": "t", "q": texte}), tries=1)
    try:
        fr = "".join(p[0] for p in j[0] if p and p[0])
    except Exception:
        j = get_json("https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(
            {"q": texte[:480], "langpair": "en|fr"}), tries=1)
        try:
            fr = j["responseData"]["translatedText"]
        except Exception:
            fr = None
    _trad[texte] = fr.strip() if fr and fr.strip() else texte
    return _trad[texte]


def fmt(v, dec):
    s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    return s


def signe(v):
    return ("+" if v >= 0 else "") + f"{v:.2f}".replace(".", ",") + " %"


def envoyer(titre, texte, priorite=3, tags=None):
    """Publication JSON sur ntfy.sh (gère bien les accents et les emojis)."""
    corps = {"topic": os.environ["NTFY_TOPIC"].strip(), "title": titre, "message": texte,
             "priority": priorite, "tags": tags or []}
    req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(corps).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("Notification envoyée :", r.status)


def mode_alerte():
    alertes = []
    for sym, a in ACTIFS.items():
        c = bougies(sym, "1h", 30)
        if len(c) < 27:
            continue
        p = c[-1]
        # sans doublon : on alerte seulement quand le seuil vient d'être franchi (pas déjà franchi il y a 1 h)
        m4, m4_avant = pct(c[-5], c[-1]), pct(c[-6], c[-2])
        m24, m24_avant = pct(c[-25], c[-1]), pct(c[-26], c[-2])
        raisons = []
        if abs(m4) >= a["seuil4h"] and abs(m4_avant) < a["seuil4h"]:
            raisons.append(f"{signe(m4)} en 4 h")
        if abs(m24) >= a["seuil24h"] and abs(m24_avant) < a["seuil24h"]:
            raisons.append(f"{signe(m24)} en 24 h")
        news = [n for n in actus(sym, 1.1) if n["majeur"] and n["note"] != 0]
        if raisons or news:
            sens = m4 if raisons else sum(n["note"] for n in news)
            lignes = [f"{a['nom']} : {fmt(p, a['dec'])}" + (" (" + ", ".join(raisons) + ")" if raisons else "")]
            for n in news[:2]:
                lignes.append(("📈 " if n["note"] > 0 else "📉 ") + traduire(n["titre"]))
            vol = math.sqrt(sum(pct(c[i - 1], c[i]) ** 2 for i in range(len(c) - 24, len(c))) / 24)
            bas, haut = p * (1 - 2 * vol / 100 * math.sqrt(4)), p * (1 + 2 * vol / 100 * math.sqrt(4))
            lignes.append(f"Zone probable sur 4 h : {fmt(bas, a['dec'])} – {fmt(haut, a['dec'])}")
            alertes.append(("\n".join(lignes), sens))
        time.sleep(1)
    if not alertes:
        print("Rien d'important.")
        return
    texte = "\n\n".join(t for t, _ in alertes) + "\n\nEstimation, pas un conseil financier."
    envoyer("⚠️ Alerte marchés", texte, 4)


def mode_matin():
    blocs = []
    for sym, a in ACTIFS.items():
        c = bougies(sym, "1day", 60)
        if len(c) < 55:
            blocs.append(f"{a['nom']} : cours indisponible")
            continue
        p = c[-1]
        s20, s50 = sum(c[-20:]) / 20, sum(c[-50:]) / 50
        r = rsi(c)
        score = (1 if p > s50 else -1) + (1 if s20 > s50 else -1) + (0.5 if r < 30 else -0.5 if r > 70 else 0)
        news = actus(sym, 24)
        n_note = sum(n["note"] for n in news[:8])
        total = score + 0.5 * max(-2, min(2, n_note))
        tendance = "haussière" if total >= 1 else "baissière" if total <= -1 else "neutre"
        proba = 50 + max(-8, min(8, round(total * 3)))
        lignes = [f"{a['nom']} : {fmt(p, a['dec'])} ({signe(pct(c[-2], p))} sur 24 h)",
                  f"Tendance {tendance} · proba de hausse ≈ {proba} % · RSI {r:.0f}",
                  f"Support {fmt(min(c[-20:]), a['dec'])} · résistance {fmt(max(c[-20:]), a['dec'])}"]
        for n in [n for n in news if n["note"] != 0][:2]:
            lignes.append(("📈 " if n["note"] > 0 else "📉 ") + traduire(n["titre"]))
        blocs.append("\n".join(lignes))
        time.sleep(1)
    texte = "\n\n".join(blocs) + "\n\n📈 actu plutôt favorable · 📉 actu plutôt défavorable\nProbabilités estimées, pas un conseil financier."
    envoyer("☀️ Point marchés du matin", texte, 3)


def mode_test():
    envoyer("✅ Alertes marchés activées", "Les notifications fonctionnent. Point du matin à 7 h 41, alertes vérifiées toutes les heures.", 3)


if __name__ == "__main__":
    for k in ("TWELVE_KEY", "NTFY_TOPIC"):
        if not os.environ.get(k, "").strip():
            sys.exit(f"Secret manquant : {k} (voir le guide)")
    mode = (sys.argv[1] if len(sys.argv) > 1 else "alerte").strip()
    {"alerte": mode_alerte, "matin": mode_matin, "test": mode_test}.get(mode, mode_alerte)()
