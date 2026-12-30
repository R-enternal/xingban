from functools import lru_cache
from pathlib import Path

PRODUCT_NAME_PATH = Path(__file__).resolve().with_name("product-name.txt")


@lru_cache(maxsize=1)
def load_product_name() -> str:
    try:
        name = PRODUCT_NAME_PATH.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        raise RuntimeError("无法读取项目根目录的 product-name.txt，请检查文件和 UTF-8 编码。") from None
    if not name or len(name) > 60 or not name.isprintable():
        raise RuntimeError("product-name.txt 须包含一行 1–60 个可见字符。")
    return name
