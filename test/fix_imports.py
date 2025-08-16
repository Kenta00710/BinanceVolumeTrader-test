#!/usr/bin/env python
"""Fix import paths for all test files"""

import os
import glob

# Import fix code to add at the beginning
IMPORT_FIX = """import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""

def fix_file(filepath):
    """Fix imports in a single file"""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Skip if already fixed
    if 'sys.path.insert(0, os.path.dirname(os.path.dirname' in content:
        print(f"Already fixed: {filepath}")
        return False
    
    # Find the first import statement
    lines = content.split('\n')
    insert_pos = 0
    
    for i, line in enumerate(lines):
        if line.strip().startswith('import ') or line.strip().startswith('from '):
            if 'sys' not in line and 'os' not in line:
                insert_pos = i
                break
    
    # If we found imports, insert before them
    if insert_pos > 0:
        # Check if we need to add sys/os imports
        has_sys = any('import sys' in line for line in lines[:insert_pos])
        has_os = any('import os' in line for line in lines[:insert_pos])
        
        if not has_sys or not has_os:
            lines.insert(insert_pos, IMPORT_FIX)
            
            # Write back
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
            
            print(f"Fixed: {filepath}")
            return True
    
    return False

def main():
    """Fix all test files"""
    test_files = glob.glob('*.py')
    
    fixed_count = 0
    for filepath in test_files:
        if filepath == 'fix_imports.py':
            continue
        if fix_file(filepath):
            fixed_count += 1
    
    print(f"\nFixed {fixed_count} files")

if __name__ == '__main__':
    main()