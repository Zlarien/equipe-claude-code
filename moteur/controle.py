"""La porte : refuse un texte qui affirme sans preuve ou qui casse les règles de son format."""
from __future__ import annotations

import argparse
import json
import re
from bisect import bisect_right
from pathlib import Path

from moteur import commun, faits, nettoie

_REGLES = json.loads((Path(__file__).with_name("formats.json")).read_text(encoding="utf-8"))
FORMATS = _REGLES["formats"]
_FORMULES = [re.compile(f"(?i)(?<![\\w])(?:{m})") for m in _REGLES["formules"]]
_TOURNURES = [{**t, "motif": re.compile(t["motif"])} for t in _REGLES["tournures"]]

_TROU = re.compile(r"\[[^\[\]\n]{0,200}\]|\[\s*[àa] (?:préciser|compléter|demander|remplir)[^\n]*")
_LIEN = re.compile(r"(?i)https?://\S+|www\.\S+|(?<![\w@.-])[\w-]+(?:\.[\w-]+)*\."
                   r"(?:com|fr|io|ai|dev|org|net|eu|co|app|example)(?![\w-])(?:/\S*)?")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B55]"
                    "(?:[\uFE0F\U0001F3FB-\U0001F3FF]|\u200d[\U0001F000-\U0001FAFF\u2600-\u27BF])*")
_HASHTAG = re.compile(r"(?<!\w)#\w+")


def mots(texte: str) -> list:
    return [m for m in texte.split() if any(c.isalnum() for c in m)]


def _court(texte: str, n: int = 60) -> str:
    texte = " ".join(texte.split())
    return texte if len(texte) <= n else texte[:n].rstrip() + "…"


