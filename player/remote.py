"""Remote control of the desktop app over the session D-Bus (private to this user), used by
the phone server: one method, Call(name, json args) -> json reply."""
import json

from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, method

BUS_NAME = "io.github.facundoifleitas.Vostighard"
OBJECT_PATH = "/io/github/facundoifleitas/Vostighard"
INTERFACE = "io.github.facundoifleitas.Vostighard.Remote"
ERROR = "io.github.facundoifleitas.Vostighard.Error"


class RemoteInterface(ServiceInterface):
    def __init__(self, handler):
        super().__init__(INTERFACE)
        self.handler = handler   # async (name, args dict) -> reply dict

    @method()
    async def Call(self, name: "s", args: "s") -> "s":
        try:
            reply = await self.handler(name, json.loads(args or "{}"))
        except ValueError as e:   # a command that cannot be done; its text is shown on the phone
            raise DBusError(ERROR, str(e))
        return json.dumps(reply)
