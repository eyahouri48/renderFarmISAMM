# RenderFarm ISAMM : ferme de rendu 3D distribuée sur les PC d'une salle de TP

> Projet du module **Systèmes parallèles et distribués** (ISAMM, 2ᵉ ING, Dr. Mounira EBDELLI).
> Python 3.12, **CPU uniquement** (aucun GPU nécessaire), bibliothèque standard.

## 1. Problématique

Les étudiants de l'ISAMM produisent des animations 3D. Rendre une animation demande de calculer
des centaines d'images, et chaque image demande des millions de calculs de rayons lumineux.
Sur un seul PC, cela prend des heures, voire des jours. Pendant ce temps, les PC des salles de TP restent souvent inoccupés.

**Idée** : découper chaque image en **tuiles** indépendantes et les faire calculer en même temps par
**tous les cœurs** de **plusieurs PC** du réseau local. Si un PC s'éteint, ses tuiles sont redistribuées aux autres.

## 2. Solution : trois niveaux de concurrence

| Niveau               | Où                                     | Outil du cours         | Pourquoi                                                     |
| -------------------- | -------------------------------------- | ---------------------- | ------------------------------------------------------------ |
| **Distribué**        | coordinateur ↔ workers (plusieurs PC)  | sockets TCP + UDP      | pas de mémoire partagée entre machines : échange de messages |
| **Parallèle**        | dans chaque worker                     | `multiprocessing.Pool` | le rendu est CPU-bound : les processus contournent le GIL    |
| **Concurrent (E/S)** | serveur multi-clients, tableau de bord | `threading`, `asyncio` | beaucoup d'attentes réseau, peu de calcul                    |

```
 Étudiant (client asyncio) ──TCP──▶  COORDINATEUR  ◀──UDP heartbeats── workers
 Navigateur ◀─HTTP─ tableau de bord (asyncio) ──TCP: STATUS──▶ (coordinateur)
                                      │ thread veilleur + 1 thread par connexion
                                      │ TaskQueue (Condition, équité entre étudiants)
                                      │ WorkerRegistry (Lock), FrameStore (RLock)
                          TCP: TASK / RESULT
                    ┌───────────────┼────────────────┐
               WORKER PC1       WORKER PC2       WORKER PC3
              Pool(8 cœurs)    Pool(4 cœurs)    Pool(4 cœurs)
```

**Sécurité** : les messages réseau sont en **JSON** et les pixels en octets bruts. On n'utilise **jamais `pickle`
sur le réseau**, car un message piégé pourrait exécuter du code sur la machine qui le reçoit. `pickle` reste utilisé
seulement entre processus d'une même machine (`Pool`, `Queue`, `Pipe`).

## 3. Arborescence

```
renderfarm/
├── render/            # ÉTAPE 1 : moteur de rendu (séquentiel, Python pur)
│   ├── vec.py           vecteurs 3D
│   ├── scene.py         sphères, sol, lumières, caméra
│   ├── scene_loader.py  scène JSON animée (orbite caméra, rebonds)
│   ├── raytracer.py     lancer de rayons : Phong, ombres, miroirs
│   ├── tiles.py         découpage d'une image en tuiles
│   ├── renderer.py      rendu d'une tuile / d'une image
│   ├── image_io.py      écriture PNG (zlib + struct)
│   └── cli.py           rendu séquentiel en ligne de commande
├── parallel/          # ÉTAPE 2 : séquentiel vs threads vs processus (GIL)
├── common/            # ÉTAPE 3 : protocole réseau JSON + trames binaires
├── coordinator/       # ÉTAPES 4-5 : serveur, file de tâches, registre, heartbeats
├── worker/            # ÉTAPE 4 : nœud de calcul (Pool + Value + heartbeat UDP)
├── client/            # ÉTAPE 4 : submit.py ; ÉTAPE 6 : multi_submit.py (plusieurs étudiants, asyncio)
├── dashboard/         # ÉTAPE 6 : tableau de bord web en direct (asyncio)
├── demo/              # ÉTAPE 5 : lanceur local + simulation de panne
├── scenes/demo.json
├── tests/
└── docs/
    ├── EXPLICATIONS.md    # chaque choix expliqué + questions probables, étape par étape
    └── PRESENTATION.md    # plan des slides, scénario de démo, liste de contrôle
```

## 4. Plan de développement