class Porte:
    """Un texte en cours de contrôle : ses refus (ligne, message) et ses avis."""

    def __init__(self, contenu: str, format: str, contexte, chemin, premium: bool):
        self.t = faits.Texte(contenu)
        entete = self.t.valeur("format").lower()
        self.format = entete or format or ""
        if self.format not in FORMATS:
            quoi = f"format « {self.format} » inconnu" if self.format else "format non précisé"
            raise commun.Erreur(f"{quoi} : mets « format: ... » dans l'en-tête ou passe --format "
                                f"({', '.join(FORMATS)})")
        self.r = FORMATS[self.format]
        self.contexte_chemin = contexte
        self.contexte = commun.lire(contexte) if contexte else ""
        self.chemin, self.premium = chemin, premium
        self.refus, self.avis = [], []
        if entete and format and entete != format:
            self.avis.append(f"l'en-tête dit « {entete} » : c'est lui qui est suivi, pas --format {format}")
        # Tout ce qui part vers le lecteur : l'objet, puis le corps.
        objet, n_objet = self.t.entete.get("objet", ("", 0))
        lignes = ([(n_objet, objet)] if objet else []) + self.t.corps
        self.numeros = [n for n, _ in lignes]
        self.tout = "\n".join(l for _, l in lignes)
        self.debuts = [0]
        for _, l in lignes[:-1]:
            self.debuts.append(self.debuts[-1] + len(l) + 1)
        self.corps = "\n".join(l for _, l in self.t.corps)
        self.valides, self.cassees = [], []  # positions des extraits prouvés ou mal prouvés
        self.sources_valides = []

    def ligne(self, position: int) -> int:
        return self.numeros[bisect_right(self.debuts, position) - 1] if self.numeros else 1

    def refuser(self, ligne: int, message: str) -> None:
        self.refus.append((ligne, f"ligne {ligne} : {message}"))

    # --- les durs communs -------------------------------------------------

    def communs(self) -> None:
        if not self.corps.strip():
            self.refuser(1, "texte vide, écris le texte sous l'en-tête")
            return
        if "preuves" in self.t.entete:
            self.refuser(self.t.entete["preuves"][1], "preuves dans l'en-tête, elles n'y sont pas lues : mets-les "
                                                      "après le texte, sous une ligne <!-- preuves -->")
        for m in _TROU.finditer(self.tout):
            self.refuser(self.ligne(m.start()),
                         f"trou « {_court(m[0])} », remplis-le (s'il n'y a que l'utilisateur qui sait, demande-lui)")
        self.typographie()
        self.formules()
        self.preuves()
        self.chiffres()
        self.vecu()

    def typographie(self) -> None:
        vues = set()
        for i, c in enumerate(self.tout):
            if c in nettoie.TIRETS:
                quoi = "tiret long"
            elif nettoie.invisible(self.tout, i) is not None:
                quoi = f"caractère invisible (U+{ord(c):04X})"
            else:
                continue
            n = self.ligne(i)
            if (n, quoi) not in vues:
                vues.add((n, quoi))
                self.refuser(n, f"{quoi}, lance equipe.py nettoie sur ce fichier")

    def formules(self) -> None:
        droit = faits.droit(self.tout)
        trouvees = [(m.start(), m.end()) for motif in _FORMULES for m in motif.finditer(droit)]
        fin = -1
        for a, b in sorted(trouvees):
            if a >= fin:
                b += re.match(r"(?:(?<=d)')?\w*", droit[b:]).end()  # le mot entier
                fin = b
                self.refuser(self.ligne(a), f"formule toute faite « {_court(self.tout[a:b])} », "
                                            "dis le fait directement")
        for t in _TOURNURES:
            if self.r["canal"] in t["canaux"]:
                for m in t["motif"].finditer(droit):
                    self.refuser(self.ligne(m.start()), f"{t['nom']} : « {_court(m[0])} », {t['geste']}")

    def preuves(self) -> None:
        for n, ligne in self.t.illisibles:
            self.refuser(n, f"preuve illisible « {_court(ligne)} », écris - « extrait exact » : fichier:ligne")
        for n, extrait, source in self.t.preuves:
            places = faits.situer(extrait, self.tout)
            if not places:
                self.refuser(n, f"preuve « {_court(extrait)} » : cet extrait n'est pas dans le texte, "
                                "recopie-le exactement ou retire la preuve")
                continue
            raison = faits.verifier(extrait, source, self.chemin)
            if raison:
                self.cassees += places
                self.refuser(n, f"preuve « {_court(extrait)} » : {raison}, corrige la source "
                                "ou retire la phrase")
            else:
                self.valides += places
                self.sources_valides.append((places, source))

    def chiffres(self) -> None:
        connus = faits.connus(self.contexte_chemin)
        masque = _TROU.sub(lambda m: " " * len(m[0]), self.tout)
        vus = set()
        for c in faits.a_prouver(masque):
            if any(a <= c.debut and c.fin <= b for a, b in self.valides + self.cassees):
                continue
            ou = faits.ou_est(c, connus)
            if ou:
                if c.cle not in vus:
                    vus.add(c.cle)
                    self.avis.append(f"« {c.vu} » sans preuve, mais présent dans {ou}")
                continue
            self.refuser(self.ligne(c.debut), f"« {c.vu} » sans source, ajoute la preuve sous "
                                              "<!-- preuves --> ou retire le chiffre")

    def vecu(self) -> None:
        phrases = faits.phrases(self.tout)
        deja = set()
        for debut, _, vu in faits.vecus(self.tout):
            a, b = next(((a, b) for a, b in phrases if a <= debut < b), (debut, debut + 1))
            if (a, b) in deja or any(x < b and a < y for x, y in self.valides + self.cassees):
                continue
            deja.add((a, b))
            self.refuser(self.ligne(debut), f"« {vu} » raconte un vécu sans preuve, ajoute la preuve "
                                            "(journal.md:ligne, ou « dit le AAAA-MM-JJ ») ou reformule")

    # --- les formats -------------------------------------------------------

    def post(self) -> None:
        r = self.r
        lignes = [(n, l.strip()) for n, l in self.t.corps
                  if l.strip() and not re.fullmatch(r"(?:\s*#\w+)+\s*", l)]
        if not lignes:
            return
        defauts = []  # un seul est un avis, deux font un refus ; un goût reste toujours un avis
        n1, accroche = lignes[0]
        if len(mots(accroche)) >= r["accroche_mots_refus"]:
            self.refuser(n1, f"accroche de {len(mots(accroche))} mots, ramène-la à {r['accroche_mots']} au plus")
        elif len(mots(accroche)) > r["accroche_mots"]:
            defauts.append((n1, f"accroche de {len(mots(accroche))} mots, vise {r['accroche_mots']} au plus"))
        if "?" in accroche:
            defauts.append((n1, "le post ouvre sur une question, ouvre sur un fait, un chiffre ou une scène"))
        if _EMOJI.search(accroche):
            defauts.append((n1, "emoji dans l'accroche, retire-le"))
        if len(lignes) > 2:
            n2, relance = lignes[1]
            if len(accroche) + len(relance) > r["coupure_car"]:
                defauts.append((n2, f"accroche et relance font {len(accroche) + len(relance)} caractères, "
                                    f"{r['coupure_car']} au plus : raccourcis-les"))
            if any(n == n2 + 1 and l.strip() for n, l in self.t.corps):
                self.avis.append(f"ligne {n2} : saute une ligne après la relance, la coupure « plus » tombe là")
        longueur = len(self.corps)
        if longueur >= r["car_refus"]:
            self.refuser(n1, f"{longueur} caractères, LinkedIn coupe à {r['car_refus']} : raccourcis")
        elif longueur > r["car_max"]:
            defauts.append((n1, f"{longueur} caractères, {r['car_max']} au plus : coupe des lignes"))
        elif longueur < r["car_min"]:  # jamais un défaut : réclamer de la longueur fait inventer
            self.avis.append(f"post court ({longueur} caractères) : très bien si tout est dit, "
                             "n'ajoute rien pour rallonger")
        longues = [n for n, l in lignes if len(mots(l)) > r["ligne_mots"]]
        if len(longues) > r["part_lignes_longues"] * len(lignes):
            self.avis.append(f"{len(longues)} lignes sur {len(lignes)} dépassent {r['ligne_mots']} mots "
                             f"(ligne {longues[0]} d'abord), va à la ligne")
        ps = next((i for i in range(max(1, len(lignes) - 3), len(lignes))
                   if re.match(r"(?i)^\W*p\.?-?\s?s\.?(?!\w)", lignes[i][1])), len(lignes))
        corps = lignes[:ps]
        fermees = [bool(re.search(r"(?<!\.)\.$|!$", _EMOJI.sub("", l).rstrip(" \"'»)*_"))) for _, l in corps[:-1]]
        if len(fermees) >= 3 and fermees.count(False) < r["part_lignes_ouvertes"] * len(fermees):
            self.avis.append(f"seulement {fermees.count(False)} ligne(s) ouverte(s) sur {len(fermees)}, "
                             "laisse des phrases continuer à la ligne suivante")
        n_fin, chute = corps[-1]
        if len(corps) > 2 and len(mots(chute)) > r["chute_mots"]:
            defauts.append((n_fin, f"dernière ligne de {len(mots(chute))} mots, finis sur une ligne forte "
                                   f"de {r['chute_mots']} mots au plus"))
        if len(_HASHTAG.findall(self.corps)) > r["hashtags"]:
            defauts.append((n1, f"{len(_HASHTAG.findall(self.corps))} hashtags, {r['hashtags']} au plus"))
        if len(_EMOJI.findall(self.corps)) > r["emojis"]:
            defauts.append((n1, f"{len(_EMOJI.findall(self.corps))} emojis, {r['emojis']} au plus"))
        for n, message in defauts:
            if len(defauts) > 1:
                self.refuser(n, message)
            else:
                self.avis.append(f"ligne {n} : {message}")
        for n, l in self.t.corps:
            if _LIEN.search(l):
                self.refuser(n, "lien dans le post, mets-le en premier commentaire")
            if _APPAT.search(faits.droit(l)):
                self.refuser(n, "« commente un mot » : donne la ressource dans le post")
        self.lignes_a_couper(lignes, ps)

    def lignes_a_couper(self, lignes: list, ps: int) -> None:
        """Chaque ligne gagne sa place : annonce, bilan vague, écho et abstraction sautent."""
        deja = set()
        for i, (n, ligne) in enumerate(lignes):
            l = faits.droit(ligne)
            nus = faits.racines(l)
            pourquoi = ""
            if i and _ANNONCE.search(l):
                pourquoi = "annonce ce qui vient au lieu de le dire"
            elif _VAGUE.search(l) and not re.search(r"\d", l):
                pourquoi = "vague, mets un chiffre, un nom ou un geste à la place"
            elif 1 < i < ps and len(nus) >= 3 and nus <= deja and not faits.PUCE.match(ligne):
                pourquoi = "aucun mot neuf, tout est déjà dit plus haut"
            elif i and i < ps and len(_ABSTRAIT.findall(l)) >= 2 and not _CONCRET.search(l):
                pourquoi = "que des mots abstraits, ni personne ni fait"
            if pourquoi:
                self.refuser(n, f"ligne à couper « {_court(ligne)} » ({pourquoi}), supprime-la")
            elif _CREUX.search(l):
                self.avis.append(f"ligne {n} : « {_CREUX.search(l)[0]} » ne dit rien, retire-le")
            deja |= nus

    def x(self) -> None:
        if len(self.corps) > self.r["car_refus"]:
            self.refuser(self.t.corps[0][0], f"{len(self.corps)} caractères, {self.r['car_refus']} au plus : raccourcis")

    def blocs(self) -> list:
        """Les textes d'un fichier séparés par une ligne ===, chacun en [(ligne, texte)]."""
        blocs = [[]]
        for n, l in self.t.corps:
            if l.strip() == "===":
                blocs.append([])
            elif l.strip() or blocs[-1]:
                blocs[-1].append((n, l))
        return [b for b in blocs if b]

    def commentaire(self) -> None:
        r, debuts = self.r, {}
        post = faits.racines(self.contexte)
        if not self.contexte:
            self.avis.append("sans --contexte (le post commenté), reprise et paraphrase non vérifiées")
        for bloc in self.blocs():
            n = bloc[0][0]
            texte = "\n".join(l for _, l in bloc).strip()
            if len(mots(texte)) < r["mots_min"]:
                self.refuser(n, f"commentaire de {len(mots(texte))} mots, {r['mots_min']} au moins : ajoute "
                                "un cas, un détail ou une question précise")
            if len(texte) > r["car_refus"]:
                self.refuser(n, f"{len(texte)} caractères, {r['car_refus']} au plus : garde une seule idée")
            elif not r["car_vise_min"] <= len(texte) <= r["car_vise_max"]:
                self.avis.append(f"ligne {n} : {len(texte)} caractères, vise {r['car_vise_min']} "
                                 f"à {r['car_vise_max']}")
            if _COMPLIMENT.match(faits.droit(texte)):
                self.refuser(n, f"ouverture de compliment « {_court(texte, 30)} », commence par ton idée")
            if _LIEN.search(texte):
                self.refuser(n, "lien dans un commentaire, retire-le")
            if _HASHTAG.search(texte):
                self.refuser(n, "hashtag dans un commentaire, retire-le")
            if self.contexte:
                nus = faits.racines(texte)
                if not (nus & post or faits.cles(texte) & faits.cles(self.contexte)):
                    self.refuser(n, "rien n'est repris du post commenté, cite un détail précis")
                elif len(nus & post) > r["part_reprise"] * len(nus):
                    self.refuser(n, "paraphrase du post (plus de la moitié des mots repris), apporte "
                                    "quelque chose de neuf")
            debut = " ".join(faits.sans_accents(m.lower()).strip(".,;:!?") for m in mots(texte)[:2])
            if debut in debuts:
                self.refuser(n, f"commence comme le commentaire de la ligne {debuts[debut]}, "
                                "change l'attaque")
            debuts.setdefault(debut, n)

    def reponse(self) -> None:
        for bloc in self.blocs():
            n = bloc[0][0]
            texte = "\n".join(l for _, l in bloc).strip()
            if len(texte) > self.r["car_refus"]:
                self.refuser(n, f"réponse de {len(texte)} caractères, {self.r['car_refus']} au plus : raccourcis")
            if len(faits.phrases(texte)) > self.r["phrases"]:
                self.refuser(n, f"{len(faits.phrases(texte))} phrases, {self.r['phrases']} au plus")

    def note_linkedin(self) -> None:
        maximum = self.r["car_premium" if self.premium else "car_refus"]
        n = self.t.corps[0][0]
        if len(self.corps) > maximum:
            self.refuser(n, f"{len(self.corps)} caractères, {maximum} au plus : raccourcis")
        for n, l in self.t.corps:
            if _LIEN.search(l):
                self.refuser(n, "lien dans une note d'invitation, retire-le")
            vente = _VENTE.search(faits.droit(l))
            if vente:
                self.refuser(n, f"offre de vente dans la note (« {vente[0]} »), garde-la pour après l'acceptation")

    def sans_signature(self) -> list:
        """Le corps sans la formule de fin ni la signature."""
        lignes = self.t.corps
        fin = len(lignes)
        for i in range(len(lignes) - 1, 0, -1):
            if _POLITESSE_FIN.match(faits.droit(lignes[i][1])):
                fin = i
                break
        signature = [l.strip() for l in commun.profil().get("Signature", "").split("\n") if l.strip()]
        if signature:
            premiere = next((i for i, (_, l) in enumerate(lignes) if i and l.strip() == signature[0]), fin)
            fin = min(fin, premiere)
        return lignes[:fin]

    def email_prospection(self) -> None:
        r = self.r
        objet, n_objet = self.t.entete.get("objet", ("", 1))
        if not objet:
            self.refuser(1, "objet absent, ajoute « objet: ... » dans l'en-tête")
        elif len(mots(objet)) > r["objet_mots"] or len(objet) > r["objet_car"]:
            self.refuser(n_objet, f"objet de {len(mots(objet))} mots et {len(objet)} caractères, "
                                  f"{r['objet_mots']} mots et {r['objet_car']} caractères au plus")
        corps = self.sans_signature()
        n = corps[0][0]
        total = len(mots(" ".join(l for _, l in corps)))
        if not r["mots_min"] <= total <= r["mots_max"]:
            geste = "précise le fait et la demande" if total < r["mots_min"] else "coupe"
            self.refuser(n, f"corps de {total} mots hors signature, {r['mots_min']} à {r['mots_max']} : {geste}")
        # Les deux premières phrases après le « Bonjour ».
        decalage = len(self.tout) - len(self.corps)
        tetes = [(a + decalage, b + decalage) for a, b in faits.phrases(self.corps)
                 if not _SALUT.match(self.corps[a:b])][:2]
        prouve = any(x < b and a < y
                     for places, source in self.sources_valides
                     if not re.match(r"(?i)(?:.*[/\\])?(?:profil\.md|tarifs\.json)", source)
                     for x, y in places for a, b in tetes)
        if not prouve:
            self.refuser(self.ligne(tetes[0][0]) if tetes else n,
                         "aucun fait prouvé sur le destinataire dans les deux premières phrases, "
                         "ouvre sur ce que tu as lu chez lui, avec sa preuve")
        questions = [m.start() for m in re.finditer(r"\?+", self.corps)]
        if len(questions) != 1:
            ou = self.ligne(questions[1] + decalage) if questions else n
            self.refuser(ou, f"{len(questions)} question(s), il en faut une seule : la demande")
        droit = faits.droit(self.corps)
        if not _REFUS_POSSIBLE.search(droit):
            self.refuser(n, "aucune porte de sortie, ajoute une phrase comme « Répondez stop et "
                            "je ne vous écrirai plus. »")
        for m in _BIEN_ALLER.finditer(droit):
            self.refuser(self.ligne(m.start() + decalage), f"« {_court(m[0])} » : supprime, "
                                                           "commence par le fait")

    def relance(self) -> None:
        r = self.r
        corps = self.sans_signature()
        texte = "\n".join(l for _, l in corps)
        if len(mots(texte)) > r["mots_max"]:
            self.refuser(corps[0][0], f"relance de {len(mots(texte))} mots, {r['mots_max']} au plus : coupe")
        for n, l in self.t.corps:
            m = _RELANCE_CREUSE.search(faits.droit(l))
            if m:
                self.refuser(n, f"« {m[0]} » : remplace par l'élément neuf que tu apportes")
        if not self.contexte:
            self.avis.append("sans --contexte (le message d'avant), élément neuf non vérifié")
            return
        neufs = faits.racines(texte) - faits.racines(self.contexte) - faits.racines(_MOTS_DE_RELANCE)
        if len(neufs) < r["mots_neufs"] and not faits.cles(texte) - faits.cles(self.contexte):
            self.refuser(corps[0][0], "rien de neuf par rapport au message d'avant, apporte un fait, "
                                      "une date ou une ressource")

    def email(self) -> None:
        corps = self.sans_signature()
        total = len(mots(" ".join(l for _, l in corps)))
        if total > self.r["mots_max"]:
            self.avis.append(f"{total} mots, {self.r['mots_max']} suffisent")
        texte = "\n".join(l for _, l in corps)
        phrases = [texte[a:b] for a, b in faits.phrases(texte) if not _SALUT.match(texte[a:b])]
        demandes = [i for i, p in enumerate(phrases) if _DEMANDE.search(faits.droit(p))]
        if len(demandes) != 1:
            self.avis.append(f"{len(demandes)} demande(s) repérée(s), un email en porte une seule")
        elif demandes[0] > 1:
            self.avis.append("la demande arrive tard, mets-la dans les deux premières phrases")

    def lettre(self) -> None:
        r = self.r
        corps = self.sans_signature()
        n = corps[0][0]
        total = len(mots(" ".join(l for _, l in corps)))
        if not r["mots_min"] <= total <= r["mots_max"]:
            geste = "ajoute une preuve" if total < r["mots_min"] else "coupe"
            self.refuser(n, f"lettre de {total} mots, {r['mots_min']} à {r['mots_max']} : {geste}")
        entreprise = self.t.valeur("entreprise")
        if not entreprise:
            self.refuser(1, "nom de l'entreprise inconnu, ajoute « entreprise: ... » dans l'en-tête")
        elif not faits.situer(entreprise, self.corps):
            self.avis.append(f"la lettre ne nomme pas {entreprise} : vérifie qu'elle ne pourrait pas partir ailleurs")
        if len(self.sources_valides) < r["preuves_min"]:
            self.refuser(n, f"{len(self.sources_valides)} preuve(s) valable(s), il en faut "
                            f"{r['preuves_min']} : relie deux faits du profil à l'offre")
        for num, l in self.t.corps:
            m = _LETTRE_CREUSE.search(faits.droit(l))
            if m:
                self.refuser(num, f"« {m[0]} » : supprime et dis ce que tu as fait")

    def texte(self) -> None:
        pass

    def juger(self) -> None:
        self.communs()
        if self.corps.strip():
            getattr(self, self.format.replace("-", "_"))()
        self.refus.sort(key=lambda r: r[0])


