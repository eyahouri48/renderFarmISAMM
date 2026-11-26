# Explications pour l'oral, étape par étape

## Étape 1 : le moteur de rendu

### Ce qui a été fait
Un **ray tracer** (lancer de rayons) écrit en Python pur. Pour chaque pixel, on lance un rayon depuis
la caméra et on cherche le premier objet touché, puis on calcule sa couleur :
- **éclairage de Phong** : lumière ambiante + diffuse (aspect mat) + spéculaire (point brillant) ;
- **ombres** : un rayon vers chaque lumière ; s'il touche un objet avant la lumière, le point est dans l'ombre ;
- **miroirs** : on relance un rayon réfléchi (récursion limitée à `max_depth` rebonds).

La scène est décrite en **JSON** (`scenes/demo.json`). Le numéro d'image (*frame*) fait tourner la caméra
et rebondir une sphère, ce qui produit une **animation**.

### Pourquoi c'est la bonne base pour le cours
1. **Calcul intensif (CPU-bound)** : une image 640×360 avec 2×2 rayons par pixel prend environ **18 s** sur un seul cœur.
   C'est exactement le type de calcul où le cours recommande le **multiprocessing** (diapo « Résumé : quand utiliser ? »).
2. **Tâches indépendantes** : une image est découpée en **tuiles** (`tiles.py`). Une tuile ne dépend
   d'aucune autre, donc on peut les calculer dans n'importe quel ordre et sur n'importe quelle machine.
   C'est du **parallélisme de données** : la même fonction `render_tile` est appliquée à des données différentes
   (style SPMD/MIMD de la taxonomie de Flynn vue en introduction).
3. **Déterminisme** : pas de hasard dans le rendu. La même tuile donne toujours les mêmes octets,
   ce qui permettra de **prouver** que le rendu distribué produit exactement la même image que le rendu séquentiel
   (test `test_tiles_in_any_order_give_same_image`).
4. **Données simples à transmettre** : une tuile se décrit par 5 entiers (`Tile.to_dict()`, en JSON), et son
   résultat est une suite d'octets RGB. Rien de complexe à envoyer par le réseau.

### Mesures de référence (1 cœur, Python 3.13)
| Résolution | Rayons/pixel | Temps |
|---|---|---|
| 320×180 | 1 | ~1,2 s |
| 640×360 | 1 | ~5 s |
| 640×360 | 4 (2×2) | ~18 s |

Une animation de 24 images en 640×360 (4 rayons/pixel) demande donc environ **7 minutes** en séquentiel.
C'est l'objectif à faire baisser dans les étapes suivantes.

### Questions possibles de la prof
- **Pourquoi ne pas utiliser le GPU ou une bibliothèque comme numpy ?**
  Le but est d'avoir un calcul Python pur, lourd pour le CPU, afin de mesurer l'effet du GIL et l'apport des processus
  et de la distribution. Avec numpy ou un GPU, on ne mesurerait plus la programmation concurrente.
