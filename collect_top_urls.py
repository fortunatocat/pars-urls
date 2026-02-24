import argparse
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Set, Tuple

import requests
from dotenv import load_dotenv


def read_non_empty_lines(path: Path) -> List[str]:
    with path.open("r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def read_mask(path: Path) -> str:
    if not path.exists():
        return ""
    lines = read_non_empty_lines(path)
    return lines[0] if lines else ""


def read_processed_keys(output_path: Path) -> Set[str]:
    if not output_path.exists():
        return set()

    processed: Set[str] = set()
    with output_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            key = row[0].strip()
            if not key or key == "key":
                continue
            processed.add(key)
    return processed


def unique_preserve_order(items: List[str]) -> List[str]:
    seen: Set[str] = set()
    result: List[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def build_request_params(api_key: str, user_id: str) -> Dict[str, str]:
    params: Dict[str, str] = {
        "key": api_key,
        "user": user_id,
        "groupby": "10",
    }

    # Endpoint-specific options: include only what user provided in .env.
    env_to_param = [
        ("XMLRIVER_LR", "lr"),
        ("XMLRIVER_LANGUAGE", "lr"),
        ("XMLRIVER_COUNTRY_ID", "country"),
        ("XMLRIVER_LOC_ID", "loc"),
        ("XMLRIVER_DOMAIN_ID", "domain"),
        ("XMLRIVER_DEVICE", "device"),
    ]
    for env_name, param_name in env_to_param:
        value = os.getenv(env_name, "").strip()
        if value and param_name not in params:
            params[param_name] = value

    return params


def parse_top_urls(xml_text: str, top_n: int = 10) -> List[str]:
    root = ET.fromstring(xml_text)
    error_node = root.find(".//error")
    if error_node is not None:
        code = error_node.attrib.get("code", "unknown")
        message = (error_node.text or "").strip() or "Unknown API error"
        raise RuntimeError(f"XMLRiver error (code={code}): {message}")

    urls: List[str] = []

    for doc in root.findall(".//doc"):
        url_node = doc.find("url")
        if url_node is None or not url_node.text:
            continue
        url = url_node.text.strip()
        if not url:
            continue
        urls.append(url)
        if len(urls) >= top_n:
            break

    return urls


def ask_threads_count() -> int:
    while True:
        value = input("Сколько потоков использовать? (1-10): ").strip()
        try:
            threads = int(value)
        except ValueError:
            print("Введите целое число от 1 до 10.")
            continue
        if 1 <= threads <= 10:
            return threads
        print("Количество потоков должно быть от 1 до 10.")


def fetch_top_for_key(
    progress_idx: int,
    total: int,
    key: str,
    mask: str,
    base_url: str,
    base_params: Dict[str, str],
    delay: float,
) -> List[str]:
    query = f"{mask} {key}".strip() if mask else key
    params = dict(base_params)
    params["query"] = query

    if delay > 0:
        time.sleep(delay)

    response = requests.get(
        base_url,
        params=params,
        timeout=30,
        headers={"User-Agent": "xmlriver-parser/1.0"},
    )
    response.raise_for_status()

    top_urls = parse_top_urls(response.text, top_n=10)
    print(f"[{progress_idx}/{total}] Parsed: {key} -> {len(top_urls)} urls")
    return [key] + top_urls + [""] * (10 - len(top_urls))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect top URLs from XMLRiver for queries built as: mask + key."
    )
    parser.add_argument("--keys", default="keys.txt", help="Path to keys file")
    parser.add_argument("--mask", default="mask.txt", help="Path to mask file")
    parser.add_argument("--output", default="top_urls.csv", help="Path to output CSV file")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.15,
        help="Delay between requests in seconds",
    )
    args = parser.parse_args()

    load_dotenv()

    api_key = os.getenv("XMLRIVER_API_KEY", "").strip()
    user_id = os.getenv("XMLRIVER_USER_ID", "").strip()
    base_url = os.getenv("XMLRIVER_BASE_URL", "https://xmlriver.com/search/xml").strip()

    if not api_key or not user_id:
        raise SystemExit(
            "Missing XMLRIVER_API_KEY or XMLRIVER_USER_ID in .env file."
        )

    keys_path = Path(args.keys)
    mask_path = Path(args.mask)
    output_path = Path(args.output)
    errors_path = output_path.with_name("parse_errors.log")

    keys = read_non_empty_lines(keys_path)
    if not keys:
        raise SystemExit("keys.txt is empty.")

    unique_keys = unique_preserve_order(keys)
    duplicated_count = len(keys) - len(unique_keys)
    if duplicated_count:
        print(f"Skipped duplicate keys in keys.txt: {duplicated_count}")

    mask = read_mask(mask_path)
    if mask:
        print(f"Using mask: {mask}")
    else:
        print("mask.txt is empty or missing. Parsing by key only.")

    threads = ask_threads_count()
    print(f"Запуск с количеством потоков: {threads}")

    header = ["key"] + [f"url_{i}" for i in range(1, 11)]
    processed_keys = read_processed_keys(output_path)
    pending_keys = [key for key in unique_keys if key not in processed_keys]
    if not pending_keys:
        print("All keys are already processed. Nothing to do.")
        return

    print(
        f"Total keys: {len(unique_keys)}, already processed: {len(processed_keys)}, "
        f"to process now: {len(pending_keys)}"
    )

    errors: List[str] = []
    base_params = build_request_params(api_key, user_id)

    file_exists = output_path.exists() and output_path.stat().st_size > 0
    with output_path.open("a", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(header)
            f.flush()

        total = len(pending_keys)
        processed_now = 0
        for batch_start in range(0, total, threads):
            batch_keys = pending_keys[batch_start : batch_start + threads]
            batch_results: List[Tuple[int, List[str]]] = []
            with ThreadPoolExecutor(max_workers=threads) as executor:
                future_to_meta: Dict[object, Tuple[int, str, int]] = {}
                for in_batch_idx, key in enumerate(batch_keys):
                    progress_idx = batch_start + in_batch_idx + 1
                    future = executor.submit(
                        fetch_top_for_key,
                        progress_idx,
                        total,
                        key,
                        mask,
                        base_url,
                        base_params,
                        args.delay,
                    )
                    future_to_meta[future] = (progress_idx, key, in_batch_idx)

                for future in as_completed(future_to_meta):
                    progress_idx, key, in_batch_idx = future_to_meta[future]
                    try:
                        row = future.result()
                        batch_results.append((in_batch_idx, row))
                    except Exception as exc:
                        errors.append(f"#{progress_idx} {key}: {exc}")

            batch_results.sort(key=lambda item: item[0])
            for _, row in batch_results:
                writer.writerow(row)
                processed_now += 1
            f.flush()
            print(f"Saved batch: {batch_start + 1}-{batch_start + len(batch_keys)}")

    print(f"Done. Saved to: {output_path.resolve()}")

    if errors:
        with errors_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(errors))
            f.write("\n")
        print(f"Completed with {len(errors)} errors. See: {errors_path.resolve()}")
    else:
        print(f"Successfully processed: {processed_now} keys.")


if __name__ == "__main__":
    main()
