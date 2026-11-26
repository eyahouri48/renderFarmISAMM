"""Serveur TCP du coordinateur : architecture « veilleur / exécutants ».

    python -m coordinator.server                  # écoute sur 127.0.0.1 (ce PC seulement)
    python -m coordinator.server --host 0.0.0.0   # accepte aussi les autres PC du réseau
"""
from __future__ import annotations

import argparse
import logging
import socket
import threading
import time

import config
from common.protocol import ConnectionClosed, ProtocolError, recv_msg, send_msg
from coordinator.client_session import serve_client
from coordinator.heartbeat import HeartbeatMonitor
from coordinator.monitor_session import serve_monitor
from coordinator.registry import JobRegistry, State, WorkerInfo, WorkerRegistry
from coordinator.task_queue import TaskQueue
from coordinator.worker_session import WorkerSession

log = logging.getLogger("coordinateur")


class ConnectionHandler(threading.Thread):
    """Thread exécutant : sert une connexion (un worker ou un client) puis se termine."""

    def __init__(self, sock: socket.socket, address: tuple[str, int], state: State) -> None:
        super().__init__(daemon=True)
        self._sock = sock
        self._ip = address[0]
        self._address = f"{address[0]}:{address[1]}"
        self._state = state

    def run(self) -> None:
        """Lit le premier message pour savoir qui se connecte, puis sert cette connexion."""
        try:
            self._sock.settimeout(config.FIRST_MESSAGE_TIMEOUT)  # doit se présenter vite
            header, _ = recv_msg(self._sock)
            self._sock.settimeout(None)
            if header["type"] == "REGISTER":
                self._serve_worker(header)
            elif header["type"] == "SUBMIT":
                serve_client(self._sock, header, self._state)
            elif header["type"] == "STATUS":
                serve_monitor(self._sock, header, self._state)
            else:
                send_msg(self._sock, {"type": "ERROR", "message": "premier message inconnu"})
        except (ConnectionClosed, ProtocolError, OSError, RuntimeError) as exc:
            log.info("connexion %s terminée (%s)", self._address, exc)
        finally:
            self._sock.close()

    def _serve_worker(self, header: dict) -> None:
        """Inscrit le worker, le sert jusqu'à sa déconnexion, puis le retire du registre."""
        worker_id = str(header.get("worker_id", ""))[:32]
        cpus = header.get("cpus", 1)
        cpus = min(max(cpus, 1), config.MAX_WORKER_SLOTS) if isinstance(cpus, int) else 1
        info = WorkerInfo(worker_id, self._ip, cpus, self._sock)
        if not worker_id or not self._state.workers.add(info):
            send_msg(self._sock, {"type": "ERROR", "message": "identifiant absent ou déjà pris"})
            return
        log.info("worker %s inscrit (%s, %d processus)", worker_id, self._address, cpus)
        try:
            WorkerSession(self._sock, worker_id, cpus, self._state).run()
        finally:
            self._state.workers.remove(worker_id)


class Coordinator:
    """Le serveur : socket d'écoute, thread veilleur, moniteur de heartbeats, état partagé."""
    def __init__(self, host: str = config.COORD_HOST, port: int = config.COORD_TCP_PORT) -> None:
        self.state = State(TaskQueue(config.TASK_QUEUE_CAPACITY), JobRegistry(), WorkerRegistry())
        self._running = False
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind((host, port))
        self._server.listen(16)
        self._server.settimeout(0.5)  # accept se réveille pour retester l'arrêt
        self.host, self.port = self._server.getsockname()
        self._watcher = threading.Thread(target=self._accept_loop, name="veilleur")
        self._monitor = HeartbeatMonitor(self.host, self.port, self.state.workers)

    def start(self) -> None:
        """Lance le thread veilleur et le moniteur de heartbeats."""
        self._running = True
        self._watcher.start()
        self._monitor.start()
        log.info("coordinateur en écoute sur %s:%d", self.host, self.port)

    def _accept_loop(self) -> None:
        """Thread veilleur : attend les connexions et crée un exécutant pour chacune."""
        while self._running:
            try:
                sock, address = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break  # socket d'écoute fermée
            ConnectionHandler(sock, address, self.state).start()

    def stop(self) -> None:
        """Arrête proprement tous les threads du serveur."""
        self._running = False
        self._monitor.stop()
        self._watcher.join()
        self._server.close()
        self.state.queue.close()  # réveille les threads bloqués sur la file


def main() -> None:
    parser = argparse.ArgumentParser(description="Coordinateur RenderFarm")
    parser.add_argument("--host", default=config.COORD_HOST)
    parser.add_argument("--port", type=int, default=config.COORD_TCP_PORT)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    coordinator = Coordinator(args.host, args.port)
    coordinator.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("arrêt demandé")
        coordinator.stop()


if __name__ == "__main__":
    main()
