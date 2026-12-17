# homelab

[English](README.md) · **Français**

Un portable recyclé devenu un petit serveur maison allumé en permanence. Il héberge mon application web personnelle, un serveur de messagerie Matrix avec un pont vers une messagerie, et une caméra à détection de mouvement. Chacun de ces services tourne dans Docker avec des limites de ressources strictes et n'est accessible **que via Tailscale**, sans redirection de port sur la box. La machine fait aussi tourner [job-search-portal](https://github.com/idrissrb/job-search-portal), un portail d'offres d'emploi public dont le code est dans son propre dépôt ; c'est le seul service volontairement publié sur Internet, par Tailscale Funnel (voir [État mesuré](#état-mesuré)).

Ce dépôt est une vitrine publique. Il contient la configuration nettoyée de la caméra et des réglages de fiabilité de la machine. Noms de machine, de réseau, d'utilisateur et secrets sont remplacés par des exemples génériques.

## La machine

| | |
|---|---|
| Matériel | portable recyclé : Intel Core i5-7200U (2 cœurs / 4 threads), **4 Go de RAM**, disque de 500 Go |
| Système | Ubuntu Server 26.04 LTS, sans interface graphique (écran ouvert ou fermé, rétroéclairage éteint) |
| Exécution | Docker 29 + Compose, un projet Compose par groupe de services |
| Réseau | Tailscale (maillage WireGuard) + `tailscale serve` pour le HTTPS |
| Charge (relevé ci-dessous) | charge moyenne 0,08 / 0,20 / 0,16 ; 1141 Mio de RAM utilisés sur 3275 Mio |

## Services

| Service | Rôle | Technologies |
|---|---|---|
| **Application web perso** | PWA d'organisation des études qui regroupe plusieurs sources dans un seul planning ([code source](https://github.com/fares-jebali/tandhim)) | Next.js, SQLite, worker en arrière-plan |
| **Serveur Matrix** | Serveur de messagerie auto-hébergé, avec un pont vers une messagerie | tuwunel (serveur Matrix en Rust), pont mautrix |
| **Caméra à détection de mouvement** | Vue en direct, alertes en notifications push, courtes vidéos avec le son | motionEye, PWA Python maison, ffmpeg |

Le schéma d'architecture (Mermaid) est dans la [version anglaise](README.md#architecture).

Tous les ports publiés par les conteneurs écoutent sur `127.0.0.1`. On n'accède aux services de ce dépôt que par `tailscale serve` (tailnet uniquement), qui termine le HTTPS avec un certificat valide pour le nom de la machine sur le tailnet et relaie vers localhost.

## Accès privé par Tailscale (pourquoi pas de redirection de port)

- **Aucune surface d'attaque sur Internet pour ces services.** Aucun n'écoute sur l'IP publique : rien à scanner, à forcer ni à exploiter. Seuls mes appareils connectés au tailnet peuvent même ouvrir une connexion vers eux.
- **Pare-feu de la machine en seconde barrière.** ufw refuse par défaut tout le trafic entrant. Sa seule exception est SSH (22/tcp) sur l'interface `tailscale0`, en IPv4 et en IPv6 : SSH n'est donc joignable ni depuis le réseau local ni depuis Internet, alors même que la machine a des adresses IPv6 publiques (`sudo ufw status verbose`, 2026-12-10).
- **Fonctionne derrière n'importe quel réseau.** Les connexions domestiques sont souvent derrière du CGNAT ou une box non configurable. Tailscale traverse le NAT, donc il n'y a ni règle de box ni DNS dynamique à entretenir.
- **Un vrai HTTPS sans rien exposer.** `tailscale serve` fournit des certificats pour les noms `*.ts.net`, indispensables aux PWA sur mobile (service worker, notifications push).
- **Accès lié à l'identité.** L'accès suit mes appareils Tailscale, et chaque application garde en plus sa propre connexion.

Contrepartie : il faut que Tailscale tourne sur l'appareil pour ouvrir les applications. Les notifications push font exception : elles passent par le service push de la plateforme et arrivent sans Tailscale. Elles ne contiennent qu'un contenu chiffré de bout en bout.

## Limites de ressources

Tout partage 4 Go de RAM, donc chaque conteneur a un plafond mémoire strict (`mem_limit` = `memswap_limit` : pas de swap au-delà). La caméra, le service le plus gourmand en CPU et le moins prioritaire, a en plus des plafonds CPU et un poids `cpu_shares` bas : l'application web passe toujours en premier en cas de contention.

| Service | Limite mémoire | Limite CPU | RAM mesurée (relevé) |
|---|---|---|---|
| appli web – web | 512 Mo | – | 98,5 Mio |
| appli web – worker | 384 Mo | – | 167,2 Mio |
| serveur Matrix | 512 Mo | – | 184,9 Mio |
| pont de messagerie | 384 Mo | – | 72,4 Mio |
| caméra – motionEye | 400 Mo | 1,0 CPU, poids bas | 267,2 Mio (6,24 % CPU) |
| caméra – control (PWA) | 96 Mo | 0,25 CPU | 44,3 Mio |
| caméra – audio | 64 Mo | 0,25 CPU | 32,0 Mio |
| caméra – janitor | 32 Mo | 0,1 CPU | 0,8 Mio |

Les journaux des conteneurs de l'appli web et de la caméra sont plafonnés aussi (`json-file`, 5 à 10 Mo × 2 à 3 fichiers).

## État mesuré

Un relevé, pris le 2026-12-10 à 13:23 UTC, environ deux heures après un redémarrage de la machine. Tous les chiffres des tableaux de ce README viennent de ces commandes en lecture seule sur le serveur :

| Quoi | Valeur | Commande |
|---|---|---|
| Machine démarrée depuis | 2026-12-10 11:29 UTC | `uptime -s` |
| Charge moyenne (1 / 5 / 15 min) | 0,08 / 0,20 / 0,16 | `uptime` |
| RAM | 1141 Mio utilisés, 2133 Mio disponibles, sur 3275 Mio ; swap inutilisé | `free -m` |
| Conteneurs en marche | 11 : les 8 du tableau ci-dessous, plus 3 pour [job-search-portal](https://github.com/idrissrb/job-search-portal), décrit dans son propre dépôt (son sidecar Tailscale est publié par Funnel, volontairement) | `docker ps`, `tailscale funnel status` |
| RAM et CPU par conteneur | voir [Limites de ressources](#limites-de-ressources) | `docker stats --no-stream` |
| Conteneurs de la caméra | 4 en marche, `RestartCount` 0, motionEye `healthy` | `docker inspect` |
| Enregistrements | 75 vidéos, 656 Mo (rétention 7 jours / 10 Go) | `find media -name '*.mp4' \| wc -l`, `du -sh media` |
| Interventions du watchdog | 2 redémarrages (compteur de PID à 150/200 le 2026-11-28, 151/200 le 2026-12-04) et 1 redémarrage reporté car une vidéo était en cours d'écriture | `grep` dans `watchdog.log` (première entrée le 2026-11-28) |

Les deux redémarrages étaient préventifs : le compteur de PID a atteint le seuil de 75 % à environ six jours d'intervalle, avant la limite de 200 qui avait causé la panne d'origine. Aucun redémarrage n'a été déclenché par une API muette ou par la mémoire.

Le watchdog journalise ses actions, pas la disponibilité : il n'y a **pas encore de pourcentage d'uptime**. Le mesurer (résultats des sondes enregistrés en série temporelle) est sur la liste des choses à faire.

## Fiabilité

- **Jamais en veille.** Les cibles de veille et d'hibernation sont masquées, et la fermeture de l'écran est ignorée ([`lid-ignore.conf`](host/etc/systemd/logind.conf.d/lid-ignore.conf)). Le rétroéclairage est éteint au démarrage par un petit service systemd ([`backlight-off.service`](host/etc/systemd/system/backlight-off.service)).
- **Watchdog matériel.** Le watchdog Intel TCO du chipset est chargé explicitement, car Ubuntu met les pilotes watchdog en liste noire par défaut ([`watchdog.conf`](host/etc/modules-load.d/watchdog.conf)). systemd le « nourrit » toutes les quelques secondes ; si le système se fige 30 s, le matériel redémarre la machine ([`system.conf.d/watchdog.conf`](host/etc/systemd/system.conf.d/watchdog.conf)).
- **Redémarrage après un plantage du noyau.** Panic, oops et blocages du noyau déclenchent un redémarrage automatique au bout de 10 s ([`90-anti-hang.conf`](host/etc/sysctl.d/90-anti-hang.conf)).
- **Watchdog applicatif pour la caméra.** Une tâche cron ([`watchdog.sh`](camera/scripts/watchdog.sh), sans root) vérifie toutes les 5 minutes que l'API de motion répond, et lit les compteurs du cgroup du conteneur. Elle redémarre le conteneur si l'API ne répond pas deux fois de suite, ou par précaution quand le compteur de PID dépasse 75 % de `pids_limit` ou la mémoire de motion 85 % de `mem_limit`. Les redémarrages préventifs attendent qu'aucune vidéo ne soit en cours d'écriture. Un conteneur arrêté volontairement n'est jamais relancé.
- **Tout revient seul.** Tous les conteneurs sont en `restart: unless-stopped`, et les principaux ont des healthchecks. `tailscale serve` est persistant et l'état armé/désarmé de la caméra est stocké sur disque. Un redémarrage complet a été testé : tous les services sont revenus sans intervention.
- **Coupures de courant.** La batterie du portable sert de petit onduleur intégré pour les coupures courtes. Après une perte totale d'alimentation, il faut rallumer la machine à la main : aucun réglage « démarrage au retour du courant » n'est configuré.
- **Sauvegardes vérifiées (appli web).** Le worker fait chaque nuit une sauvegarde à chaud de la base SQLite (API de sauvegarde, compatible WAL), garde 14 jours et **vérifie chaque sauvegarde** (contrôle d'intégrité) juste après l'avoir écrite. Un script copie les sauvegardes hors du serveur, sur une autre machine. Le script de restauration fait d'abord un essai à blanc qui contrôle la sauvegarde et la compare à la base en service. Il ne remplace la base que sur confirmation explicite, après en avoir gardé une copie.
- **Non sauvegardé (volontairement ou pas encore).** Les enregistrements de la caméra sont jetables (7 jours, plafond de 10 Go). Les données du serveur Matrix ne sont pas encore sauvegardées : c'est la prochaine étape.

## La caméra

Fichiers : [`camera/`](camera/), réglages de la machine : [`host/etc/`](host/etc/).

- **motionEye 0.44** (démon `motion`) capture la webcam intégrée en MJPEG 720p à 4 images/s.
  - La détection se déclenche quand 0,4 % de l'image change sur 2 images consécutives, avec réglage automatique du bruit, filtre anti-parasites et filtre de changement de lumière.
  - L'enregistrement couvre tout l'événement (10 s après le dernier mouvement), donc les vidéos suivent le temps réel.
  - La configuration est générée en appelant l'API Python de motionEye ([`configure_camera.py`](camera/setup/configure_camera.py)) plutôt qu'en écrivant ses fichiers à la main.
- **control** ([`app.py`](camera/control/app.py)) est un petit serveur Python (bibliothèque standard + `cryptography`) derrière une PWA installée sur l'écran d'accueil du téléphone. Il gère :
  - la vue en direct (relais MJPEG), la photo instantanée, et l'interrupteur armé/désarmé qui met la détection en pause via l'API de contrôle de motion ;
  - la liste des événements, lisible grâce aux requêtes HTTP `Range` (indispensables à la vidéo sur iOS), et la suppression par sélection multiple ;
  - la connexion par cookie de session signé, avec protection CSRF et contre la sortie du dossier des enregistrements ;
  - **Web Push implémenté à partir des RFC** (chiffrement RFC 8291, VAPID RFC 8292) : aucun service de notification tiers, et le fournisseur push ne voit qu'un contenu chiffré.
- **audio** ([`audio.sh`](camera/scripts/audio.sh)) enregistre le micro avec ffmpeg en segments AAC de 5 s, dans un tampon en RAM uniquement (tmpfs, 15 min). À la fin de chaque vidéo, [`addaudio.sh`](camera/scripts/addaudio.sh) y ajoute le son correspondant sans réencoder l'image. Le micro est coupé dès que la caméra est désarmée.
- **janitor** ([`janitor.sh`](camera/scripts/janitor.sh)) applique la rétention de 7 jours et le plafond de 10 Go, en supprimant d'abord les plus anciens.
- **watchdog** ([`watchdog.sh`](camera/scripts/watchdog.sh)), lancé par la crontab de l'utilisateur, redémarre motionEye quand motion ne répond plus, ou quand ses compteurs de PID ou de mémoire approchent de leurs limites.

Installation : `bash camera/bootstrap.sh` (sans root : secrets, construction des images, configuration de la caméra), puis `sudo bash camera/root-setup.sh` (rétroéclairage, `tailscale serve`, watchdog). Les secrets sont dans `.env` (mode 600, ignoré par git) ; voir [`.env.example`](camera/.env.example).

## Prévu : servir un modèle fine-tuné

État : **conception seulement, rien n'est déployé.** Aucun chiffre de latence ou de débit ne sera donné avant d'avoir été mesuré sur cette machine.

**Choix : llama.cpp (`llama-server`) plutôt que vLLM, sur cette machine.** Elle n'a pas de GPU dédié, seulement un Intel HD Graphics 620 (`lspci`), et aucun `/dev/nvidia*`. Le CPU gère AVX2 et FMA (`/proc/cpuinfo`), qu'exploitent les noyaux CPU de llama.cpp. Les atouts de vLLM (PagedAttention, batching continu pour de nombreux utilisateurs simultanés) ne servent que sur GPU : il n'aura de sens que si une machine avec GPU rejoint le tailnet. Les deux exposent une API compatible OpenAI, donc changer de moteur ne change rien pour les clients.

**Sa place.** Il suit le même modèle que les autres services :

- un projet Compose à part, `llm`, qu'on peut arrêter ou revenir en arrière sans toucher à l'appli web, à Matrix ni à la caméra ;
- un port lié à `127.0.0.1`, publié sur le tailnet seulement par un nouveau port `tailscale serve` (les quatre existants ne bougent pas) ;
- un plafond strict `mem_limit` = `memswap_limit`, inférieur aux 2133 Mio mesurés comme disponibles (voir [État mesuré](#état-mesuré)), donc en pratique un petit modèle quantifié en GGUF 4 bits ; un plafond `cpus` et le `cpu_shares` le plus bas, pour que l'appli web reste prioritaire ;
- un healthcheck sur `/health`, des métriques Prometheus via `llama-server --metrics`, et le même type de watchdog cron que la caméra ;
- le fichier du modèle monté en lecture seule, un fichier versionné par version.

Le schéma (Mermaid) est dans la [version anglaise](README.md#planned-serving-a-fine-tuned-model).

**Mise en production.** Entraîner et évaluer hors de la machine → copier un nouveau GGUF versionné avec sa somme de contrôle → le référencer dans le fichier Compose → `docker compose up -d` → test rapide avec des prompts fixes → revenir au fichier précédent en cas d'échec.

## Ce que j'ai appris

- **Partager l'espace réseau d'un conteneur est fragile.** La PWA utilisait d'abord `network_mode: service:motioneye` pour joindre l'API de motion sur localhost. Au redémarrage de motionEye, elle perdait silencieusement le réseau. Je l'ai remise sur le réseau Compose normal, et j'ai fait écouter l'API de motion uniquement sur le réseau interne, jamais publiée.
- **Lire les valeurs par défaut de l'outil.** motionEye n'écrit certaines options de motion qu'avec `setdefault` : changer sa configuration principale ne changeait rien tant que je ne forçais pas la valeur. Leçon : vérifier la configuration effective, pas celle qu'on a écrite.
- **La détection de mouvement compresse le temps.** Par défaut, motion n'écrit que les images avec du mouvement : un événement de 20 s donnait une vidéo de 4 s, et le son se décalait. Enregistrer tout l'événement (post-capture = délai de fin d'événement) a rendu les vidéos fidèles au temps réel et la synchronisation du son triviale.
- **Les seuils dépendent de la géométrie.** Une personne au loin couvre environ 1 % de l'image. Un seuil de 2 % ne se déclenchait que de près, alors je l'ai réglé d'après ce que la caméra voit réellement.
- **Le PID 1 ignore les signaux.** Un script shell en processus principal d'un conteneur ignorait `SIGTERM`, et `docker stop` attendait le délai d'arrêt forcé. Un `trap` explicite et `sleep & wait` ont réglé le problème.
- **Les PWA iOS ont leurs propres règles.** Le push ne marche qu'une fois l'appli installée sur l'écran d'accueil. L'authentification HTTP Basic est peu fiable en mode autonome, d'où une connexion par cookie. Safari ne redéclenche pas `onload` sur une `<img>` MJPEG réutilisée, et la vidéo exige les requêtes `Range`.
- **Des limites CPU strictes changent les ordres de grandeur.** Dessiner les icônes de la PWA pixel par pixel au démarrage prenait des minutes sous un plafond de 0,1 CPU. Les générer à la demande et les garder sur disque a réglé le problème.
- **Un conteneur « healthy » peut être mort à l'intérieur.** Au bout de trois jours, l'appli affichait « caméra injoignable » alors que Docker indiquait motionEye *healthy*. À l'intérieur, plus rien ne démarrait : « Cannot fork ». Le cgroup comptait 200 PID (la limite) pour une dizaine de threads réels, car des tâches terminées restaient comptées, environ 35 par jour. Le healthcheck ne testait que l'interface web de motionEye, pas le démon motion, et de toute façon Docker ne redémarre jamais seul un conteneur *unhealthy*. La solution : un watchdog côté hôte qui teste ce qui compte vraiment et surveille les compteurs avant qu'ils n'atteignent la limite.
- **Ubuntu met les watchdogs en liste noire.** Le watchdog matériel était là depuis le début, mais il fallait le charger explicitement.
- **`set -euo pipefail` est à double tranchant.** `systemctl is-enabled` renvoie une erreur pour une unité masquée, ce qui arrêtait mon script d'installation à mi-chemin. Chaque commande qui peut « échouer » légitimement a besoin de `|| true`.
- **Garder secrets et données personnelles hors de git dès le premier jour.** Des fichiers `.env`, un `.gitignore` écrit avant le premier commit, et un scan (gitleaks + motifs personnalisés) avant toute publication.
