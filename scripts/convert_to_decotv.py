#!/usr/bin/env python3
"""
将 monitor.py 生成的 docs/data/latest.json 转换为 DecoTV 配置格式。
默认输出 Base58 编码的 .b58 文件；可通过 --output 同时输出普通 JSON。
"""

import argparse
import json
import re
import sys
from urllib.parse import urlparse

DEFAULT_INPUT = "docs/data/latest.json"
DEFAULT_OUTPUT = ""
DEFAULT_OUTPUT_B58 = "docs/data/decotv.b58"
CACHE_TIME = 7200

# Base58 字母表（与比特币地址相同）
BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def error(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)


def base58_encode(data: bytes) -> str:
    """将字节数据进行 Base58 编码。"""
    num = int.from_bytes(data, "big")
    if num == 0:
        return BASE58_ALPHABET[0]
    encoded = []
    while num > 0:
        num, rem = divmod(num, 58)
        encoded.append(BASE58_ALPHABET[rem])
    leading = len(data) - len(data.lstrip(b"\x00"))
    return "1" * leading + "".join(reversed(encoded))


def is_valid_api(url: str) -> bool:
    """API 必须以 http:// 或 https:// 开头。"""
    if not isinstance(url, str):
        return False
    return url.startswith("http://") or url.startswith("https://")


def is_online(resource: dict) -> bool:
    """默认保留在线站点；health 不存在时保留。"""
    health = resource.get("health")
    if not isinstance(health, dict):
        return True
    return bool(health.get("is_alive", False))


def extract_detail(resource: dict) -> str:
    """按优先级获取站点首页 URL。"""
    for key in ("link", "url", "source_url", "detail"):
        value = resource.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def domain_to_key(netloc: str) -> str:
    """将域名转换为 DecoTV key 的合法后缀。"""
    netloc = netloc.split(":")[0]
    if netloc.lower().startswith("www."):
        netloc = netloc[4:]
    key = re.sub(r"[^a-z0-9_]+", "_", netloc.lower()).strip("_")
    return key or "unknown"


def generate_key_from_api(api_url: str) -> str:
    """从 API URL 的域名生成 key。"""
    try:
        parsed = urlparse(api_url)
        netloc = parsed.netloc
        if not netloc:
            netloc = api_url.split("/")[2]
    except Exception:
        netloc = "unknown"
    return f"ziyuan_{domain_to_key(netloc)}"


def make_unique_key(base_key: str, existing: set) -> str:
    """确保 key 唯一；重复时追加序号。"""
    if base_key not in existing:
        return base_key
    counter = 1
    while True:
        candidate = f"{base_key}_{counter}"
        if candidate not in existing:
            return candidate
        counter += 1


def build_decotv_site(resource: dict, existing_keys: set) -> tuple[str, dict] | None:
    """将单个资源站转换为 DecoTV 的 api_site 条目。"""
    if not isinstance(resource, dict):
        return None

    api = resource.get("api", "")
    if not is_valid_api(api):
        return None

    raw_id = resource.get("id")
    if raw_id is not None:
        base_key = f"ziyuan_{raw_id}"
    else:
        base_key = generate_key_from_api(api)

    key = make_unique_key(base_key, existing_keys)

    name = resource.get("name", "")
    if not isinstance(name, str) or not name.strip():
        name = key
    else:
        name = name.strip()

    detail = extract_detail(resource)

    return key, {
        "api": api,
        "name": name,
        "detail": detail,
    }


def convert(input_path: str, include_offline: bool) -> dict:
    """读取 latest.json 并转换为 DecoTV 格式。"""
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        error(f"输入文件不存在: {input_path}")
        raise
    except json.JSONDecodeError as e:
        error(f"输入文件 JSON 解析失败: {e}")
        raise
    except Exception as e:
        error(f"读取输入文件失败: {e}")
        raise

    if not isinstance(data, dict):
        raise ValueError("latest.json 根对象必须是字典")

    resources = data.get("resources", [])
    if not isinstance(resources, list):
        raise ValueError("latest.json 中的 resources 必须是数组")

    api_site: dict[str, dict] = {}

    for resource in resources:
        if not isinstance(resource, dict):
            continue

        if not include_offline and not is_online(resource):
            continue

        result = build_decotv_site(resource, set(api_site.keys()))
        if result is None:
            continue

        key, site = result
        api_site[key] = site

    return {
        "cache_time": CACHE_TIME,
        "api_site": api_site,
        "custom_category": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="将 latest.json 转换为 DecoTV 配置格式"
    )
    parser.add_argument(
        "--input",
        default=DEFAULT_INPUT,
        help=f"输入文件路径 (默认: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="普通 JSON 输出文件路径（可选，默认不输出）",
    )
    parser.add_argument(
        "--output-b58",
        default=DEFAULT_OUTPUT_B58,
        help=f"Base58 编码输出文件路径 (默认: {DEFAULT_OUTPUT_B58})",
    )
    parser.add_argument(
        "--include-offline",
        action="store_true",
        help="保留离线站点（默认只保留在线站点）",
    )

    args = parser.parse_args()

    if not args.output and not args.output_b58:
        error("至少需要指定 --output 或 --output-b58 之一")
        return 1

    try:
        output = convert(args.input, args.include_offline)
    except Exception:
        return 1

    import os

    if args.output:
        try:
            os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(output, f, ensure_ascii=False, indent=2)
                f.write("\n")
            print(f"[INFO] DecoTV 配置已生成: {args.output}")
        except Exception as e:
            error(f"写入输出文件失败: {e}")
            return 1

    if args.output_b58:
        try:
            os.makedirs(os.path.dirname(args.output_b58) or ".", exist_ok=True)
            # 使用紧凑 JSON 减小 Base58 编码后体积
            json_bytes = json.dumps(output, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            with open(args.output_b58, "w", encoding="utf-8") as f:
                # DecoTV 会直接解码整个响应字符串，末尾换行会导致 Base58 解码失败。
                f.write(base58_encode(json_bytes))
            print(f"[INFO] Base58 配置已生成: {args.output_b58}")
        except Exception as e:
            error(f"写入 Base58 输出文件失败: {e}")
            return 1

    print(f"[INFO] 共 {len(output['api_site'])} 个站点")
    return 0


if __name__ == "__main__":
    sys.exit(main())
