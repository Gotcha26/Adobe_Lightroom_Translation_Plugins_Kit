# Guide Traducteur : Contributeur simple

Vous souhaitez traduire un plugin Lightroom dans votre langue ? Ce guide est fait pour vous. **Aucune compétence technique requise**, juste la maîtrise de votre langue cible.

---

## 📋 Situation type

Le développeur vous a envoyé un fichier `TranslatedStrings_fr.txt` (ou votre langue) à traduire. Le fichier existe déjà, il contient des clés en anglais que vous devez traduire.

---

## 🖥️ Méthode recommandée : l'éditeur de l'interface graphique

L'interface graphique du toolkit s'ouvre dans votre navigateur et affiche chaque traduction à côté de son texte de référence : plus de clés à ne pas toucher, plus de risque de casser le fichier.

1. Lancez l'interface : double-clic sur `LocalizationToolKit-GUI.cmd` (Windows) ou `LocalizationToolKit-GUI.command` (macOS), ou `python LocalizationToolKit.py gui`.
2. Ouvrez le dossier du plugin (bouton **Changer** si besoin).
3. Dans la tuile **Traduire**, cliquez sur la pastille de votre langue (par exemple `fr`).
4. Filtrez sur **À faire** : seules les lignes à traduire apparaissent. Cliquez une traduction et saisissez-la directement dans sa ligne ; **Entrée** valide et passe à la suivante, **Maj + Entrée** ajoute un saut de ligne. Une ligne marquée **Référence modifiée** a vu son texte de référence changer depuis votre traduction : elle a repris le nouveau texte de référence et est à retraduire.
5. Les éléments à conserver (`%s`, `%d`, `\n`…) sont listés sous le champ ; un avertissement apparaît s'il en manque.
6. Cliquez sur **Enregistrer**. Une sauvegarde du fichier est créée automatiquement, et **Annuler les modifications** défait votre dernier enregistrement.

Vous n'avez rien d'autre à installer. Si l'interface n'est pas disponible, passez à la méthode de secours ci-dessous.

---

## 🆘 En secours : avec un éditeur de texte

Les sections suivantes, jusqu'à la checklist, décrivent la méthode manuelle : à utiliser seulement si vous ne pouvez pas lancer l'interface graphique.

### Un éditeur de texte simple