- **Pourquoi découper en tuiles plutôt qu'en images entières ?**
  Pour équilibrer la charge : avec 3 PC et 2 images, les images entières laisseraient un PC sans travail.
  Les tuiles donnent beaucoup de petites tâches, et si un PC tombe, on ne perd qu'une petite tuile.
  En contrepartie, plus il y a de tuiles, plus il y a de messages réseau : la taille des tuiles est un compromis (à mesurer à l'étape 2).
- **À quoi sert `EPSILON` ?**
  Sans lui, à cause des arrondis, le rayon d'ombre peut retoucher la surface d'où il part. Le point se croit alors
  dans l'ombre et l'image se couvre de points noirs (« acné d'ombre »).
- **Pourquoi écrire le PNG soi-même ?**
  Pour n'avoir aucune dépendance externe (installation simple sur les PC de la salle). Le format est simple :
  une signature, des blocs (dimensions, pixels compressés avec zlib) et un CRC de contrôle.

## Étape 2 : séquentiel, threads ou processus ? (le GIL)

### Ce qui a été fait
`parallel/local_render.py` rend la même image de trois façons, avec la **même** fonction `render_tile` :
- `seq` : une tuile après l'autre ;
- `threads` : `ThreadPoolExecutor(n).map(...)` ;
- `processes` : `multiprocessing.Pool(n).starmap(render_tile, [(scene, tuile), ...])`.

`parallel/benchmark.py` mesure les trois et vérifie que les images sont identiques octet par octet.

### Résultats mesurés sur mon PC (4 cœurs physiques, 8 processeurs logiques, Windows, Python 3.12)
Image 640×360, 4 rayons par pixel :

| Mode | Temps | Accélération |
|---|---|---|
| séquentiel | 25,17 s | 1,00× |
| threads ×2 | 27,55 s | 0,91× |
| threads ×4 | 25,10 s | 1,00× |
| threads ×8 | 28,07 s | 0,90× |
| processus ×2 | 19,20 s | 1,31× |
| processus ×4 | 10,71 s | 2,35× |
| processus ×8 | 11,64 s | 2,16× |

### Comment l'expliquer
- **Threads : aucun gain**, et même une légère perte. Le **GIL** ne laisse qu'un seul thread exécuter du code Python
  à un instant donné. Notre calcul est du Python pur, donc les threads se passent le GIL à tour de rôle au lieu de
  travailler en même temps. La petite perte vient des changements de thread. C'est le même constat que la diapo
  « Limites du multithreading » du cours (fonction `Calcul`).
- **Processus : un vrai gain (2,35×).** Chaque processus a son propre interpréteur et son propre GIL.
- **Pourquoi pas 8× avec 8 cœurs ?** Plusieurs causes, à citer à l'oral :
  1. « 8 cœurs » signifie souvent **4 cœurs physiques** vus comme 8 par l'hyper-threading. Deux cœurs logiques
     partagent le même cœur physique, donc ×8 n'apporte rien de plus que ×4 (c'est bien ce qu'on mesure).
  2. Mon processeur a une vitesse de base de 2,42 GHz mais monte à 3,60 GHz quand il est peu chargé (mode turbo).
     Le rendu séquentiel profite d'un cœur accéléré ; quand tous les cœurs travaillent, la fréquence baisse.
  3. Le **coût de communication** : la scène et les pixels sont copiés entre processus avec `pickle`, et sous Windows
     chaque processus du Pool est créé de zéro (mode *spawn*).
  4. La **loi d'Amdahl** : découpage et assemblage de l'image restent séquentiels.
- **Conclusion pour le projet** : une seule machine plafonne vite. Pour aller plus loin, il faut **ajouter des
  machines**, et c'est précisément le rôle de la partie distribuée.

### Taille des tuiles
Des tuiles très petites donnent beaucoup de messages entre processus (coût de communication). Des tuiles très grosses
équilibrent mal la charge : un processus peut recevoir toutes les zones difficiles (miroir) pendant que les autres ont
fini le ciel. Sur mon PC, les trois tailles donnent presque le même temps (11,97 s, 12,36 s, 12,15 s) : en local, ce réglage
compte peu. Il comptera davantage en réseau, où chaque tuile coûte un aller-retour TCP. On garde 32 px.

### Questions possibles de la prof
- **Pourquoi `starmap` et pas `map` ?** `render_tile` prend deux paramètres (scène, tuile) ; `starmap` déballe chaque tuple
  en arguments (diapo « Pool de processus : exemple 2 »).
- **Pourquoi `chunksize=1` ?** Par défaut, le Pool distribue les tâches par paquets. Avec 1, un processus libre prend
  la tuile suivante : la charge s'équilibre toute seule entre tuiles faciles et difficiles.
- **Les threads sont-ils donc inutiles ?** Non : ils restent adaptés aux attentes d'entrées/sorties (réseau). On s'en
  servira dans le coordinateur, qui attend des messages et ne calcule presque rien.
- **Pourquoi le bloc `if __name__ == "__main__"` ?** Sous Windows, chaque processus fils réimporte le fichier principal ;
  sans ce bloc, il relancerait lui-même des processus, à l'infini.
- **Et Python 3.13 sans GIL ?** Avec la version expérimentale sans GIL, les threads deviendraient efficaces pour ce
  calcul (dernière diapo du chapitre). Avec Python 3.12, le GIL est toujours actif.
- **Y a-t-il une condition de course sur l'image ?** Non : les tâches ne modifient aucune donnée partagée. Chaque tuile
  renvoie ses pixels, et seul le programme principal écrit dans l'image. Pas besoin de verrou ici.

## Étape 3 : le protocole réseau et la file de tâches

### Ce qui a été fait
- `common/protocol.py` : `send_msg(sock, en_tête, données)` et `recv_msg(sock)`. Un message = deux tailles sur 4 octets,
  un en-tête JSON, puis des données brutes (les pixels d'une tuile).
- `coordinator/task_queue.py` : la file des tuiles en attente, partagée entre les threads du coordinateur.
- `config.py` : les constantes (ports, tailles).

### Le protocole : pourquoi un préfixe de longueur ?
TCP garantit que les octets arrivent tous et dans l'ordre, mais il transporte un **flux** : il ne sait pas où finit un
message. Deux `send` peuvent arriver collés dans un seul `recv`, et un gros `send` peut arriver en plusieurs morceaux.
On annonce donc la taille avant chaque message, et on boucle sur `recv` jusqu'à avoir tout reçu
(`_recv_exact`), comme la « boucle de réception » du chapitre 2. Même chose à l'envoi avec `_send_all`.
Quand `recv` renvoie `b""`, l'autre côté a fermé : on lève `ConnectionClosed`. C'est ce qui servira à détecter un worker en panne.

### Pourquoi JSON et pas pickle ?
Le cours utilise `pickle` pour envoyer des objets. C'est pratique, mais `pickle.loads` peut **exécuter du code** contenu
dans le message. Sur un réseau où d'autres PC se connectent à ma machine, ce serait une faille. JSON ne peut produire
que des données. On plafonne aussi les tailles annoncées (1 Mo d'en-tête, 64 Mo de données) pour qu'un message
malveillant ne puisse pas faire réserver 4 Go de mémoire. `pickle` reste utilisé, sans risque, entre les processus
d'un même PC (le `Pool`).

### La file de tâches : producteur / consommateur avec `Condition`
C'est le même schéma que la classe `Buffer` du cours, avec plusieurs cases :
- `put` attend tant que la file est **pleine** ; `get` attend tant qu'elle est **vide** ;
- `wait()` relâche le verrou et endort le thread en une seule opération atomique : pas d'attente active ;
- après chaque changement, `notify_all()` réveille les threads endormis ;
- le test est dans une boucle **`while`** (ou `wait_for`, qui fait la même chose) : au réveil, un autre thread a pu
  passer avant, donc il faut retester.

**Équité.** Les jobs sont servis à tour de rôle (une tuile du job A, une du job B, etc.). Sans cela, une animation de
1 000 tuiles ferait attendre l'étudiant qui veut une seule image : ce serait une **famine** (diapo « Propriétés de la
solution de synchronisation »).

**Panne.** `requeue` remet en tête de file la tuile d'un worker tombé en panne, sans jamais bloquer.

### Questions possibles de la prof
- **Pourquoi `notify_all` et pas `notify` ?** Producteurs et consommateurs attendent sur la même condition. `notify`
  pourrait réveiller un producteur alors qu'on vient d'ajouter une tuile (il se rendormirait, et aucun consommateur
  ne serait prévenu). `notify_all` est plus sûr ; chaque thread reteste sa condition.
- **Pourquoi ne pas utiliser `queue.Queue` de Python ?** Elle existe et fait le blocage, mais pas le tour de rôle entre
  jobs ni la remise en tête. Et l'écrire montre que l'on maîtrise `Condition`.
- **Peut-il y avoir un interblocage dans cette file ?** Non : il n'y a qu'un seul verrou (celui de la condition), et un
  thread qui attend le relâche. Il ne peut donc pas y avoir de cycle d'attente.
- **Pourquoi `requeue` ne bloque-t-il pas ?** Le thread qui gère une panne ne doit pas rester coincé sur une file pleine,
  sinon la tuile ne serait jamais recalculée. La file peut dépasser sa capacité de quelques tuiles, c'est accepté.
- **Deux threads peuvent-ils écrire sur la même socket ?** Leurs octets se mélangeraient. À l'étape 4, chaque connexion
  aura un seul thread qui écrit (ou un verrou d'envoi).

## Étape 4 : le premier rendu distribué

### Ce qui a été fait
Trois programmes qui se parlent par TCP avec le protocole de l'étape 3 :
- `coordinator/server.py` : le serveur. Il ne calcule rien, il distribue les tuiles et assemble les images ;
- `worker/worker_node.py` : un nœud de calcul. Il rend les tuiles reçues dans un `Pool` de processus ;
- `client/submit.py` : l'étudiant. Il envoie une scène et reçoit les images PNG.

### Les messages
| Message | Sens | Contenu |
|---|---|---|
| `REGISTER` | worker → coordinateur | nom du worker, nombre de processus |
| `TASK` | coordinateur → worker | identifiant du job, tuile, scène (JSON) |
| `RESULT` | worker → coordinateur | identifiant du job, tuile + pixels en données brutes |
| `SUBMIT` | client → coordinateur | scène, liste des images, taille des tuiles |
| `ACCEPTED`, `PROGRESS`, `FRAME`, `DONE` | coordinateur → client | suivi, images finies (pixels), temps et répartition par worker |
| `ERROR` | coordinateur → tous | raison du refus |

### Les threads du coordinateur
- **1 thread veilleur** (`_accept_loop`) : il attend sur `accept()` et crée un exécutant par connexion. C'est le
  serveur concurrent du chapitre 2.
- **1 thread exécutant par connexion** (`ConnectionHandler`, créé par héritage). Selon le premier message, il sert
  un worker ou un client.
- **1 thread distributeur par worker** (créé avec `target=`) : il retire des tuiles de la file et envoie les `TASK`,
  pendant que l'exécutant reçoit les `RESULT`.

Pourquoi des threads ici alors qu'ils étaient inutiles à l'étape 2 ? Parce que le coordinateur ne calcule pas : ses
threads passent leur temps à **attendre** (le réseau, la file). Pendant une attente, un thread relâche le GIL.

### La synchronisation, objet par objet
| Donnée partagée | Protégée par | Pourquoi |
|---|---|---|
| File des tuiles | `Condition` (étape 3) | producteurs = clients, consommateurs = distributeurs |
| Liste des workers, liste des jobs | `Lock` | modifiées par plusieurs exécutants |
| Images en cours d'un job | `Condition` | les workers déposent des tuiles, le thread du client attend une image complète |
| Places libres d'un worker | `Semaphore(k)` | au plus k tuiles envoyées à un worker de k processus |
| Tuiles envoyées, résultat attendu | `Lock` | partagé entre le distributeur et l'exécutant du même worker |

### Tolérance aux pannes (première partie)
Le coordinateur note chaque tuile envoyée (`_in_flight`) avec son horodatage. Si la connexion d'un worker se ferme
(`recv` renvoie `b""`), ses tuiles sans réponse retournent en tête de file (`requeue`) et un autre worker les calcule.
Si une tuile arrive deux fois, la seconde est ignorée. Si une tuile n'est pas rendue dans les `TILE_TIMEOUT` secondes
(120 s par défaut), elle est remise dans la file et le worker est déconnecté : c'est le filet de sécurité pour un
worker à moitié vivant (Pool cassé mais processus principal encore là). Le test `test_job_survives_a_worker_leaving`
coupe un worker en plein rendu et vérifie que l'image finale est identique. Un worker **figé** qui garde sa connexion
ouverte sans rien calculer est détecté par les heartbeats UDP (étape 5).

### Résultat mesuré (machine de test à 2 cœurs, 3 images 320×180, 4 rayons par pixel)
| | Temps |
|---|---|
| Séquentiel | 14,5 s |
| 2 workers de 1 processus chacun | 8,2 s (1,77×) |

Répartition : 92 tuiles pour un worker, 88 pour l'autre. À refaire sur mon PC pour les slides.

### Sécurité : ce que le coordinateur vérifie
- Il n'écoute que sur `127.0.0.1` par défaut ; il faut demander `--host 0.0.0.0` pour accepter d'autres PC.
- Une demande est contrôlée avant d'être acceptée (`check_request`) : taille d'image, nombre d'images, scène complète.
- Un résultat n'est accepté que si la tuile avait été envoyée **à ce worker**, et si le nombre d'octets est exact.
  La position de la tuile vient de la liste du coordinateur, jamais du message reçu.
- Aucune désérialisation `pickle` de données venues du réseau.
- Limite connue : pas d'authentification ni de chiffrement. Un PC du réseau peut se déclarer worker et renvoyer des
  pixels faux. C'est acceptable en salle de TP, à signaler comme amélioration (mot de passe partagé, TLS).

### Questions possibles de la prof
- **Pourquoi un sémaphore par worker ?** Sans lui, le distributeur enverrait toute la file au premier worker connecté.
  Avec `Semaphore(k)`, chaque worker ne reçoit que ce qu'il peut calculer tout de suite, et le reste de la file reste
  disponible pour les autres : la charge s'équilibre toute seule, même entre un PC rapide et un PC lent.
- **Où est le risque d'interblocage, et comment est-il évité ?** `_give_back_tiles` a besoin du verrou de la session
  puis de celui de la file. On copie la liste sous le premier verrou, on le relâche, puis on appelle la file. Un thread
  ne tient jamais deux verrous : il ne peut pas y avoir de cycle d'attente (même idée que la correction du TD1, exercice 2).
- **Deux threads sur la même socket, est-ce correct ?** Oui ici, car l'un ne fait qu'envoyer et l'autre que recevoir.
  Deux threads qui enverraient en même temps mélangeraient leurs octets ; il faudrait alors un verrou d'envoi.
- **Pourquoi `apply_async` dans le worker ?** `map` et `starmap` attendent la fin de toutes les tâches. Le worker, lui,
  doit continuer à recevoir des tuiles pendant que d'autres se calculent. `apply_async` lance la tâche et rend la main ;
  le Pool appelle la fonction `callback` quand les pixels sont prêts.
- **Pourquoi envoyer la scène dans chaque `TASK` ?** Elle est petite (1 à 2 Ko), et le worker n'a ainsi rien à mémoriser :
  n'importe quel worker peut reprendre n'importe quelle tuile après une panne.
- **Que se passe-t-il si le client se déconnecte ?** L'envoi de `PROGRESS` échoue, le job est supprimé et ses tuiles
  sont retirées de la file (`remove_job`) : la ferme ne calcule pas pour rien.
- **Et si le coordinateur tombe ?** Tout s'arrête : c'est un point unique de défaillance. Amélioration possible :
  sauvegarder l'état des jobs sur disque, ou prévoir un coordinateur de secours.
- **Une tuile impossible à rendre ?** Le worker coupe sa connexion et la tuile repart dans la file ; si elle échoue
  partout, elle tournerait sans fin. Les demandes sont vérifiées à l'entrée pour l'éviter ; un compteur d'essais par
  tuile serait la vraie solution (amélioration).

### Mesure de l'étape 4 sur mon PC
4 images 320×180 avec 4 rayons par pixel, 2 workers de 2 processus : **8,16 s**, répartition 124 et 116 tuiles.
En séquentiel, une image de ce type prend environ 6,1 s, soit environ 24 s pour les quatre : gain d'environ 3×
(estimation, le séquentiel sur ces 4 images précises reste à mesurer).

## Étape 5 : heartbeats UDP et démonstration de panne

### Ce qui a été fait
- `worker/heartbeat.py` : un thread démon envoie toutes les 2 s un petit message UDP « je suis vivant, j'ai rendu N tuiles ».
- `coordinator/heartbeat.py` : un thread reçoit ces messages (`recvfrom`). Un worker silencieux depuis 6 s est déclaré en
  panne : le coordinateur coupe sa connexion TCP, ce qui déclenche le mécanisme de l'étape 4 (tuiles rendues à la file).
- `worker/worker_node.py` : le compteur N est une `multiprocessing.Value`, incrémentée par les processus du Pool.
- `demo/launcher.py` : lance le coordinateur et les workers comme processus, tue un worker avec `terminate()` pendant
  le rendu, et affiche le résultat.

### Deux sortes de pannes, deux détections
| Panne | Exemple | Détection |
|---|---|---|
| Arrêt franc | programme fermé, processus tué | la connexion TCP se ferme, `recv` renvoie `b""` : immédiat |
| Worker figé | PC en veille, câble débranché, boucle infinie | plus de heartbeat pendant 6 s |

Dans le second cas, TCP ne dit rien : une connexion sans trafic reste « ouverte » très longtemps. D'où les heartbeats.

### Pourquoi UDP pour les heartbeats ?
- Un battement perdu n'a aucune importance : le suivant arrive 2 s plus tard, et il faut 3 pertes d'affilée pour une
  fausse alerte. La fiabilité de TCP ne sert à rien ici.
- Pas de connexion à ouvrir ni à surveiller : `sendto` et c'est tout. C'est l'exemple du thermomètre du cours.
- Les tâches et les pixels, eux, ne doivent ni se perdre ni se mélanger : TCP.
- TCP et UDP ont des numéros de port séparés : le coordinateur utilise le port 50000 dans les deux.

### Pas d'horloge globale
Le worker n'envoie **pas** l'heure dans son message. Le coordinateur note l'instant de réception avec sa propre horloge
(`time.monotonic()`), et compare deux instants de cette même horloge. Les horloges de deux PC ne sont jamais
comparées, car elles ne sont pas synchronisées (caractéristique des systèmes distribués vue en introduction).

### `Value` : mémoire partagée entre processus
Les processus ne partagent pas leurs variables. `Value("i", 0)` crée un entier dans une zone de mémoire commune.
Chaque processus du Pool reçoit sa référence à sa création (`initializer`). Comme `+= 1` n'est pas atomique, on
prend le verrou livré avec la `Value` : `with counter.get_lock()`. Le thread heartbeat lit ce compteur et l'envoie.

### Le lanceur : processus et `Queue`
Le lanceur crée 1 processus coordinateur et N processus workers (`Process`, `start`). Chaque fils dépose « prêt » dans
une `multiprocessing.Queue` : le lanceur attend ces messages au lieu de deviner un délai avec `sleep`.
`terminate()` simule la panne, `is_alive()` montre l'état final, `join()` attend la fin des processus.

### Ctrl+C sous Windows et worker à moitié vivant
Sur Windows, Ctrl+C envoie SIGINT à **tout le groupe de processus** (le worker principal ET les enfants du Pool).
Les enfants mouraient de `KeyboardInterrupt`, mais le processus principal restait vivant : sa socket TCP restait
ouverte, son heartbeat UDP continuait, et les tuiles en cours n'étaient jamais rendues. Le coordinateur ne détectait
aucune panne et le job restait bloqué.

**Correction côté worker** : les enfants du Pool ignorent SIGINT (`signal.signal(signal.SIGINT, signal.SIG_IGN)`
dans l'`initializer`). Seul le processus principal gère `KeyboardInterrupt` : il arrête le heartbeat, le Pool se
ferme proprement, puis la socket se ferme. Le coordinateur voit la déconnexion et remet les tuiles dans la file.

**Correction côté coordinateur** : chaque tuile envoyée porte un horodatage. Si elle n'est pas rendue dans les
`TILE_TIMEOUT` secondes (120 s par défaut), elle est remise dans la file et le worker est déconnecté. C'est un filet
de sécurité : même si un worker reste à moitié vivant (Pool cassé, processus principal encore là), ses tuiles ne
sont jamais perdues.

### Résultat de la démo (machine de test à 2 cœurs)
3 workers, panne de `pc3` après 3 s : le rendu des 4 images se termine en 10,9 s ; `pc3` a rendu 16 tuiles avant
sa mort, `pc1` et `pc2` ont fait le reste (110 et 114), et 1 tuile perdue a été recalculée.

### Questions possibles de la prof
- **Pourquoi 2 s et 6 s ?** C'est un compromis. Un délai court détecte vite mais risque de déclarer mort un PC
  simplement lent ; un délai long fait attendre les tuiles bloquées. Ici, on tolère 2 battements perdus.
- **Et si le coordinateur se trompe (le worker était seulement lent) ?** Sa connexion est coupée, ses tuiles sont
  recalculées ailleurs ; c'est du temps perdu, mais l'image reste correcte. Le worker peut être relancé.
- **Quelqu'un peut-il envoyer de faux heartbeats ?** Oui, UDP ne vérifie pas l'expéditeur. On contrôle que l'adresse IP
  est celle du worker inscrit. Au pire, un faux battement retarde la détection d'un worker figé ; il ne permet pas
  de fausser une image.
- **Pourquoi le compteur passe-t-il par `initializer` et pas par les arguments de la tâche ?** Une mémoire partagée
  ne peut être transmise à un processus qu'à sa création, pas dans un message `pickle`.
- **Pourquoi le mode « spawn » ?** Avec « fork » (défaut sous Linux), le processus fils copie le père tel quel,
  y compris des verrous pris par d'autres threads, ce qui peut le bloquer. « spawn » démarre un interpréteur neuf ;
  c'est aussi le seul mode sous Windows, donc le comportement est le même partout.
- **Pourquoi ne pas avoir utilisé `Manager` ?** Le compteur est un simple entier : `Value` suffit et coûte moins cher
  qu'un processus serveur `Manager`. Je n'ai pas ajouté d'outil sans besoin réel.

### Mesures de l'étape 5 sur mon PC (4 images 320×180, 4 rayons par pixel, workers de 1 processus)
| Situation | Temps | Répartition |
|---|---|---|
| 4 workers, sans panne | 10,11 s | 58, 59, 63, 60 tuiles |
| 3 workers, `pc3` tué après 3 s | 21,58 s | pc1 109, pc2 113, pc3 18 (1 tuile recalculée) |

Le rendu avec panne est plus long parce qu'il se termine à 2 workers au lieu de 3, mais il se termine et l'image est complète.

## Étape 6 : tableau de bord en direct et client asyncio

### Ce qui a été fait
- `coordinator/monitor_session.py` : nouveau message `STATUS`. Le coordinateur répond par la liste des workers,
  l'avancement des jobs et les pixels de l'image en cours (avec, pour chaque tuile, le worker qui l'a rendue).
- `dashboard/server.py` : un programme asyncio qui interroge le coordinateur toutes les 0,4 s et sert une page web.
  On y voit l'image se construire tuile par tuile, chaque tuile colorée selon son worker (capture : `docs/tableau_de_bord.png`).
- `common/async_protocol.py` : le protocole de l'étape 3 en version `await`.
- `client/multi_submit.py` : plusieurs étudiants envoient un rendu en même temps, chacun dans une coroutine.

### Pourquoi asyncio ici, et des threads dans le coordinateur ?
Le tableau de bord ne calcule presque rien : il attend le coordinateur, attend les navigateurs, dort 0,4 s. Ce sont des
tâches limitées par les entrées/sorties, le cas d'usage d'asyncio selon le cours. Une seule boucle d'événements, dans
un seul thread, sert le coordinateur et tous les navigateurs : à chaque `await`, la coroutine rend la main et une autre
avance (multitâche **coopératif**). Le coordinateur, lui, utilise des threads (multitâche **préemptif**) avec des sockets
bloquantes, comme dans le chapitre 2. Le projet montre donc les deux styles, et ils communiquent par le même protocole.

### Pas de verrou dans le tableau de bord
`self.status` est modifié par la coroutine qui interroge le coordinateur et lu par celles qui servent les navigateurs.
Aucun verrou n'est nécessaire : une seule coroutine s'exécute à la fois, et le changement n'a lieu que sur un `await`.
Entre deux `await`, le code est atomique. Avec des threads, il aurait fallu un `Lock`.

### Le client multi-étudiants : producteur / consommateur asyncio
Chaque étudiant est une coroutine `render_job` qui dépose les images reçues dans une `asyncio.Queue`. Une coroutine
`save_images` les retire et écrit les PNG. C'est le schéma `Ecrire` / `Lire` du cours : `gather` attend les producteurs,
`queue.join()` attend que tout soit traité, puis `None` signale la fin au consommateur.
`gather(return_exceptions=True)` : si un étudiant échoue (délai dépassé, demande refusée), les autres continuent.

### L'équité, mesurée (machine de test à 2 cœurs, 2 workers)
Trois étudiants envoient en même temps 4, 1 et 1 image(s) :
| Étudiant | Images | Temps |
|---|---|---|
| etudiant1 | 4 | 13,7 s |
| etudiant2 | 1 | 6,7 s |
| etudiant3 | 1 | 6,9 s |

Les deux petits travaux finissent en 7 s environ, sans attendre la fin du gros : c'est l'effet du tour de rôle de la
`TaskQueue` (étape 3). Avec une file simple (premier arrivé, premier servi), ils auraient attendu environ 13 s.

### Questions possibles de la prof
- **Que se passe-t-il si une coroutine fait un long calcul ?** Elle bloque toute la boucle : plus aucun navigateur n'est
  servi. C'est pour cela que le calcul lourd est dans les workers (processus) et pas ici. Le seul calcul du tableau de
  bord est l'encodage PNG de l'aperçu (quelques millisecondes).
- **Pourquoi le tableau de bord interroge-t-il le coordinateur au lieu de recevoir des notifications ?** C'est plus
  simple et robuste : si le coordinateur redémarre, le tableau de bord se reconnecte tout seul 2 s plus tard.
  L'inconvénient est un petit retard d'affichage (0,4 s).
- **Pourquoi écrire un serveur HTTP à la main ?** Pour rester sur la bibliothèque standard et montrer `start_server`.
  Il ne sert que trois adresses fixes (`/`, `/state`, `/preview.png`) et ne lit jamais de fichier choisi par le
  visiteur ; toute autre adresse reçoit une erreur 404.
- **Pourquoi pas `aiohttp` comme dans le cours ?** `aiohttp` est un client et serveur HTTP externe ; ici les flux
  asyncio de la bibliothèque standard suffisent, donc rien à installer sur les PC de la salle.
- **À quoi sert `wait_for` ?** À ne pas attendre indéfiniment un coordinateur ou un navigateur qui ne répond plus :
  après 3 s, l'attente est annulée et une `TimeoutError` est levée.
- **Limite connue.** Le message `STATUS` et la page ne demandent aucun mot de passe : quiconque peut joindre le
  coordinateur peut voir les images en cours. Par défaut, tout n'écoute que sur `127.0.0.1`.

## Étape 7 : finitions

### Ce qui a été fait
- **Correction du tableau de bord.** À la fin d'un job, la dernière image restait affichée avec une ou deux tuiles noires :
  le tableau de bord gardait le dernier aperçu reçu, pris juste avant l'arrivée des dernières tuiles. Le coordinateur
  conserve maintenant le dernier job terminé et renvoie son image finale complète. L'image enregistrée par le client
  n'a jamais été touchée par ce défaut : c'était uniquement l'affichage.
- **Relecture du code.** Docstring sur chaque classe et chaque fonction non évidente, imports inutiles retirés,
  fonction `main` du lanceur découpée en trois fonctions courtes.
- **README** : notions non utilisées (et pourquoi), limites, améliorations.
- **`docs/PRESENTATION.md`** : plan des slides et scénario de démonstration.

### « Pourquoi n'avez-vous pas utilisé RLock, Barrier, Pipe, Manager ? »
Réponse courte : chaque outil du projet répond à un besoin réel, et ceux-là n'avaient pas de besoin.
- `RLock` sert quand une fonction qui tient un verrou appelle une autre fonction qui prend le même verrou. Ce cas
  n'existe pas dans le code. Avec un `Lock`, une telle erreur se verrait tout de suite (blocage), au lieu d'être masquée.
- `Barrier` sert quand N threads doivent tous atteindre un point avant de continuer (calcul par phases). Ici les tuiles
  sont indépendantes et distribuées au fil de l'eau.
- `Pipe` relie deux processus précis. Nos processus d'un même PC communiquent par le `Pool` et par une `Queue`
  (plusieurs fils vers un parent), et les PC entre eux par des sockets.
- `Manager` lance un processus serveur pour partager des objets Python. Pour un seul entier, `Value` est plus simple et
  plus rapide.

### Synthèse : quel outil pour quel besoin
| Besoin | Outil | Raison |
|---|---|---|
| Calculer les pixels | processus (`Pool`) | calcul CPU, le GIL bloque les threads |
| Servir plusieurs connexions dans le coordinateur | threads | attentes réseau, sockets bloquantes |
| Tableau de bord, clients multiples | asyncio | attentes réseau, un seul thread suffit |
| Tâches, résultats, images | TCP | rien ne doit se perdre ni se mélanger |
| Heartbeats | UDP | un message perdu est sans conséquence |
| File des tuiles, image complète | `Condition` | attendre un événement sans attente active |
| Capacité d'un worker | `Semaphore` | au plus k tuiles à la fois |
| Registres | `Lock` | exclusion mutuelle simple |
| Compteur entre processus | `Value` | mémoire partagée |
| Messages réseau | JSON + octets | pas d'exécution de code à la réception |

### Ajout : vignettes des images terminées
Sous l'image en cours, le tableau de bord affiche une vignette par image finie du job (clic = image en grand).
- Le job garde ses 24 dernières images finies (`KEPT_FRAMES`) : la mémoire reste bornée même pour une longue animation.
- Le message `STATUS` donne la liste des images finies ; le tableau de bord demande celles qu'il n'a pas encore avec
  un nouveau message `FRAME`, sur la même connexion, et les garde en PNG (48 au maximum).
- L'adresse `/frame/<job>/<numéro>.png` est cherchée dans un dictionnaire en mémoire, jamais sur le disque.
