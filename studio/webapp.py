"""Studio HTTP server lifecycle and single-instance ownership."""
import logging
from http.server import ThreadingHTTPServer
from .exports import ExportQueue
from .youtube import YouTubeAccount
from .instagram import InstagramAccount
from .facebook_oauth import FacebookOAuth
from .scheduler import Scheduler
from .http_routes import create_handler,APP_VERSION

LOGGER=logging.getLogger("tienghansoeasy.http")


def create_server(service,host="127.0.0.1",port=8765):
    export_queue=ExportQueue(service)
    facebook_oauth=FacebookOAuth(service.root)
    youtube=YouTubeAccount(service.root)
    instagram=InstagramAccount(service.root)
    Handler=create_handler(service,export_queue,facebook_oauth,youtube,instagram)
    class LocalServer(ThreadingHTTPServer):
        allow_reuse_address = False
        daemon_threads = True

        def server_bind(self):
            import socket
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

        def handle_error(self, request, client_address):
            LOGGER.exception("HTTP handler crashed for %s", client_address[0])

    server=LocalServer((host, port), Handler)
    server.export_queue=export_queue
    return server


def serve_data(root, host="127.0.0.1", port=8765, on_ready=None):
    """Acquire instance ownership before opening or migrating its database."""
    from pathlib import Path
    from .instance_lock import instance_lock
    from .service import Service
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=True)
    with instance_lock(root / "studio.instance.lock"):
        _serve_locked(Service(root),host,port,on_ready)


def serve(service, host="127.0.0.1", port=8765, on_ready=None):
    from .instance_lock import instance_lock
    with instance_lock(service.root / "studio.instance.lock"):
        _serve_locked(service, host, port, on_ready)


def _serve_locked(service, host, port, on_ready):
    server = create_server(service, host, port)
    scheduler = Scheduler(service.store)
    service.store.recover_incomplete_runs()
    try:
        server.export_queue.recover_autopilot()
        scheduler.start()
        LOGGER.info("Studio server bound to %s:%s", *server.server_address)
        if on_ready:
            on_ready(server.server_address)
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        scheduler.stop()
        server.server_close()
