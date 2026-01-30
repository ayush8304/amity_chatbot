#!/usr/bin/env python3
"""
Script to update program_names.json with full program names.
Reads from program_list_amity.json and creates a mapping of short names to full names.

Run from project root:
    python3 scripts/update_program_names_with_full.py
"""

import json
import os
from datetime import datetime

# Paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
PROGRAM_LIST_FILE = os.path.join(PROJECT_ROOT, "data/program_list_amity.json")
PROGRAM_NAMES_FILE = os.path.join(PROJECT_ROOT, "data/program_names.json")


def main():
    print("=" * 60)
    print("📋 Updating program_names.json with full names")
    print("=" * 60)
    
    # Load program_list_amity.json
    if not os.path.exists(PROGRAM_LIST_FILE):
        print(f"❌ Error: {PROGRAM_LIST_FILE} not found")
        return
    
    with open(PROGRAM_LIST_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    rows = data.get('rows', [])
    print(f"✅ Loaded {len(rows)} program rows from program_list_amity.json")
    
    # Build short_name -> full_name mapping (unique short names only)
    short_to_full = {}
    for row in rows:
        short_name = row.get('sShortName', '').strip()
        full_name = row.get('sFullName', '').strip()
        
        if short_name and full_name:
            # Keep first occurrence (in case of duplicates)
            if short_name not in short_to_full:
                short_to_full[short_name] = full_name
    
    # Sort by short name
    sorted_short_names = sorted(short_to_full.keys())
    
    print(f"✅ Found {len(sorted_short_names)} unique programs with full names")
    
    # Create new structure
    new_data = {
        'last_updated': datetime.now().isoformat(),
        'program_count': len(sorted_short_names),
        'program_names': sorted_short_names,
        'program_full_names': short_to_full
    }
    
    # Backup existing file
    if os.path.exists(PROGRAM_NAMES_FILE):
        backup_file = PROGRAM_NAMES_FILE + '.bak'
        with open(PROGRAM_NAMES_FILE, 'r', encoding='utf-8') as f:
            old_data = json.load(f)
        with open(backup_file, 'w', encoding='utf-8') as f:
            json.dump(old_data, f, indent=2, ensure_ascii=False)
        print(f"💾 Backed up existing file to {backup_file}")
    
    # Write updated file
    with open(PROGRAM_NAMES_FILE, 'w', encoding='utf-8') as f:
        json.dump(new_data, f, indent=2, ensure_ascii=False)
    
    print(f"✅ Updated {PROGRAM_NAMES_FILE}")
    
    # Show sample mappings
    print("\n📋 Sample mappings (first 5):")
    for i, short in enumerate(sorted_short_names[:5], 1):
        full = short_to_full[short]
        print(f"   {i}. {short} → {full[:50]}...")
    
    print("\n" + "=" * 60)
    print("✅ Migration complete!")
    print("=" * 60)


if __name__ == "__main__":
    main()
