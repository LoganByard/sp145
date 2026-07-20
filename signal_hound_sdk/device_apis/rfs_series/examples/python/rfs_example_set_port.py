# -*- coding: utf-8 -*-

# This example connects to an RFS switch and sets the port.

from rfsdevice.rfs_api import *

# 0 for Linux
# 1 for Windows
DEFAULT_SERIAL_PORT = 0

def rfs_example_set_port():
    # Change this from default to actual port number (see README for details)
    serial_port = DEFAULT_SERIAL_PORT;

    # Convenience function to quickly set port
    rfs_quick_set_port(serial_port, 1)

    # For greater speed when switching ports repeatedly    

    # Open device
    handle = rfs_open_device(serial_port)["device"]

    # Set to RF port 1, 2, 3
    rfs_set_port(handle, 1)
    rfs_set_port(handle, 2)
    rfs_set_port(handle, 3)

    # Done with device
    rfs_close_device(handle)


if __name__ == "__main__":
    rfs_example_set_port()
