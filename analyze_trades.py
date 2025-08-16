#!/usr/bin/env python
"""
Binance Volume Trader Bot - 取引分析ツール

結合されたCSVファイルを分析して、勝率と平均値幅を計算します。
"""

import os
import sys
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
import argparse
import glob
from typing import Dict, List, Tuple, Optional

def load_csv_data(filepath: str) -> pd.DataFrame:
    """CSVファイルを読み込み"""
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"ファイルが見つかりません: {filepath}")
    
    df = pd.read_csv(filepath)
    
    # タイムスタンプをdatetimeに変換
    if 'timestamp' in df.columns:
        df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    
    return df


def analyze_trade_performance(df: pd.DataFrame) -> Dict:
    """取引パフォーマンスを分析"""
    
    results = {
        'total_trades': len(df),
        'buy_trades': 0,
        'sell_trades': 0,
        'horizons': {}
    }
    
    # 買い/売りの分類
    if 'dominant_side' in df.columns:
        results['buy_trades'] = len(df[df['dominant_side'] == 'BUY'])
        results['sell_trades'] = len(df[df['dominant_side'] == 'SELL'])
    
    # 各時間枠での分析
    horizons = ['1000ms', '5000ms', '10000ms', '20000ms', '60000ms', '120000ms']
    
    for horizon in horizons:
        price_col = f'price_{horizon}'
        return_col = f'return_{horizon}'
        
        if price_col not in df.columns or return_col not in df.columns:
            continue
        
        # NaNを除外
        valid_data = df[[price_col, return_col, 'dominant_side', 'baseline_price']].dropna()
        
        if len(valid_data) == 0:
            continue
        
        horizon_stats = {
            'total_signals': len(valid_data),
            'buy_signals': {},
            'sell_signals': {},
            'overall': {}
        }
        
        # 買いシグナルの分析
        buy_data = valid_data[valid_data['dominant_side'] == 'BUY']
        if len(buy_data) > 0:
            buy_returns = buy_data[return_col]
            horizon_stats['buy_signals'] = {
                'count': len(buy_data),
                'win_count': len(buy_returns[buy_returns > 0]),
                'loss_count': len(buy_returns[buy_returns <= 0]),
                'win_rate': len(buy_returns[buy_returns > 0]) / len(buy_returns) * 100,
                'avg_return': buy_returns.mean(),
                'median_return': buy_returns.median(),
                'std_return': buy_returns.std(),
                'max_return': buy_returns.max(),
                'min_return': buy_returns.min(),
                'avg_win': buy_returns[buy_returns > 0].mean() if len(buy_returns[buy_returns > 0]) > 0 else 0,
                'avg_loss': buy_returns[buy_returns <= 0].mean() if len(buy_returns[buy_returns <= 0]) > 0 else 0,
                'profit_factor': abs(buy_returns[buy_returns > 0].sum() / buy_returns[buy_returns <= 0].sum()) if buy_returns[buy_returns <= 0].sum() != 0 else float('inf')
            }
            
            # 平均値幅（価格変動幅）
            buy_price_changes = buy_data[price_col] - buy_data['baseline_price']
            horizon_stats['buy_signals']['avg_price_change'] = buy_price_changes.mean()
            horizon_stats['buy_signals']['avg_price_change_pct'] = (buy_price_changes / buy_data['baseline_price'] * 100).mean()
        
        # 売りシグナルの分析
        sell_data = valid_data[valid_data['dominant_side'] == 'SELL']
        if len(sell_data) > 0:
            sell_returns = sell_data[return_col]
            # 売りの場合はリターンの符号を反転（価格下落が利益）
            sell_returns_adjusted = -sell_returns
            horizon_stats['sell_signals'] = {
                'count': len(sell_data),
                'win_count': len(sell_returns_adjusted[sell_returns_adjusted > 0]),
                'loss_count': len(sell_returns_adjusted[sell_returns_adjusted <= 0]),
                'win_rate': len(sell_returns_adjusted[sell_returns_adjusted > 0]) / len(sell_returns_adjusted) * 100,
                'avg_return': sell_returns_adjusted.mean(),
                'median_return': sell_returns_adjusted.median(),
                'std_return': sell_returns_adjusted.std(),
                'max_return': sell_returns_adjusted.max(),
                'min_return': sell_returns_adjusted.min(),
                'avg_win': sell_returns_adjusted[sell_returns_adjusted > 0].mean() if len(sell_returns_adjusted[sell_returns_adjusted > 0]) > 0 else 0,
                'avg_loss': sell_returns_adjusted[sell_returns_adjusted <= 0].mean() if len(sell_returns_adjusted[sell_returns_adjusted <= 0]) > 0 else 0,
                'profit_factor': abs(sell_returns_adjusted[sell_returns_adjusted > 0].sum() / sell_returns_adjusted[sell_returns_adjusted <= 0].sum()) if sell_returns_adjusted[sell_returns_adjusted <= 0].sum() != 0 else float('inf')
            }
            
            # 平均値幅（価格変動幅）
            sell_price_changes = sell_data[price_col] - sell_data['baseline_price']
            horizon_stats['sell_signals']['avg_price_change'] = sell_price_changes.mean()
            horizon_stats['sell_signals']['avg_price_change_pct'] = (sell_price_changes / sell_data['baseline_price'] * 100).mean()
        
        # 全体の統計
        all_returns = valid_data[return_col].copy()
        # 売りシグナルのリターンを調整
        sell_mask = valid_data['dominant_side'] == 'SELL'
        all_returns[sell_mask] = -all_returns[sell_mask]
        
        horizon_stats['overall'] = {
            'count': len(all_returns),
            'win_count': len(all_returns[all_returns > 0]),
            'loss_count': len(all_returns[all_returns <= 0]),
            'win_rate': len(all_returns[all_returns > 0]) / len(all_returns) * 100 if len(all_returns) > 0 else 0,
            'avg_return': all_returns.mean(),
            'median_return': all_returns.median(),
            'std_return': all_returns.std(),
            'max_return': all_returns.max(),
            'min_return': all_returns.min(),
            'sharpe_ratio': all_returns.mean() / all_returns.std() if all_returns.std() != 0 else 0
        }
        
        # 平均値幅
        price_changes = valid_data[price_col] - valid_data['baseline_price']
        horizon_stats['overall']['avg_price_change'] = abs(price_changes).mean()
        horizon_stats['overall']['avg_price_change_pct'] = (abs(price_changes) / valid_data['baseline_price'] * 100).mean()
        
        results['horizons'][horizon] = horizon_stats
    
    return results


