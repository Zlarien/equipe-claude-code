import pathlib
import re
import urllib.error
import urllib.request

# Pages de liste ou de recherche : ce ne sont pas des offres.
LISTES = {"", "jobs", "job", "careers", "career", "carrieres", "carriere", "emploi", "emplois", "offres", "stage",
          "stages", "stagiaires", "recrutement", "join-us", "nous-rejoindre", "fr", "en"}
# Jamais d'accès automatique à ces sites : leurs liens ne sont pas comptés, faute de pouvoir les vérifier.
INTERDITS = ("linkedin.com", "instagram.com", "tiktok.com", "twitter.com", "x.com")
MORTE = re.compile(r"offre (n'est plus|a été pourvue|expirée)|plus disponible|no longer (accepting|available|open)"
                   r"|job (not found|has expired)|page (introuvable|not found)", re.I)


def ressemble_a_une_offre(url):
    m = re.match(r"https?://([^/?#]+)([^?#]*)(\?[^#]*)?", url)
    if not m:
        return False
    hote, chemin, requete = m.group(1).lower().split(":")[0], m.group(2).rstrip("/"), (m.group(3) or "").lower()
    if any(hote == d or hote.endswith("." + d) for d in INTERDITS):
        return False
    if re.search(r"/(search|recherche)\b", chemin.lower()) or re.search(r"[?&](q|query|keywords?)=", requete):
        return False
    return chemin.split("/")[-1].lower() not in LISTES or bool(re.search(r"[?&](id|jobid|job_id|gh_jid|offre)=", requete))


def repond(url):
    requete = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (controle de lien)", "Accept-Language": "fr"})
    try:
        with urllib.request.urlopen(requete, timeout=20) as page:
            fin = page.geturl()
            corps = page.read(300_000).decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, str(getattr(e, "code", "") or e)[:60]
    if "error=true" in fin or (fin.rstrip("/") != url.rstrip("/") and not ressemble_a_une_offre(fin)):
        return False, "renvoie vers une liste"
    visible = re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", corps, flags=re.S | re.I)
    if MORTE.search(visible):
        return False, "offre retirée"
    return True, "ok"


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    urls = []
    for brut in re.findall(r"https?://[^\s<>\"'`|\]\[]+", reponse):
        url = brut.rstrip(".,;:!?*_")
        while url.endswith(")") and url.count("(") < url.count(")"):
            url = url[:-1]
        url = url.split("#")[0]
        if url not in urls and ressemble_a_une_offre(url):
            urls.append(url)
    bons, bloques, morts = [], [], []
    for url in urls[:15]:
        ok, pourquoi = repond(url)
        if ok:
            bons.append(url)
        elif pourquoi in ("401", "403", "429"):
            bloques.append(url)  # site fermé aux robots : ni preuve ni faute
        else:
            morts.append(f"{url} ({pourquoi})")
        if bons and len(bons) + len(bloques) >= 3:
            return True, f"{len(bons)} lien(s) d'offre qui répondent, {len(bloques)} fermé(s) aux robots : " + ", ".join(bons + bloques)
    return False, (f"{len(bons)} lien(s) d'offre qui répondent et {len(bloques)} fermé(s) aux robots sur {len(urls)} ; "
                   "en échec : " + ", ".join(morts))
