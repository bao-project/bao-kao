"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

labgrid resource and driver for the flash image of a fake board
(src/lab/fakeboard/fakeboard.py). Loaded through the environment's
``imports`` list.
"""

import urllib.request

import attr
from labgrid.driver.common import Driver
from labgrid.factory import target_factory
from labgrid.resource.common import Resource
from labgrid.step import step
from labgrid.util.proxy import proxymanager


@target_factory.reg_resource
@attr.s(eq=False)
class FakeBoardStorage(Resource):
    """Flash image of a fake board, written through its control endpoint.

    Args:
        url (str): control URL that accepts the image with a PUT
    """
    url = attr.ib(validator=attr.validators.instance_of(str))


@target_factory.reg_driver
@attr.s(eq=False)
class FakeBoardStorageDriver(Driver):
    """Write images to a FakeBoardStorage, mirroring USBStorageDriver.write_image."""
    bindings = {"storage": {"FakeBoardStorage"}}

    image = attr.ib(default=None)

    def on_activate(self):
        # tunnels through the exporter host when the resource requires a proxy
        self._url = proxymanager.get_url(self.storage.url, default_port=80)  # pylint: disable=no-member,attribute-defined-outside-init

    def on_deactivate(self):
        pass

    @Driver.check_active
    @step(args=["filename"])
    def write_image(self, filename=None, **_kwargs):
        """Upload the image to the fake board's flash."""
        if filename is None and self.image is not None:
            filename = self.target.env.config.get_image_path(self.image)
        assert filename, "write_image requires a filename"
        with open(filename, "rb") as image:
            data = image.read()
        request = urllib.request.Request(self._url, data=data, method="PUT")
        with urllib.request.urlopen(request, timeout=120) as response:
            response.read()