def print_analysis_report(results: Dict, filepath: str):
    """分析結果をレポート形式で表示"""
    
    print("\n" + "=" * 80)
    print("取引分析レポート")
    print("=" * 80)
    print(f"分析ファイル: {filepath}")
    print(f"分析日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"\n総取引数: {results['total_trades']}")
    print(f"  買いシグナル: {results['buy_trades']}")
    print(f"  売りシグナル: {results['sell_trades']}")
    
    for horizon, stats in results['horizons'].items():
        print(f"\n" + "-" * 80)
        print(f"【{horizon} 分析結果】")
        print("-" * 80)
        
        # 全体統計
        overall = stats['overall']
        print(f"\n◆ 全体パフォーマンス (n={overall['count']})")
        print(f"  勝率: {overall['win_rate']:.2f}% ({overall['win_count']}勝/{overall['loss_count']}敗)")
        print(f"  平均リターン: {overall['avg_return']:.4f}%")
        print(f"  中央値リターン: {overall['median_return']:.4f}%")
        print(f"  標準偏差: {overall['std_return']:.4f}%")
        print(f"  最大リターン: {overall['max_return']:.4f}%")
        print(f"  最小リターン: {overall['min_return']:.4f}%")
        print(f"  シャープレシオ: {overall['sharpe_ratio']:.4f}")
        print(f"  平均値幅: {overall['avg_price_change']:.2f} USD ({overall['avg_price_change_pct']:.4f}%)")
        
        # 買いシグナル
        if 'buy_signals' in stats and stats['buy_signals']:
            buy = stats['buy_signals']
            if buy['count'] > 0:
                print(f"\n◆ 買いシグナル (n={buy['count']})")
                print(f"  勝率: {buy['win_rate']:.2f}% ({buy['win_count']}勝/{buy['loss_count']}敗)")
                print(f"  平均リターン: {buy['avg_return']:.4f}%")
                print(f"  平均勝ちトレード: {buy['avg_win']:.4f}%")
                print(f"  平均負けトレード: {buy['avg_loss']:.4f}%")
                print(f"  プロフィットファクター: {buy['profit_factor']:.2f}" if buy['profit_factor'] != float('inf') else "  プロフィットファクター: ∞")
                print(f"  平均値幅: {buy['avg_price_change']:.2f} USD ({buy['avg_price_change_pct']:.4f}%)")
        
        # 売りシグナル
        if 'sell_signals' in stats and stats['sell_signals']:
            sell = stats['sell_signals']
            if sell['count'] > 0:
                print(f"\n◆ 売りシグナル (n={sell['count']})")
                print(f"  勝率: {sell['win_rate']:.2f}% ({sell['win_count']}勝/{sell['loss_count']}敗)")
                print(f"  平均リターン: {sell['avg_return']:.4f}%")
                print(f"  平均勝ちトレード: {sell['avg_win']:.4f}%")
                print(f"  平均負けトレード: {sell['avg_loss']:.4f}%")
                print(f"  プロフィットファクター: {sell['profit_factor']:.2f}" if sell['profit_factor'] != float('inf') else "  プロフィットファクター: ∞")
                print(f"  平均値幅: {abs(sell['avg_price_change']):.2f} USD ({abs(sell['avg_price_change_pct']):.4f}%)")


def export_summary_csv(results: Dict, output_file: str):
    """分析結果をCSVファイルにエクスポート"""
    
    summary_data = []
    
    for horizon, stats in results['horizons'].items():
        # 全体統計
        overall = stats['overall']
        summary_data.append({
            'horizon': horizon,
            'type': 'overall',
            'count': overall['count'],
            'win_rate': overall['win_rate'],
            'avg_return': overall['avg_return'],
            'avg_price_change': overall['avg_price_change'],
            'avg_price_change_pct': overall['avg_price_change_pct'],
            'sharpe_ratio': overall['sharpe_ratio']
        })
        
        # 買いシグナル
        if 'buy_signals' in stats and stats['buy_signals'] and stats['buy_signals']['count'] > 0:
            buy = stats['buy_signals']
            summary_data.append({
                'horizon': horizon,
                'type': 'buy',
                'count': buy['count'],
                'win_rate': buy['win_rate'],
                'avg_return': buy['avg_return'],
                'avg_price_change': buy['avg_price_change'],
                'avg_price_change_pct': buy['avg_price_change_pct'],
                'profit_factor': buy['profit_factor'] if buy['profit_factor'] != float('inf') else None
            })
        
        # 売りシグナル
        if 'sell_signals' in stats and stats['sell_signals'] and stats['sell_signals']['count'] > 0:
            sell = stats['sell_signals']
            summary_data.append({
                'horizon': horizon,
                'type': 'sell',
                'count': sell['count'],
                'win_rate': sell['win_rate'],
                'avg_return': sell['avg_return'],
                'avg_price_change': abs(sell['avg_price_change']),
                'avg_price_change_pct': abs(sell['avg_price_change_pct']),
                'profit_factor': sell['profit_factor'] if sell['profit_factor'] != float('inf') else None
            })
    
    # DataFrameに変換してCSV保存
    summary_df = pd.DataFrame(summary_data)
    summary_df.to_csv(output_file, index=False)
    print(f"\n分析結果をCSVファイルに保存しました: {output_file}")


def main():
    """メイン関数"""
    parser = argparse.ArgumentParser(
        description='Binance Volume Trader Bot 取引分析ツール',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用例:
  # デフォルトのマージファイルを分析
  python analyze_trades.py
  
  # 特定のCSVファイルを分析
  python analyze_trades.py --file merged_BTCUSDT_20250816_232816.csv
  
  # 分析結果をCSVにエクスポート
  python analyze_trades.py --export analysis_results.csv
  
  # 最新のマージファイルを自動検索して分析
  python analyze_trades.py --latest
        """
    )
    
    parser.add_argument('--file', type=str,
                       help='分析するCSVファイル')
    parser.add_argument('--latest', action='store_true',
                       help='最新のマージファイルを自動検索')
    parser.add_argument('--export', type=str,
                       help='分析結果をCSVファイルにエクスポート')
    
    args = parser.parse_args()
    
    # ファイルパスの決定
    filepath = None
    data_dir = Path("data/records")
    
    if args.file:
        # 指定されたファイル
        filepath = data_dir / args.file if not os.path.isabs(args.file) else args.file
    elif args.latest:
        # 最新のマージファイルを検索
        merged_files = sorted(glob.glob(str(data_dir / "merged_*.csv")))
        if merged_files:
            filepath = merged_files[-1]
            print(f"最新のマージファイルを使用: {os.path.basename(filepath)}")
    else:
        # デフォルト: merged_BTCUSDT_*.csvの最新
        merged_files = sorted(glob.glob(str(data_dir / "merged_BTCUSDT_*.csv")))
        if merged_files:
            filepath = merged_files[-1]
            print(f"最新のBTCUSDTマージファイルを使用: {os.path.basename(filepath)}")
    
    if not filepath or not os.path.exists(filepath):
        print("エラー: 分析するファイルが見つかりません")
        print("\n利用可能なマージファイル:")
        merged_files = sorted(glob.glob(str(data_dir / "merged_*.csv")))
        for f in merged_files[-10:]:
            print(f"  - {os.path.basename(f)}")
        return 1
    
    try:
        # データ読み込み
        print(f"\nファイル読み込み中: {filepath}")
        df = load_csv_data(filepath)
        print(f"レコード数: {len(df)}")
        
        # 分析実行
        print("\n分析実行中...")
        results = analyze_trade_performance(df)
        
        # レポート表示
        print_analysis_report(results, filepath)
        
        # CSVエクスポート
        if args.export:
            export_path = data_dir / args.export if not os.path.isabs(args.export) else args.export
            export_summary_csv(results, export_path)
        
        return 0
        
    except Exception as e:
        print(f"\nエラーが発生しました: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())