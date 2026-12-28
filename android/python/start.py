"""Starts the app on the phone. MainActivity.java calls it and opens the page when serve() is ready."""

import socket
import threading
from pathlib import Path

import uvicorn

import app as server

PORT = 8347  # always the same, because the browser keeps the learner's stars for this address


def serve(models: str) -> str:
    """Starts the server and returns the address of the page. The models load in the background."""
    listener = socket.create_server(("127.0.0.1", PORT))  # fails here, and not later, if another app has the port
    server.coach.message = "Loading the speech models."  # they came with the app
    server.coach.load = lambda: load(Path(models))
    config = uvicorn.Config(server.app, access_log=False)
    threading.Thread(target=uvicorn.Server(config).run, args=[[listener]], daemon=True).start()
    return f"http://127.0.0.1:{PORT}/"


def load(models: Path) -> None:
    try:
        import phone  # slow to import

        server.coach.recogniser, server.coach.voice = phone.Recogniser(models), phone.Voice(models)
        server.coach.state, server.coach.message = "ready", ""
    except Exception as error:
        server.log.exception("Could not load the speech models")
        server.coach.state = "error"
        server.coach.message = (
            "The speech models could not be loaded. Close all apps completely, also this one, and open it again. "
            f"If that does not help, check that the phone has 500 MB of free space, and install the app again. ({type(error).__name__})"
        )
