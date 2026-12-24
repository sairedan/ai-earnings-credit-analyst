# Analyste IA des résultats et du crédit, validé par le marché

**En une phrase :** un agent lit les publications officielles d'une entreprise à la SEC (communiqué de résultats, 10-Q/10-K, données XBRL), rédige une note d'analyste d'une page dont chaque chiffre est cité et vérifié contre XBRL, puis une étude d'événement hors échantillon mesure si les signaux qu'il extrait (révision de guidance, ton du management, dégradation du crédit) expliquent la réaction du cours, au-delà de la simple surprise de BPA.

## Le site
[sairedan.github.io/ai-earnings-credit-analyst](https://sairedan.github.io/ai-earnings-credit-analyst/) : environ 2 000 entreprises, mis à jour les jours de bourse. Il fonctionne sans aucune API payante : chiffres XBRL, ratios de crédit, ton mesuré par dictionnaire et prévisions lues par des règles. Une prévision donnée seulement dans un tableau n'est pas lue.

## Ce que fait l'outil
1. **Collecte** (SEC EDGAR, gratuit) : 8-K item 2.02 (communiqué = pièce 99), 10-Q/10-K du trimestre (section « Liquidity and Capital Resources »), données XBRL « companyfacts », avec l'heure exacte de dépôt.
2. **Extraction par Claude** (chemin optionnel, essayé sur 10 communiqués ; le site utilise les règles et le dictionnaire) dans un schéma JSON figé : chiffres, guidance (relevée / abaissée / maintenue par rapport au communiqué précédent), ton, signaux de crédit, alertes. **Chaque élément porte sa phrase source mot pour mot.** Le nom et le ticker sont masqués avant l'envoi.
3. **Vérification automatique** : la citation doit se trouver dans le document, et chaque chiffre GAAP doit concorder avec XBRL (0,5 %, BPA ± 0,01 $). Ce qui échoue est rejeté et listé, jamais présenté comme un fait.
4. **Crédit** depuis XBRL uniquement : dette, dette nette, EBITDA 12 mois, levier, couverture des intérêts, dette à moins d'un an, variations sur un an, alertes.
5. **Note d'une page** (HTML imprimable en PDF, sources cliquables) et **application Streamlit** (ticker → note).
6. **Preuve** : étude d'événement sur 1 500 à 5 000 publications, rendement anormal J0–J+1 et J+2–J+20, net du marché et du secteur.

## Pourquoi le test est crédible
- **Aucune fuite** : J0 vient de l'horodatage EDGAR ; les ratios de crédit n'utilisent que des données XBRL déposées avant le jour de la publication ; la SUE n'utilise que les trimestres passés.
- **Hors échantillon** : régression ré-estimée chaque année sur les seuls événements dont la fenêtre de rendement était close.
- **Inférence robuste** : un IC et un rendement long-short par trimestre, t-stats de Newey-West, p-value par permutation, test de Clark-West (le texte ajoute-t-il à la SUE ?), régression avec erreurs-types doublement clusterisées (date et entreprise).
- **Coûts** : long-short net de 10 pb par jambe ; seule la fenêtre J+2–J+20 est négociable.
- **Mémoire du LLM** : le résultat principal du LLM se mesure sur les publications postérieures à sa date de fin d'entraînement (`test --after`).
- **Prompt figé** : son empreinte est enregistrée avec chaque extraction.
- **26 tests automatiques** : le pipeline retrouve un effet planté dans des données synthétiques, ne trouve rien dans un monde nul, n'apprend jamais sur le futur et rejette les citations et chiffres inventés.

## Résultats (dictionnaire + crédit, sans LLM)
56 153 communiqués de 1 530 entreprises américaines, 2015 à décembre 2026 : tous les membres du S&P 500 depuis 2015 (y compris 257 sortis de l'indice depuis) et 956 moyennes capitalisations (2 à 12 Md$). Rendements nets de l'ETF sectoriel, test hors échantillon réentraîné chaque année.
- **Le texte compte au-delà de la surprise**, encore plus chez les moyennes capitalisations : IC de la réaction J0–J+1 de 0,10 (S&P 500) et 0,13 (moyennes capitalisations), Clark-West p < 0,001 dans les deux cas.
- **La dérive post-résultats a disparu** : de J+2 à J+20, aucun long-short n'est rentable après coûts (+18 pb par trimestre, t = 0,8, dans le S&P 500 ; −36 pb chez les moyennes capitalisations).
- **La note du bot sur 10** trie bien les publications hors échantillon : notes 8 à 10, +1,31 % en moyenne sur deux jours (59 % de hausses) ; notes 0 à 2, −1,25 % (45 % de hausses). L'effet est plus faible dans le S&P 500 (+0,63 % et −1,22 %) que dans les moyennes capitalisations (+1,84 % et −1,35 %, avec un biais de survie).
- **Correction du 24/12/2026** : 3 870 dépôts en double pour un même trimestre ont été retirés (par exemple les livraisons de Tesla, publiées trois semaines avant ses résultats, portaient déjà la surprise de bénéfice). Avant ce retrait, les notes 0 à 2 donnaient −1,26 % et les notes 8 à 10 +1,31 % : l'effet mesuré ne venait pas de cette erreur.
- Limites : pas de cours Yahoo pour beaucoup d'entreprises disparues, et liste actuelle des moyennes capitalisations (biais de survie).

## Contrôle de l'extraction IA (10 communiqués d'oct.–nov. 2026)
Pour que le projet ne coûte rien, l'extraction a été faite par Claude (Opus 5.5) dans une session de chat, avec le même schéma et le même prompt figés, puis passée dans le même code de vérification et de note. Le chemin API (`extract.py`) reste identique.
- 82 éléments extraits, **0 citation introuvable** dans le dépôt SEC.
- **23 chiffres sur 25** vérifiables concordent avec XBRL.
- Les 2 écarts (GE) sont de vraies détections : le communiqué donne le résultat et le BPA des activités poursuivies (2,8 Md$, 2,32 $), XBRL le total (2,29 Md$, 2,20 $). La note les affiche en rouge.
Notes et fichier d'audit dans [`docs/in_session/`](docs/in_session/) ; remplir la colonne `human_ok` donne le taux d'erreur vérifié à la main. Le panel complet avec LLM (3 800 communiqués) demande des crédits API payants et n'a pas été lancé.

## Lancer
Voir les commandes dans [README.md](README.md#run-it). Variable obligatoire : `EA_SEC_USER_AGENT="Prénom Nom email"`.

## Limites
Biais de survie partiellement corrigé (CIK des sociétés sorties acceptés, mais prix Yahoo souvent absents pour elles) ; BPA du T4 dérivé et approximatif ; pas de consensus d'analystes gratuit, donc surprise mesurée par la SUE. Outil de recherche, pas un conseil en investissement.
