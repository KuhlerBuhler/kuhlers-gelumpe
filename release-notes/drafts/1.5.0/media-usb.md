BLECHTRIBE 1.5.0 und die App 1.5.0.

**Neu**
- Startbild und Ladeanimation über USB auf die Karte
  - Was: Ist die Electribe per USB verbunden, schreibt die App das Startbild (`splash.bmp`) und die Ladeanimation (`loading.blla`) direkt in `KORG/blechtribe/Media/` auf ihrer Karte, ohne Kartenleser. Der Knopf „Per USB auf die Electribe“ steht neben „Auf die Karte schreiben“ auf den Seiten Startbild und Ladeanimation. Fehlt der Ordner Media, legt die Electribe ihn an.
  - Gut zu wissen: nur im Emulator geprüft, noch ohne Gerätetest. Die blaue nimmt das Startbild auch über USB, eine Ladeanimation spielt sie nicht, dort gibt es den Knopf nur fürs Startbild.

## English

**New**
- Start image and loading animation onto the card over USB
  - What: With the Electribe connected over USB, the app writes the start image (`splash.bmp`) and the loading animation (`loading.blla`) straight into `KORG/blechtribe/Media/` on its card, without a card reader. The button "Send to the Electribe over USB" sits next to "Write to card" on the start image and loading animation pages. If the Media folder is missing, the Electribe makes it.
  - Good to know: checked in the emulator only, no device test yet. The blue takes the start image over USB as well; it plays no loading animation, so there the button is only offered for the start image.