# « comment » est aussi un mot français : seul « comment "X" » (anglais) compte.
_APPAT = re.compile(r"(?i:\bcommente[zr]?\b) (?:(?i:le mot )?[\"«] ?\w+|[A-ZÀ-Ý0-9]{2,}\b)|(?i:\bcomment) \"\w+\"|"
                    r"(?i:\b(?:écris|écrivez|tape[zr]?|mets|mettez)\b[^.!?\n]{0,30}\ben commentaire)")
_ANNONCE = re.compile(r"(?i)^\W*(?:dans ce (?:post|carrousel|fil)|je (?:vais|voulais) (?:te|vous) (?:raconter|"
                      r"expliquer|montrer|parler|partager|dire)|laisse[sz]?[- ]moi (?:te|vous)|je (?:t'|vous )"
                      r"(?:explique|raconte)\b|accroche[sz]?[- ](?:toi|vous)|tu vas voir|et ce n'est pas tout|"
                      r"petit (?:retour|post)|aujourd'hui,? je (?:te|vous) (?:parle|partage|présente)|"
                      r"let me (?:explain|tell you)|in this post)")
_VAGUE = re.compile(r"(?i)beaucoup de choses|(?:belle|super|incroyable|formidable|riche|magnifique) (?:expérience|"
                    r"aventure|opportunité|rencontre)|(?:expérience|aventure) (?:incroyable|unique|enrichissante|"
                    r"inoubliable|humaine)|j'ai (?:beaucoup|énormément|tellement) appris|hâte de (?:la suite|voir la "
                    r"suite|vous|découvrir)|ce n'est que le début|le début d'une|zone de confort|tout est possible|"
                    r"la clé du succès|que du bonheur|fier du chemin|merci à (?:tous|toutes|celles|ceux)|croire en "
                    r"(?:soi|ses rêves|tes rêves)|donner le meilleur|se dépasser|sortir (?:grandi|plus fort)|"
                    r"change(?:r|ra)? (?:tout|la donne|le monde)\b|l'avenir (?:nous|s'annonce)|game[- ]changer|"
                    r"grateful for|excited to|learned a lot|the journey")
