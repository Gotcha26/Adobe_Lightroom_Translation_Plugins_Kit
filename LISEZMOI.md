[Read the EN version 🇬🇧](README.md)

# Adobe Lightroom Translation Plugins Kit

Rendez votre plugin **Adobe Lightroom Classic** multilingue **en quelques clics, depuis une page web locale**. Pas de ligne de commande à apprendre, pas de fichiers `.po` ni de compilation : le kit extrait vos textes, met en place les clés `LOC()` et tient les traductions à jour, en restant 100 % conforme au SDK Adobe.

Vous êtes traducteur ? Il vous offre aussi un éditeur simple pour traduire un plugin sans toucher au code.

![Tableau de bord de l'interface graphique : quatre tuiles numérotées](doc/img/gui-dashboard.png)

*Le tableau de bord : quatre étapes numérotées, dans l'ordre du travail.*

---

## Démarrer en 30 secondes

**Prérequis** : Python 3.10 ou plus récent. Rien d'autre à installer.

1. [Téléchargez le kit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/archive/refs/heads/main.zip) (ou `git clone`) et dézippez-le.
2. **Double-cliquez** sur le lanceur de votre système :

| Système | Lanceur |
| :---: | --- |
| Windows | `LocalizationToolKit-GUI.cmd` |
| macOS | `LocalizationToolKit-GUI.command` |
| Linux | `python3 LocalizationToolKit.py gui` |

3. Une page s'ouvre dans votre navigateur. Choisissez le dossier de votre plugin, puis suivez les tuiles.

> La page n'est servie que sur `127.0.0.1` (votre ordinateur, jamais le réseau) et protégée par une clé propre à chaque session. Rien ne quitte votre machine.

---

## Le parcours : quatre tuiles, dans l'ordre

```mermaid
flowchart LR
    A["1. Préparer<br/>(une fois)"] --> B["2. Trier<br/>(si besoin)"]
    B --> C["3. Mettre à jour<br/>(à chaque évolution)"]
    C --> D["4. Traduire"]
    D -. "le code change" .-> C
```

| Étape | Ce qu'elle fait |
| :---: | --- |
| **1. Préparer** | Analyse votre code, extrait les textes reconnus sans aide et met en place les appels `LOC()` **en conservant** vos chaînes d'origine. Le plugin reste 100 % fonctionnel, sans compilation. |
| **2. Trier** | Pour les cas incertains (texte affiché à l'écran ou simple valeur technique ?), un tableau vous demande de trancher. Une décision humaine reste nécessaire, et elle est mémorisée. |
| **3. Mettre à jour** | Fait entrer dans le plugin les textes triés « à traduire » et resynchronise les fichiers de langue avec le code. Si rien n'a changé, rien à faire. |
| **4. Traduire** | Ouvre l'éditeur de traduction d'une langue installée (ou en ajoute une). |

Une tuile qui attend l'étape précédente est grisée et dit laquelle : vous ne pouvez pas vous perdre.

### Zéro surprise

- **Confirmation avant d'écrire** : chaque action commence par une analyse (ce qui va changer, où ira la sauvegarde) et ne s'exécute que lorsque vous cliquez sur **Appliquer**.
- **Sauvegarde automatique** avant toute modification, et **annulation** en un clic.
- **Avancement lisible** : des étapes en clair, pas un flot de texte.
- Une zone **Outils avancés** regroupe restauration, nettoyage, comparaisons et configuration.

### L'éditeur de traduction

Une fiche par clé, avec la référence et la traduction côte à côte.

![L'éditeur de traduction : filtres, avancement, référence et traduction côte à côte](doc/img/gui-editor.png)

*L'éditeur de traduction, ici sur un plugin réel à 100 % traduit.*

- Un clic sur la traduction la modifie sur place ; un clic sur l'origine (`fichier.lua:ligne`) affiche le code Lua concerné.
- Filtres **À faire / À relire / Modifiées / Tout** et barre d'avancement.
- Contrôle des éléments à conserver (`%s`, `\n`…), enregistrement avec sauvegarde automatique, annulation.

---

## Pour qui ?

**Développeurs de plugins Lightroom** : vous codez avec du texte en dur, le kit s'occupe du reste.
- Extraction automatique des chaînes et génération des clés selon les conventions du SDK Adobe.
- Synchronisation des fichiers de langue à chaque mise à jour du code.
- Sauvegardes automatiques pour revenir en arrière.

> *« Je code en anglais, je lance le kit, et hop : mon plugin est prêt à recevoir des traductions en français, allemand, espagnol… »*

**Traducteurs et contributeurs** : pas besoin d'être développeur.
- Fichiers de traduction au format texte simple, éditeur intégré.
- Instructions claires pour chaque niveau d'implication.
- Possibilité de tester immédiatement vos traductions.

> *« J'ai reçu un fichier, j'ai traduit les lignes, j'ai renvoyé. Simple. »*

## Ce que le kit ne fait pas

- **Il ne traduit pas à votre place** : la traduction reste humaine (le contexte compte), même si l'éditeur permet un aller-retour avec une IA.
- **Il ne remplace pas la langue d'origine** : le SDK Adobe exige qu'une chaîne par défaut reste dans les fichiers `.lua`.
- **Il ne répare pas la plomberie**, et ne rend pas riche non plus.

---

## Le défi

Internationaliser un plugin Lightroom, c'est fastidieux : des dizaines (voire des centaines) de chaînes à extraire, des clés à créer et à maintenir, des fichiers de traduction à resynchroniser à chaque modification, un format SDK peu intuitif. Résultat : beaucoup de plugins restent monolingues, faute de temps ou d'outils adaptés.

## Sous le capot : trois outils, un seul lanceur

L'interface graphique pilote trois outils, utilisables aussi seuls ou depuis le terminal.

| Outil | Rôle |
| --- | --- |
| ***Extractor*** | Scanne votre code Lua et extrait les textes |
| ***Applicator*** | Remplace les textes par des appels `LOC()` |
| ***Translator*** | Synchronise tous les fichiers de langue |

```
     Votre code Lua                          Plugin multilingue
    (texte en dur)                          (prêt à traduire)
          │                                        ▲
          └──────────►   LocalizationToolKit   ────┘
```

### Préférez le terminal ?

Le menu du terminal et la ligne de commande font exactement le même travail que l'interface graphique :

```bash
python LocalizationToolKit.py        # menu interactif (l'entrée 8 lance l'interface graphique)
python LocalizationToolKit.py gui    # interface graphique, [--no-browser] pour ne pas ouvrir la page
```

Le port de l'interface se règle avec la variable d'environnement `TOOLKIT_GUI_PORT` (un port libre est choisi par défaut).

---

## Pour aller plus loin

[Présentation du kit, vue globale](doc/fr/Lisez-moi.md)

| Vous êtes... | Commencez par... |
| --- | --- |
| Développeur d'un plugin LrC | [Guide Installation](doc/fr/dev/01_Dev_Installation.md) |
| Développeur en maintenance | [Guide Maintenance](doc/fr/dev/02_Dev_Maintenance.md) |
| Développeur avancé | [Workflows avancés](doc/fr/dev/03_Dev_Avance.md) |
| Traducteur débutant | [Contributeur simple](doc/fr/trad/01_Contributeur_simple.md) |
| Traducteur autonome | [Contributeur débrouillard](doc/fr/trad/02_Contributeur_debrouillard.md) |
| Traducteur professionnel | [Contributeur pro](doc/fr/trad/03_Contributeur_pro.md) |

Documentation technique de chaque outil :
[Extractor](tools/extractor/__doc__/fr/Lisez-moi.md) · [Applicator](tools/applicator/__doc__/fr/Lisez-moi.md) · [Translator](tools/translator/__doc__/fr/Translator_fr.md) · [Toolbox](tools/toolbox/__doc__/fr/Lisez-moi.md)

---

## FAQ

**Dois-je savoir programmer pour utiliser l'interface graphique ?**
Non. Vous choisissez un dossier, vous lisez ce qui va changer, vous cliquez sur **Appliquer**.

**Mon code est-il en sécurité ?**
Une sauvegarde est faite avant toute modification, et chaque action peut être annulée. Rien n'est écrit sans votre confirmation.

**Faut-il installer des dépendances ?**
Non : Python 3.10+ et sa bibliothèque standard suffisent.

**Ça marche sans l'interface graphique ?**
Oui : le menu du terminal et la ligne de commande restent disponibles et font le même travail.

**Quel format de fichiers de langue ?**
Les `TranslatedStrings_xx.txt` du SDK Adobe, en texte simple. Aucun `.pot`, `.mo` ou `.po`.

---

## Contribuer

- **Au kit** : signalez un bug ou proposez une amélioration via [GitHub Issues](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/issues). Les pull requests sont les bienvenues (voir [CONTRIBUTING.md](CONTRIBUTING.md)).
- **Aux traductions d'un plugin** : consultez sa documentation, forkez, traduisez, proposez une PR, ou envoyez simplement votre fichier traduit au développeur.

## Crédits

Ce projet est né d'un besoin personnel : rendre mon propre plugin Lightroom multilingue sans y passer des heures. Grâce à l'assistance de **Claude (Anthropic)**, il est devenu un outil que j'espère utile à toute la communauté. Les retours, suggestions et contributions sont chaleureusement encouragés !

*Fait en France 🇫🇷 avec amour et le soleil du sud de la Drôme provençale, entre Mistral et lavandes.*

## Licence

[MIT](LICENSE)

---

##### Liens rapides :
| Ressource | Lien |
|---|---|
| Projet | https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit |
| Signaler un problème | https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/issues |
| Auteur | Gotcha (Julien Moreau) — https://julien-moreau.fr |