| Étape | Contenu                                                                                                                                                  | Statut |
| ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| 1     | Moteur de rendu, tuiles, PNG, tests                                                                                                                      | ✅     |
| 2     | `parallel/` : rendu local séquentiel / `ThreadPoolExecutor` / `Pool` + benchmark (GIL)                                                                   | ✅     |
| 3     | Protocole TCP (préfixe de longueur, boucles send/recv) + file de tâches (`Condition`)                                                                    | ✅     |
| 4     | Coordinateur multi-clients (threads) + worker (Pool) + client : rendu distribué = rendu séquentiel ; tuiles rendues à la file si un worker se déconnecte | ✅     |
| 5     | Heartbeats UDP (worker figé), compteur partagé `Value` ; lanceur de démo (`Process`, `Queue`, `terminate`) avec panne simulée                            | ✅     |
| 6     | Tableau de bord web en direct (asyncio) : image qui se construit, tuiles colorées par worker ; client asyncio multi-étudiants                            | ✅     |
| 7     | Finitions : relecture (docstrings, imports, fonctions courtes), limites, plan de présentation                                                            | ✅     |

## 5. Notions du cours utilisées (mis à jour à chaque étape)

| Notion                                                                                    | Fichier                                               | Étape |
| ----------------------------------------------------------------------------------------- | ----------------------------------------------------- | ----- |
| Calcul CPU-bound, découpage en tâches indépendantes (parallélisme de données, SPMD)       | `render/tiles.py`, `render/renderer.py`               | 1     |
| Pool de threads `ThreadPoolExecutor.map`                                                  | `parallel/local_render.py`                            | 2     |
| Pool de processus `Pool.starmap`                                                          | `parallel/local_render.py`                            | 2     |
| GIL : threads inefficaces pour le calcul CPU                                              | `parallel/benchmark.py`                               | 2     |
| Sérialisation `pickle` entre processus (coût de l'IPC)                                    | `parallel/local_render.py`                            | 2     |
| Bloc `if __name__ == "__main__"`                                                          | `parallel/benchmark.py`                               | 2     |
| TCP est un flux : boucles `send` / `recv`, `recv` vide = déconnexion                      | `common/protocol.py`                                  | 3     |
| Protocole applicatif (en-tête JSON + données binaires, sans `pickle`)                     | `common/protocol.py`                                  | 3     |
| `Condition` : `wait`, `notify_all`, `wait_for`, boucle `while`                            | `coordinator/task_queue.py`                           | 3     |
| Producteur / consommateur, file bornée, équité et famine                                  | `coordinator/task_queue.py`                           | 3     |
| Sockets TCP : `socket`, `bind`, `listen`, `accept`, `connect`, `SO_REUSEADDR`, `shutdown` | `coordinator/server.py`, `worker/worker_node.py`      | 4     |
| Serveur concurrent veilleur / exécutants                                                  | `coordinator/server.py`                               | 4     |
| Thread par héritage (`run`), thread démon                                                 | `coordinator/server.py`                               | 4     |
| Thread par instanciation (`target=`), `start` / `join`, arrêt par variable partagée       | `coordinator/worker_session.py`                       | 4     |
| `Semaphore(k)` : au plus k tuiles en cours par worker                                     | `coordinator/worker_session.py`                       | 4     |
| `Lock` + `with`, section critique, `+=` non atomique                                      | `coordinator/registry.py`, `coordinator/jobs.py`      | 4     |
| `Condition` : attendre qu'une image soit complète                                         | `coordinator/jobs.py`                                 | 4     |
| Interblocage évité : jamais deux verrous à la fois                                        | `coordinator/worker_session.py`                       | 4     |
| Pool de processus dans un nœud distant                                                    | `worker/worker_node.py`                               | 4     |
| Tolérance aux pannes (déconnexion d'un worker)                                            | `coordinator/worker_session.py`                       | 4     |
| Sockets UDP : `SOCK_DGRAM`, `sendto`, `recvfrom` ; choix TCP ou UDP                       | `worker/heartbeat.py`, `coordinator/heartbeat.py`     | 5     |
| Détection de panne par délai, horloge locale (pas d'horloge globale)                      | `coordinator/heartbeat.py`, `coordinator/registry.py` | 5     |
| Mémoire partagée entre processus : `Value` + `get_lock()`                                 | `worker/worker_node.py`                               | 5     |
| `Process`, `start`, `join`, `terminate`, `is_alive`                                       | `demo/launcher.py`                                    | 5     |
| `multiprocessing.Queue` : messages entre processus                                        | `demo/launcher.py`                                    | 5     |
| Coroutines `async def` / `await`, boucle d'événements, `asyncio.run`                      | `dashboard/server.py`, `common/async_protocol.py`     | 6     |
| `asyncio.gather`, `create_task`, `asyncio.sleep` non bloquant                             | `dashboard/server.py`, `client/multi_submit.py`       | 6     |
| `asyncio.wait_for` (délai), `gather(return_exceptions=True)`                              | `dashboard/server.py`, `client/multi_submit.py`       | 6     |
| `asyncio.Queue` : `put`, `get`, `task_done`, `join`, signal de fin `None`                 | `client/multi_submit.py`                              | 6     |
| Serveur réseau asyncio (`start_server`, `open_connection`)                                | `dashboard/server.py`                                 | 6     |
| Équité entre étudiants, observée en conditions réelles                                    | `client/multi_submit.py`                              | 6     |

## 6. Utilisation

```bash
python -m render.cli --scene scenes/demo.json --frame 0 --out out/frame0.png
python -m render.cli --frame 0 --width 640 --height 360       # plus lourd
python -m parallel.benchmark                                   # étape 2 : séquentiel / threads / processus
python -m parallel.benchmark --width 640 --height 360 --workers 2 4 8 --tiles 8 32 128
python -m pytest -q

# Étape 4 : rendu distribué (4 terminaux)
python -m coordinator.server                       # terminal 1
python -m worker.worker_node --id pc1 --procs 2    # terminal 2
python -m worker.worker_node --id pc2 --procs 2    # terminal 3
python -m client.submit --count 4 --samples 2      # terminal 4 : images dans out/
```

```bash
# Étape 5 : toute la ferme en une commande, avec un worker tué après 3 secondes
python -m demo.launcher --workers 3 --crash-after 3
python -m demo.launcher --workers 4 --crash-after 0      # sans panne
```

```bash
# Étape 6 : tableau de bord et plusieurs étudiants en même temps
python -m dashboard.server            # puis ouvrir http://127.0.0.1:8080 dans un navigateur
python -m client.multi_submit         # 3 étudiants : 4, 1 et 1 image(s)
```

Sur plusieurs PC : `python -m coordinator.server --host 0.0.0.0` sur le PC coordinateur, puis
`--host <IP du coordinateur>` pour les workers et le client. Par défaut le coordinateur n'écoute
que sur `127.0.0.1` : aucune autre machine ne peut s'y connecter.

## 7. Notions du cours volontairement non utilisées

| Notion                 | Pourquoi elle n'est pas dans le projet                                                                                                                              |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `RLock`                | Aucune méthode protégée par un verrou n'en appelle une autre protégée par le même verrou. Un `Lock` simple suffit, et il signale plus tôt une erreur de conception. |
| `Barrier`              | Les tuiles sont indépendantes : aucun moment où tous les threads doivent s'attendre avant de continuer.                                                             |
| `Pipe`                 | Les échanges entre processus d'un même PC passent par le `Pool` et une `Queue` ; entre PC, par des sockets.                                                         |
| `Manager`              | Le seul état partagé entre processus est un entier : `Value` suffit, sans processus serveur supplémentaire.                                                         |
| `threading.local`      | Chaque thread reçoit ses données en paramètre ; rien à ranger « par thread ».                                                                                       |
| `pickle` sur le réseau | Écarté pour la sécurité (voir section 2) ; remplacé par JSON + octets bruts.                                                                                        |

## 8. Limites connues et améliorations possibles

- **Pas d'authentification ni de chiffrement.** Sur le réseau, un PC peut se déclarer worker et renvoyer de faux pixels,
  ou consulter les images en cours. Amélioration : mot de passe partagé à l'inscription, TLS.
- **Le coordinateur est un point unique de défaillance.** S'il s'arrête, les rendus en cours sont perdus.
  Amélioration : sauvegarde de l'état sur disque, coordinateur de secours.
- **Une tuile impossible à rendre tournerait sans fin** d'un worker à l'autre. Amélioration : compteur d'essais par tuile.

- **Moteur de rendu de démonstration** (sphères et sol). Amélioration : confier les tuiles à Blender en ligne de commande.
- **Accélération limitée sur un seul PC** (environ 2,2× sur 4 cœurs physiques) : le gain vient surtout de l'ajout de machines.
- **Pas d'assemblage vidéo** : le système produit des images PNG numérotées.