_CREUX = re.compile(r"(?i)(?<!\w)(?:en fait|au final|en gros|tout simplement|il faut savoir que|le fait (?:de|que)|"
                    r"en train d[e']|afin d[e']|littéralement|totalement|complètement|honnêtement|concrètement|"
                    r"clairement|forcément|notamment|au niveau d[eu]|permet(?:tre|tent)? d[e'])")
_ABSTRAIT = re.compile(r"(?i)(?<!\w)(?:résultats?|expérience|aventure|parcours|défis?|opportunités?|passion|"
                       r"détermination|persévérance|apprentissage|valeurs?|impact|vision|réussite|succès|potentiel|"
                       r"avenir|discipline|motivation|croissance|évolution|innovation|progrès)(?!\w)")
_CONCRET = re.compile(r"\d|[«\"]|(?i:(?<!\w)(?:je|tu|vous|on|il|elle|ils|elles|nous|me|te|moi|toi|mon|ma|mes|ton|"
                      r"ta|tes|i|you|my|your|we|he|she)(?!\w)|(?<!\w)[jtm]')")
_COMPLIMENT = re.compile(r"(?i)\W*(?:super\b|excellente?\b|très (?:bon|belle|intéressant|juste|inspirant)|bel(?:le)? |"
                         r"magnifique|génial|top\b(?! ?\d)|merci (?:pour|du|de) (?:ce|le|ton|votre|ta) (?:post|partage|"
                         r"publication)|merci du partage|bravo|félicitations|(?:tellement|trop|si) vrai|c'est (?:tellement |"
                         r"si |très )?(?:vrai|juste|intéressant)\b|(?:post |article )?(?:intéressant|inspirant|pertinent)\b|"
                         r"waouh|wow|j'adore|(?:entièrement|totalement|complètement) d'accord|tout à fait\b|ça résonne|"
                         r"100 ?%)")
