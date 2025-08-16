"""Analyze skew ratio values in actual CSV data"""

import pandas as pd
import sys

def analyze_csv(filepath):
    df = pd.read_csv(filepath)
    
    print('Skew ratio analysis:')
    print('=' * 50)
    print(f'Mean: {df["skew_ratio"].mean():.2f}')
    print(f'Max: {df["skew_ratio"].max():.2f}')
    print(f'Min: {df["skew_ratio"].min():.2f}')
    print(f'Median: {df["skew_ratio"].median():.2f}')
    
    print('\nDetailed view of all triggers:')
    print('-' * 50)
    for i, row in df.iterrows():
        buy_qty = row["buy_qty"]
        sell_qty = row["sell_qty"]
        skew_ratio = row["skew_ratio"]
        
        print(f'Row {i}: buy_qty={buy_qty:.6f}, sell_qty={sell_qty:.6f}, skew_ratio={skew_ratio:.2f}')
        
        # Recalculate to verify
        epsilon = 0.001
        max_side = max(buy_qty, sell_qty)
        min_side = min(buy_qty, sell_qty)
        
        if min_side < epsilon:
            min_side = epsilon
            
        expected_ratio = max_side / min_side
        
        if abs(expected_ratio - skew_ratio) > 1:
            print(f'  -> Expected: {expected_ratio:.2f}, Got: {skew_ratio:.2f}')
            if skew_ratio > 1e10:
                print(f'  -> WARNING: Extremely high ratio detected!')
                print(f'  -> This suggests min_side was likely 1e-12 or similar')

if __name__ == "__main__":
    filepath = 'data/records/BTCUSDT_20250814_174240.csv'
    if len(sys.argv) > 1:
        filepath = sys.argv[1]
    analyze_csv(filepath)