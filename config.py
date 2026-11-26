"""Constantes du projet (aucune variable modifiable ici)."""

COORD_HOST = "127.0.0.1"   # à remplacer par l'IP du coordinateur pour une démo sur plusieurs PC
COORD_TCP_PORT = 50000     # tâches et résultats en TCP (port libre, > 1023)
# Les heartbeats utilisent le même numéro de port, mais en UDP : les ports TCP et UDP
# sont deux espaces séparés, donc il n'y a pas de conflit.

HEARTBEAT_PERIOD = 2.0     # secondes entre deux battements de cœur d'un worker
HEARTBEAT_TIMEOUT = 6.0    # sans battement pendant ce délai, le worker est déclaré en panne
TILE_TIMEOUT = 120.0       # secondes : une tuile non rendue après ce délai est remise dans la file

TILE_SIZE = 32             # côté d'une tuile, en pixels
TASK_QUEUE_CAPACITY = 500  # nombre maximal de tuiles en attente dans la file

MAX_HEADER_BYTES = 1024 * 1024        # 1 Mo : en-tête JSON maximal accepté
MAX_PAYLOAD_BYTES = 64 * 1024 * 1024  # 64 Mo : données binaires maximales acceptées

# Limites imposées aux demandes des clients (on ne fait pas confiance au réseau)
MAX_IMAGE_SIDE = 4096      # largeur et hauteur maximales d'une image
MAX_FRAMES = 500           # nombre maximal d'images par travail
KEPT_FRAMES = 24           # images finies gardées par job pour les vignettes du tableau de bord
MAX_WORKER_SLOTS = 64      # nombre maximal de tuiles envoyées en même temps à un worker
FIRST_MESSAGE_TIMEOUT = 10.0  # secondes laissées à une connexion pour se présenter
