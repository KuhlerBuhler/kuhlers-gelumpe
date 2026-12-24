BLECH 1.6.0 et l’application 1.6.0.

Brouillon : la validation sur appareil et le choix définitif du tampon restent ouverts. Les longs enregistrements ne sont pas encore validés.

**Nouveautés**
- Enregistrement natif sur SD pour les deux firmwares du sampler et le synthé bleu : SHIFT+REC, source RECORD, puis PLAY lance le pattern et l’enregistrement et STOP arrête les deux. Sur le synthé, la molette choisit entre Resampling et RECORD sur la page « Sampling Source ».
- Le mix master après MFX et le soft clipper existant, avec AUDIO IN/THRU, est enregistré en WAV stéréo sur le sampler ou mono sur le synthé, à 48 kHz et 16 bits dans `Recordings/REC0001.WAV`. Le métronome reste audible mais n’est pas enregistré.
- Les noms progressent sans écraser les fichiers existants. Un nouveau fichier commence juste avant 4 Gio. Le nom et la durée affichés concernent le fichier courant.
- Les sauvegardes intermédiaires synchronisent l’audio et la taille du fichier avant de mettre à jour les longueurs WAV. Carte pleine, retrait de carte et rupture de capture donnent une erreur visible ; les ruptures conservent un repère cue nommé.
- PLAY WAV dans le menu BLECH (rouge, aussi avec Hacktribe) lit un WAV du dossier `Recordings` à côté du pattern, avec le temps écoulé, le temps restant et son propre niveau. Il faut du 48 kHz et 16 bits, mono ou stéréo. Un enregistrement lancé en même temps le contient aussi.
- Les données des plugins et les réglages attendent pendant l’enregistrement. SAMPLING, RESAMPLING et les applications de capture telles que Spettro restent indisponibles jusqu’à la fermeture du fichier.

L’intégration de Sample Swap, la validation sur appareil et le rapport du testeur bleu restent ouverts.