| Éditeur | Plateforme | Recommandation |
|---------|------------|----------------|
| [VS Code](https://code.visualstudio.com/) | Windows, Mac, Linux | Recommandé (gratuit) |
| [Notepad++](https://notepad-plus-plus.org/) | Windows | Très bien |
| [Sublime Text](https://www.sublimetext.com/) | Windows, Mac, Linux | Très bien |

**À éviter absolument :**
- Microsoft Word
- Google Docs
- LibreOffice Writer

Ces logiciels ajoutent du formatage caché qui corrompt le fichier.

### Vérifications importantes

- **Encodage UTF-8** : Pour les accents et caractères spéciaux
- **Pas de formatage** : Texte brut uniquement

---

## 🎯 Comprendre le format

Chaque ligne du fichier ressemble à ceci :

```
"$$$/MonPlugin/Menu/File=File"
```

**Anatomie :**
```
"$$$/MonPlugin/Menu/File=File"
 └─────────CLÉ─────────┘ └VALEUR┘
        NE PAS TOUCHER    À TRADUIRE
```

**Règle d'or** : Traduisez **uniquement** ce qui est après le `=`

---

## 📝 Le processus de traduction

### Étape 1 : Ouvrir le fichier

1. Ouvrez votre éditeur de texte
2. Ouvrez le fichier `TranslatedStrings_fr.txt`
3. Vérifiez l'encodage (UTF-8) en bas de la fenêtre

### Étape 2 : Traduire ligne par ligne

**Avant :**
```
"$$$/MonPlugin/Menu/File=File"
"$$$/MonPlugin/Menu/Edit=Edit"
"$$$/MonPlugin/Menu/View=View"
"$$$/MonPlugin/Dialog/OK=OK"
"$$$/MonPlugin/Dialog/Cancel=Cancel"
```

**Après (français) :**
```
"$$$/MonPlugin/Menu/File=Fichier"
"$$$/MonPlugin/Menu/Edit=Édition"
"$$$/MonPlugin/Menu/View=Affichage"
"$$$/MonPlugin/Dialog/OK=Valider"
"$$$/MonPlugin/Dialog/Cancel=Annuler"
```

### Étape 3 : Gérer les placeholders

Certaines chaînes contiennent des **codes spéciaux** à ne **jamais traduire** :

| Code | Signification | Exemple |
|------|---------------|---------|
| `%s` | Texte variable | `"Uploaded %s"` → `"Téléversé %s"` |
| `%d` | Nombre | `"Found %d photos"` → `"Trouvé %d photos"` |
| `\n` | Retour à la ligne | Garder tel quel |
| `\t` | Tabulation | Garder tel quel |

**Exemple :**
```
AVANT  : "$$$/Plugin/Status/Count=%d items selected"
APRÈS  : "$$$/Plugin/Status/Count=%d éléments sélectionnés"
                                   ↑
                            Garder le %d !
```

### Étape 4 : Sauvegarder et vérifier

1. Sauvegardez le fichier (Ctrl+S)
2. Vérifiez que l'encodage est toujours UTF-8
3. Relisez quelques lignes pour vérifier la cohérence

---

## ✅ Checklist avant envoi

- [ ] Toutes les lignes sont traduites
- [ ] Les clés (avant le `=`) n'ont pas été modifiées
- [ ] Les placeholders (`%s`, `%d`, `\n`) sont intacts
- [ ] L'encodage est UTF-8
- [ ] Pas de lignes supprimées

---

## 💡 Conseils pratiques

### Soyez cohérent

Utilisez toujours le même mot pour le même concept :

```
GLOSSAIRE PERSONNEL
───────────────────────────────────
File        → Fichier
Edit        → Édition
View        → Affichage
Settings    → Paramètres
OK          → Valider
Cancel      → Annuler
Save        → Enregistrer
Delete      → Supprimer
Export      → Exporter
Import      → Importer
```

### Pensez à l'interface

Le texte traduit apparaîtra dans des menus, boutons, dialogues. Vérifiez que :
- Le texte n'est pas trop long
- Le sens est clair dans le contexte d'un logiciel photo

### Outils utiles

| Outil | Usage |
|-------|-------|
| [DeepL](https://www.deepl.com/) | Traduction de référence (meilleure qualité) |
| [Reverso Context](https://context.reverso.net/) | Voir les termes en contexte |
| [Google Translate](https://translate.google.com/) | Traduction rapide |

---

## 📤 Renvoyer le fichier

Une fois terminé, renvoyez le fichier au développeur par :
- Email
- Pull Request GitHub (si vous savez faire)
- Tout autre moyen convenu

**Email type :**
```
Objet : Traduction MonPlugin - Français terminée

Bonjour,

Vous trouverez ci-joint le fichier TranslatedStrings_fr.txt
que j'ai traduit entièrement.

- Toutes les clés sont traduites
- Encodage UTF-8 vérifié
- Placeholders préservés

Cordialement,
[Votre nom]
```

---

## ❓ Questions fréquentes

### Dois-je tout traduire d'un coup ?

**Non.** Lightroom affiche l'anglais par défaut pour les clés non traduites. Vous pouvez traduire progressivement et renvoyer des versions partielles.

### Comment tester mes traductions ?

1. Placez le fichier traduit dans le dossier du plugin
2. Changez la langue de votre système
3. Vérifiez que le module est **activé** (Gestionnaire de modules externes)
4. Quittez Lightroom complètement puis rouvrez-le (« Charger de nouveau le module ext. » ne suffit pas)
5. Vérifiez l'affichage

### Je ne comprends pas le contexte d'une chaîne

Demandez au développeur ! Il peut vous fournir des captures d'écran ou des explications sur où et comment la chaîne apparaît.

---

## 🔗 Ressources

- [Guide contributeur débrouillard](02_Contributeur_debrouillard.md) — Si le fichier n'existe pas encore
- [Guide contributeur professionnel](03_Contributeur_pro.md) — Outils et workflows avancés

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *01_Contributeur_simple.md* | **Version** | 1.0 |
| **Type** | Guide traducteurs - Simple | **Langue** | FR - *[EN](../../en/trad/01_Contributeur_simple.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-02 |
| **Licence** | [MIT](../../../LICENSE) | | |
