"""Zero-dependency PNG reader/writer and transforms (stdlib only)."""
from .png import (  # noqa: F401
    PNG_SIGNATURE,
    Image,
    PngError,
    decode_png,
    encode_png,
    paeth_predictor,
    read_png,
    write_png,
)

__version__ = "1.0.0"