_VENTE = re.compile(r"(?i)\b(?:je (?:vous |te )?propose (?:mes|mon|ma|nos|notre|un audit|une démo)|"
                    r"(?:nos|mes) (?:services|offres|prestations|solutions|tarifs)|(?:notre|mon) (?:offre|solution|"
                    r"service|prestation|agence|outil|produit)|devis|tarifs?|démo|démonstration|audit (?:gratuit|"
                    r"offert)|essai gratuit|gratuite?(?:ment)?|réservez|prenons (?:un )?rendez-vous)\b|€")
_POLITESSE_FIN = re.compile(r"^\s*(?:--\s*$|(?i:(?:bien |très )?cordialement|bien à (?:vous|toi)|à (?:bientôt|très "
                            r"vite|vite)|(?:bonne|belle|excellente) (?:journée|soirée|semaine|fin de semaine)|"
                            r"(?:sincères )?salutations|merci(?: d'avance| beaucoup)?|sincèrement|respectueusement)"
                            r"[ ,.!]*(?:[A-ZÀ-Ý][\w.'-]* ?){0,3}$)")
_SALUT = re.compile(r"(?i)\s*(?:bonjour|bonsoir|madame|monsieur|cher|chère|salut|hello)\b[^.!?\n]{0,40},?\s*$")
_REFUS_POSSIBLE = re.compile(r"(?i)(?<![\w-])stop(?![\w-])|ne plus (?:être|recevoir|vous (?:écrire|solliciter|"
                             r"contacter|relancer))|ne (?:vous )?(?:écrirai|recontacterai|solliciterai|relancerai)"
                             r"(?: vous)? (?:plus|pas)|je n'insisterai pas|désinscri|désabonn|ne souhaitez (?:plus|pas)|"
                             r"d'autres messages|plus de messages?")
