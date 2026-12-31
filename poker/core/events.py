import inspect


class EventBus(object):
    """Lightweight publish/subscribe bus supporting sync and async listeners."""

    def __init__(self):
        self._listeners = []

    def subscribe(self, listener):
        if listener not in self._listeners:
            self._listeners.append(listener)
        return listener

    def unsubscribe(self, listener):
        if listener in self._listeners:
            self._listeners.remove(listener)

    def emit(self, event):
        """Synchronously notify all non-async listeners."""
        for listener in list(self._listeners):
            if not inspect.iscoroutinefunction(listener):
                listener(event)

    async def emit_async(self, event):
        """Notify both sync and async listeners without blocking."""
        for listener in list(self._listeners):
            if inspect.iscoroutinefunction(listener):
                await listener(event)
            else:
                listener(event)


def make_event(event_type, **payload):
    """Create a JSON-serializable domain event dictionary."""
    event = {"type": event_type}
    event.update(payload)
    return event
