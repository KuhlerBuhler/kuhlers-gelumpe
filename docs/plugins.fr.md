# Plugins pour l’Electribe

Version française | [English version](plugins.en.md) | [Deutsche Version](plugins.md)

Un plugin ajoute une fonction à l’Electribe : un chenillard, un jeu à l’écran ou une page de menu. Tu l’écris dans un sous-ensemble de
JavaScript, tu le mets sur l’appareil avec la carte SD ou par USB, et il tourne tout seul dès l’allumage. Si un plugin fait une erreur,
l’Electribe l’arrête, affiche un message dans le menu BLECH et continue de fonctionner.

## Ton premier plugin

1. Dans l’app, ouvre **Plugins** à gauche puis **Éditeur**, crée un **Nouveau plugin**, donne-lui un nom et choisis l’app dans TOOLS.
2. Remplace le texte de l’éditeur par celui-ci :

```js
korg.app("Hello", "TOOLS");
let count = 0;

function draw() {
  korg.display.clear();
  korg.display.text("Hello!", 4, 8);
  korg.display.textNumber("Pads: ", count, 4, 24);
}

korg.onEvent("open", draw);
korg.onEvent("pad", (index, down) => {
  if (down) { count += 1; draw(); }
});
```

3. Appuie sur **Aperçu**. L’Electribe dessinée montre le texte, et chaque clic sur un pad en compte un de plus.
4. Appuie sur **Essai** dans l’aperçu. Il exécute le plugin une fois et nomme les lignes qui n’ont pas tourné.
5. Branche l’Electribe en USB et appuie sur **Vers l'appareil**. Si la carte SD est dans l’ordinateur, le plugin s’écrit dessus.
6. Sur l’appareil, appuie sur MENU, va dans BLECH puis PLUGINS, ouvre le plugin avec MENU et active-le avec la grande molette à la page
   ACTIVE. « Hello » se trouve alors dans le menu BLECH sous TOOLS. MENU l’ouvre, EXIT le ferme.

Ce qui se passe dans le texte :

- `korg.app` en haut fait du plugin une app : un plugin avec son propre écran.
- `korg.onEvent` dit quand quelque chose se passe : `open` à l’ouverture, `pad` quand un pad est frappé ou relâché.
- `korg.display` dessine. Le point 0, 0 est en haut à gauche, l’écran a 128 sur 64 points.

## La suite, en anglais

La référence existe en anglais et en allemand. Le code est le même dans toutes les langues.

- [Recettes courtes](plugins.en.md#recipes) : LED, touche, écran et pattern
- [Langage et structure](plugins/language.en.md)
- [Événements](plugins/events.en.md)
- [Apps et écran](plugins/display.en.md)
- [Le menu BLECH](plugins/blech-menu.en.md)
- [Toutes les pages](plugins.en.md#all-pages)
