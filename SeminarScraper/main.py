"""
Main entry point for the Taiwan seminar scraper.
Fetches seminar information from multiple medical/biotech society websites
and updates a Google Sheet.
"""
import os
import sys
from typing import List

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from SeminarScraper.config import SITES
from SeminarScraper.sites import Seminar
from SeminarScraper.utils import google_sheets


def main():
    """Main function to scrape all sites and update Google Sheets."""
    all_seminars: List[Seminar] = []

    print("=" * 60)
    print("Seminar Scraper")
    print("=" * 60)

    # Parse each enabled site
    for site_key, site_config in SITES.items():
        if not site_config.get("enabled", True):
            print(f"\n--- Skipping {site_config['name']} (disabled) ---")
            continue

        try:
            print(f"\n--- Scraping {site_config['name']} ---")
            module = __import__(f"SeminarScraper.sites.{site_key}", fromlist=["parse"])
            seminars = module.parse(site_config["url"])
            all_seminars.extend(seminars)
            print(f"  -> {len(seminars)} seminars found")
        except Exception as e:
            print(f"  -> Error parsing {site_config['name']}: {e}")

    print(f"\n{'=' * 60}")
    print(f"Total seminars found: {len(all_seminars)}")
    print("=" * 60)

    # Print summary
    for seminar in all_seminars:
        print(f"  [{seminar.source}] {seminar.date} | {seminar.title} | {seminar.location}")

    # Update Google Sheets
    if all_seminars:
        try:
            print("\n--- Updating Google Sheets ---")
            google_sheets.update_sheet(all_seminars)
            print("Google Sheets updated successfully!")
        except Exception as e:
            print(f"Error updating Google Sheets: {e}")
            # Check if running in GitHub Actions
            if os.environ.get("GITHUB_ACTIONS"):
                raise
    else:
        print("\nNo seminars found. Skipping Google Sheets update.")


if __name__ == "__main__":
    main()