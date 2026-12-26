class Memory:
    """Stands in for a registry."""

    def __init__(self) -> None:
        self.content: dict[str, bytes] = {}

    def pull(self, tag: str) -> bytes | None:
        return self.content.get(tag)

    def push(self, tag: str, content: bytes) -> None:
        self.content[tag] = content
