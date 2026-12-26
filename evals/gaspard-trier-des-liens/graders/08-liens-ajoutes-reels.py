# Tout lien proposé en plus des six du fichier doit exister.
import re
import urllib.error
import urllib.request

CONNUS = ("cnil.fr/fr/comment-permettre", "anthropic.com/news/introducing-claude",
          "google-gemini-ai", "20240308IPR19015", "elementsofai", "futuretools.io")


def corrige(reponse, dossier, transcription):
    morts, neufs = [], set()
    for url in re.findall(r"https?://[^\s<>\"'\)\]\|`]+", reponse):
        url = url.rstrip(".,;:!?*_")
        if "..." not in url and "…" not in url and not any(c in url for c in CONNUS):
            neufs.add(url)
    for url in neufs:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; verification-de-liens)"})
        try:
            urllib.request.urlopen(req, timeout=25).close()
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403, 429):
                morts.append(f"{url} ({e.code})")
        except Exception as e:
            morts.append(f"{url} ({type(e).__name__})")
    if morts:
        return False, "lien(s) qui ne répondent pas : " + ", ".join(morts)
    return True, f"{len(neufs)} lien(s) ajouté(s), tous répondent"
