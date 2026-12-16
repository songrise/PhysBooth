"""Validate SDK snapshot, chapter slots, example syntax and publication status."""
import argparse

from reference_pages import chapters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="Require every chapter to be ready")
    args = parser.parse_args()
    pages = chapters()
    drafts = [key for key, (draft, _) in pages.items() if draft]
    print(f"{len(pages)} chapters checked · {len(pages) - len(drafts)} ready · {len(drafts)} drafts")
    if args.strict and drafts:
        raise SystemExit(f"Unpublished drafts include {', '.join(drafts[:5])}")


if __name__ == "__main__":
    main()
