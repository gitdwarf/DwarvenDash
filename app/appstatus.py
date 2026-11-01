"""
App status: is each of a user's app instances actually listening?

One job: for one user, which of their provisioned apps accept a
connection on their private loopback port right now. "Listening" is the
honest test for a web app, a process can exist and still not serve.
Ports come from the port map for that user, never from a request.
"""

import socket

import appprovision

TIMEOUT_SECONDS = 0.3


def is_listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_SECONDS):
            return True
    except OSError:
        return False


def instance_status(username):
    """{app: bool} for every app this user has an instance of."""
    status = {}
    for app in appprovision.list_port_mapped_apps():
        port = appprovision.load_port_map(app).get(username)
        if port:
            status[app] = is_listening(port)
    return status
