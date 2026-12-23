# liora-mcp-setup

Connecte les outils de la passerelle IA de Liora à Claude Code, sans taper une seule commande.

Aujourd'hui, un seul outil de données : **`liora-db`**, l'entrepôt de données de Nexus en lecture seule (inscriptions, cohortes, modules, progression, feedbacks).

Le repo installe aussi les **skills officiels** de Liora : voir [Installer les skills](#installer-les-skills).

## Avant de commencer

### Une fois pour toute l'équipe (référent ou admin de la passerelle)

1. **Page interne « Liora MCP ».** Créer une page interne (Notion ou Drive, non publique) qui donne deux valeurs : l'adresse de la passerelle et le nom du serveur MCP sur la passerelle. Le setup les demande au premier lancement. Ce repo étant public, il ne les contient pas.
2. **Un compte par personne.** L'admin crée dans l'interface de la passerelle (`/ui`) un compte avec identifiant et mot de passe pour chaque personne.
3. **Droits sur la passerelle.** Les droits d'une clé sont l'intersection de la clé **et** de l'équipe. L'équipe de chaque utilisateur doit donc autoriser le serveur MCP et ses outils.
4. **Clés personnelles autorisées.** La création de clés personnelles ne doit pas être réservée aux admins (réglage `key_generation_settings` de la passerelle).

Le détail côté passerelle est dans le README du dépôt interne de la passerelle, section « Onboarding MCP de l'équipe ».

### Pour chaque personne

- un ordinateur sous macOS, Windows ou Linux (avec affichage) ;
- Claude Code installé et connecté ;
- un compte sur la passerelle IA de Liora, rattaché à une équipe qui a les droits ci-dessus ;
- l'accès à la page interne « Liora MCP ».

## Installer (5 minutes, une seule fois)

1. Ouvre ce dossier dans Claude Code.
2. Écris : **« installe LiteLLM et le MCP »**.
3. Suis les fenêtres qui s'ouvrent :
   - au premier lancement, deux valeurs à recopier depuis la page interne « Liora MCP » (adresse de la passerelle et nom du serveur) ;
   - une page de la passerelle s'ouvre : crée ta clé (voir ci-dessous), puis colle-la **dans la fenêtre**, jamais dans le chat.
4. Ouvre une nouvelle session Claude Code. Les outils `liora-db` y sont chargés.

Si `/mcp` te propose « Re-authenticate », ignore-le : ce n'est pas nécessaire.

## Créer la clé

Si tu as déjà une clé qui donne accès au serveur MCP, colle-la simplement : pas besoin d'en créer une nouvelle.

Sinon, dans la page **Virtual Keys** de la passerelle, clique sur **+ Create New Key** :

| Champ | Valeur |
|---|---|
| Owned By | You |
| Team | ton équipe sur la passerelle |
| Key Name | `claude-code-liora-db` |
| Models | rien |
| Optional Settings → MCP Servers | uniquement le serveur indiqué sur la page « Liora MCP » |

Clique sur **Create Key**, puis copie la clé affichée : elle n'apparaît qu'une seule fois.

## Installer les skills

Cette partie est indépendante de `liora-db` : tu peux installer l'un sans l'autre.

1. Ouvre ce dossier dans Claude Code et écris : **« installe les skills Liora »**.
2. Au premier lancement, recopie les valeurs demandées depuis la page interne « Liora MCP ».
3. Crée une clé avec les réglages ci-dessous, puis colle-la **dans la fenêtre**.
4. Ouvre une nouvelle session Claude Code et tape `/` : les skills sont dans la liste.

| Champ | Valeur |
|---|---|
| Owned By | You |
| Team | une équipe qui a accès aux skills |
| Key Name | `claude-code-liora-skills` |
| Models | rien |
| Optional Settings → MCP Servers | uniquement le serveur des skills indiqué sur la page « Liora MCP » |

**Mettre à jour :** écris « mets à jour les skills Liora ». La clé enregistrée est réutilisée.

Ce que fait le script :

- il copie chaque skill en entier dans `~/.claude/skills/`, scripts compris, après avoir contrôlé l'empreinte de chaque fichier ;
- si un fichier manque, il n'installe rien et garde la version en place ;
- il ne remplace jamais un skill que tu as installé autrement ;
- si tu as modifié un skill, il sauvegarde ta version dans `~/.config/liora-mcp/backups/` avant la mise à jour.

## Si ça ne marche pas

| Message | Ce qu'il faut faire |
|---|---|
| « La passerelle ne répond pas » | Vérifie ta connexion (et le VPN si besoin), puis relance. |
| « La passerelle a refusé la clé » | La clé est mal copiée ou désactivée. Crée-en une nouvelle et relance. |
| « La clé n'ouvre aucun outil » | Tes droits viennent de la clé **et** de ton équipe. Envoie à l'admin de la passerelle le message que le setup affiche. |
| « La clé n'ouvre pas les skills » | La clé ou ton équipe n'a pas accès au serveur des skills. Demande à l'admin de la passerelle. |
| « un dossier existe déjà » | Tu as déjà ce skill, installé autrement. Déplace ce dossier hors de `~/.claude/skills/`, puis relance. |
| « claude introuvable » | Installe Claude Code, puis relance. |

Pour vérifier une installation sans rien changer, demande à Claude : « vérifie mon installation du MCP ».

## Règles d'usage

- `liora-db` contient des données d'apprenants. On n'en sort que des **chiffres agrégés**, jamais de nom, d'email ni d'entreprise.
- Ne colle jamais ta clé dans le chat ou dans un fichier du repo. Si c'est arrivé, révoque-la dans la passerelle et crée-en une autre.

## Comment ça marche

- `scripts/setup.py` fait tout le travail, lancé avec `uv` (Claude l'installe s'il manque ; uv apporte son propre Python). Il pose les questions dans des fenêtres, vérifie que la clé ouvre bien des outils, puis ajoute le serveur à Claude Code en portée « user », donc disponible dans tous tes dossiers.
- `scripts/install_skills.py` installe les skills avec les mêmes fenêtres. Il ajoute aussi le serveur `liora-skills` à Claude Code, qui garde la clé pour les mises à jour.
- La clé va directement de la fenêtre de saisie à la config de Claude Code (`~/.claude.json`). Ni le script, ni Claude, ni ce repo ne l'affichent.
- Les valeurs internes (adresse, nom du serveur) sont stockées sur ton poste dans `~/.config/liora-mcp/config.json`. Ce repo étant public, il n'en contient aucune.

## Évolutions

- **Pas de `lite login` ni de SSO.** Le login par la CLI LiteLLM (`lite login`) ne se termine que par le SSO, et la version gratuite de LiteLLM limite le SSO à 5 utilisateurs. Le setup reste donc sur une clé créée dans l'interface avec identifiant et mot de passe : ce chemin est gratuit et suffit.
- **Plusieurs serveurs.** Le fichier de config accepte une liste de serveurs. `setup.py` configure le premier serveur de données, `install_skills.py` celui qui s'appelle `liora-skills`.

### Message pour l'admin de la passerelle

> Bonjour, pour connecter l'équipe pédagogique au MCP de la passerelle avec liora-mcp-setup, peux-tu : (1) créer un compte (identifiant et mot de passe) dans `/ui` pour chaque personne, (2) rattacher ces comptes à une équipe qui autorise le serveur MCP et ses outils, (3) laisser la création de clés personnelles ouverte aux utilisateurs, et (4) remplir la page interne « Liora MCP » (adresse de la passerelle et nom du serveur) ? Merci !
