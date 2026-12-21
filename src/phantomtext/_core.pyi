"""Type stubs for the Rust scanning kernel (``rust/src/lib.rs``)."""

KERNEL_VERSION: str
UNICODE_VERSION: str

def is_plain_ascii(text: str) -> bool: ...
def scan(text: str) -> list[tuple[str, str, int, int, int, int, int]]: ...