_BIEN_ALLER = re.compile(r"(?i)j'espère que (?:vous allez|tu vas|tout va|ce (?:message|mail|courriel) vous trouve|"
                         r"votre (?:semaine|journée)|vous vous portez)[^.!?\n]*|comment (?:allez-vous|vas-tu)|"
                         r"i hope (?:this|you)")
_RELANCE_CREUSE = re.compile(r"(?i)je me permets de (?:vous |te )?(?:relancer|revenir|recontacter)[^.,!?\n]*|"
                             r"(?:avez-vous|as-tu) eu (?:le temps|l'occasion)|sauf erreur(?: de ma part)?")
_MOTS_DE_RELANCE = ("bonjour merci cordialement message messages email courriel relance relancer revenir reviens "
                    "retour semaine dernier dernière précédent envoyé envoyais écrit écrivais échange échanger "
                    "disponible disponibilités temps occasion sujet proposition toujours encore voulais souhaitais "
                    "savoir intéresse intéressé petit suite journée")
_DEMANDE = re.compile(r"(?i)\?\s*$|\b(?:pouvez-vous|pourriez-vous|peux-tu|pourrais-tu|merci de|je vous demande|"
                      r"j'ai besoin|il me faut|envoyez|envoie-moi|confirmez|dites-moi|répondez)\b")
