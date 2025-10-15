#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Retranslate Tours JSON (except English)
--------------------------------------
- Input:  translations_export_2025_01_15.json  (same structure as uploaded)
- Output: translations_retranslated_2025.json  (UTF-8)
- Keeps English entries unchanged.
- Retranslates FR, ES, IT, PT, ZH from EN, preserving HTML tags and structure.
- Safe to run in Google Colab or locally (Python 3.10+ recommended).

Usage (Colab):
1) Upload your original JSON to the Colab runtime (left sidebar ➜ Files)
2) Run:
   !pip -q install argostranslate==1.9.0 beautifulsoup4==4.12.3 lxml==5.2.2
   python retranslate_tours.py --input /content/translations_export_2025_01_15.json --output /content/translations_retranslated_2025.json
3) Download the generated JSON from the Files pane.

Note: The script will auto-download Argos Translate models for en→{fr, es, it, pt, zh}.

Author: ChatGPT
"""
import json
import argparse
import re
from copy import deepcopy
from typing import Dict, Any, List, Optional

# HTML handling
from bs4 import BeautifulSoup, NavigableString

# Argos Translate for offline MT (downloads models at runtime)
import argostranslate.package
import argostranslate.translate

TARGET_LOCALES = ["fr", "es", "it", "pt", "zh"]
SOURCE_LOCALE = "en"

# Map Argos language codes
LANG_CODE_MAP = {
    "en": "en",
    "fr": "fr",
    "es": "es",
    "it": "it",
    "pt": "pt",
    "zh": "zh",
}

def install_argos_models():
    """Download and install Argos Translate models for EN→FR/ES/IT/PT/ZH."""
    print("[*] Updating Argos Translate package index...")
    argostranslate.package.update_package_index()
    available_packages = argostranslate.package.get_available_packages()
    to_install = []
    for tgt in TARGET_LOCALES:
        pair = (LANG_CODE_MAP[SOURCE_LOCALE], LANG_CODE_MAP[tgt])
        pkg = next((p for p in available_packages if (p.from_code, p.to_code) == pair), None)
        if pkg:
            to_install.append(pkg)
        else:
            print(f"[!] Warning: No Argos package found for {pair}.")
    for pkg in to_install:
        print(f"[*] Downloading model {pkg.from_code}→{pkg.to_code} ({pkg.size_human_readable}) ...")
        download_path = pkg.download()
        print(f"[*] Installing model {pkg.from_code}→{pkg.to_code} ...")
        argostranslate.package.install_from_path(download_path)
    print("[*] Argos models ready.")

def translate_text(text: str, to_lang: str) -> str:
    """Translate plain text using Argos Translate."""
    if not text:
        return text
    try:
        return argostranslate.translate.translate(text, LANG_CODE_MAP[SOURCE_LOCALE], LANG_CODE_MAP[to_lang])
    except Exception as e:
        print(f"[!] Translation error ({to_lang}): {e}")
        return text  # fallback: keep original

def translate_preserving_html(html: str, to_lang: str) -> str:
    """Translate only text nodes within HTML, preserving tags/attributes."""
    if not html or not isinstance(html, str):
        return html
    try:
        soup = BeautifulSoup(html, "lxml")
        for node in soup.descendants:
            if isinstance(node, NavigableString):
                # Skip pure whitespace
                if not node.strip():
                    continue
                # Translate the text node content
                translated = translate_text(str(node), to_lang)
                node.replace_with(translated)
        # Return serialized HTML (without adding <html><body> wrappers)
        return str(soup)
    except Exception as e:
        print(f"[!] HTML parsing error, falling back to full-string translation. Reason: {e}")
        return translate_text(html, to_lang)

def normalize_simple_text(value: Optional[str]) -> Optional[str]:
    """Normalize trivial fields: strip and unify spaces, keep punctuation."""
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    # Collapse multiple spaces, keep line breaks
    value = re.sub(r"[ \t]+", " ", value)
    return value.strip()

def retranslate_record(translations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Given a list of translations for one tour, rebuild all target locales from English."""
    # Find English base
    en = next((t for t in translations if t.get("locale") == SOURCE_LOCALE), None)
    if not en:
        # If English is missing, skip changes
        print("[!] No English source found for a tour; skipping retranslation for this tour.")
        return translations

    # Fields to translate (strings); we preserve keys that exist in the EN object
    keys_to_translate = ["title", "duration", "type", "run", "pickup_time", "overview", "highlights", "included", "excluded"]

    # Start building a new list: keep English as-is
    new_trans = [deepcopy(en)]

    # For each target locale, create a fresh translation from EN
    for tgt in TARGET_LOCALES:
        tgt_entry = {"locale": tgt}
        for k in keys_to_translate:
            if k not in en:
                continue
            val = en.get(k)
            if val is None:
                tgt_entry[k] = None
                continue

            # If the field looks like HTML (tags present), use HTML-preserving translation
            if isinstance(val, str) and ("<" in val and ">" in val):
                tgt_entry[k] = translate_preserving_html(val, tgt)
            else:
                # Plain string
                tgt_entry[k] = translate_text(normalize_simple_text(val), tgt)

        # Ensure we keep other fields present in EN but not in keys_to_translate (e.g., custom fields)
        for k, v in en.items():
            if k in ("locale",) or k in keys_to_translate:
                continue
            tgt_entry.setdefault(k, deepcopy(v))

        new_trans.append(tgt_entry)

    # Also keep any locales not in {en}∪TARGET_LOCALES (e.g., others you may have)
    for t in translations:
        loc = t.get("locale")
        if loc not in [SOURCE_LOCALE] + TARGET_LOCALES:
            new_trans.append(deepcopy(t))

    return new_trans

def process_file(input_path: str, output_path: str):
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    print("[*] Installing translation models...")
    install_argos_models()

    # Process tours list
    tours = data.get("tours", [])
    updated_tours = []
    for idx, tour in enumerate(tours, start=1):
        tlist = tour.get("translations", [])
        if not tlist:
            updated_tours.append(tour)
            continue
        new_tlist = retranslate_record(tlist)
        new_tour = deepcopy(tour)
        new_tour["translations"] = new_tlist
        updated_tours.append(new_tour)
        if idx % 10 == 0:
            print(f"    ... processed {idx}/{len(tours)} tours")

    data["tours"] = updated_tours

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"[*] Done. Wrote UTF-8 JSON to: {output_path}")

def main():
    p = argparse.ArgumentParser(description="Retranslate tours JSON (except English).")
    p.add_argument("--input", "-i", required=True, help="Path to input JSON (original export).")
    p.add_argument("--output", "-o", default="translations_retranslated_2025.json",
                   help="Path to output JSON (default: translations_retranslated_2025.json).")
    args = p.parse_args()
    process_file(args.input, args.output)

if __name__ == "__main__":
    main()
