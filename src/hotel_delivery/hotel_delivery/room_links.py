"""Prints the page address for every room and the staff page, for setting up the tablets."""
import socket

from hotel_layout import ROOT, layout

from .access import Access
from .gateway_node import port


def address():
    """This computer's address on the local network. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main():
    access = Access(ROOT / "config" / "access.local.yaml", sorted(layout()["rooms"]))
    here = f"http://{address()}:{port()}"
    for room, link in access.links(here).items():
        print(f"Room {room}   {link}")
    print(f"Staff      {here}/staff   passcode {access.passcode}")


if __name__ == "__main__":
    main()