_LETTRE_CREUSE = re.compile(r"(?i)actuellement étudiante?|je me permets|votre (?:entreprise|société|groupe) "
                            r"(?:leader|est (?:un |le )?leader)")


def controler(contenu: str, format: str = None, contexte=None, chemin=None, premium: bool = False) -> Porte:
    """Juge un texte à preuves ; rend la Porte avec .refus (ligne, message) et .avis."""
    porte = Porte(contenu, format, contexte, chemin, premium)
    porte.juger()
    return porte


def main(argv) -> int:
    p = argparse.ArgumentParser(prog="equipe.py controle", description=__doc__)
    p.add_argument("fichier", help="le texte à preuves (« - » : entrée standard)")
    p.add_argument("--format", choices=FORMATS, help="si l'en-tête du texte ne le dit pas")
    p.add_argument("--contexte", help="le post commenté, le message d'avant ou l'offre")
    p.add_argument("--premium", action="store_true", help="note LinkedIn d'un compte Premium (300 caractères)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    porte = controler(commun.lire(a.fichier), a.format, a.contexte,
                      None if a.fichier == "-" else a.fichier, a.premium)
    n = len(porte.sources_valides)
    s = "s" if n > 1 else ""
    ok = f"{porte.format}, {len(porte.corps)} caractères, {n} preuve{s} vérifiée{s}"
    return commun.verdict([m for _, m in porte.refus], porte.avis, ok=ok, en_json=a.json,
                          format=porte.format, preuves=n)
