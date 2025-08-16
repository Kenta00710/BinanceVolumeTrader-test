#!/usr/bin/env python
"""
Binance Volume Trader Bot - CSVファイル結合ツール

複数のCSVファイルを選択して一つのファイルに結合します。
"""

import os
import sys
import pandas as pd
from pathlib import Path
from datetime import datetime
import argparse
import glob

def merge_csv_files(input_pattern=None, input_files=None, output_file=None, sort_by='timestamp', symbol='BTCUSDT'):
    """
    複数のCSVファイルを結合
    
    Args:
        input_pattern: ファイルパターン (例: "BTCUSDT_*.csv")
        input_files: 個別ファイルリスト
        output_file: 出力ファイル名
        sort_by: ソートカラム名
        symbol: 銘柄シンボル
    """
    
    # データディレクトリ
    data_dir = Path("data/records")
    
    # 入力ファイルリストの作成
    files_to_merge = []
    
    if input_pattern:
        # パターンマッチング（銘柄ディレクトリ内で検索）
        # シンボルを抽出（例: "BTCUSDT_*.csv" -> "BTCUSDT"）
        symbol_from_pattern = input_pattern.split('_')[0] if '_' in input_pattern else symbol
        symbol_dir = data_dir / symbol_from_pattern
        if symbol_dir.exists():
            pattern_path = symbol_dir / input_pattern
            files_to_merge = sorted(glob.glob(str(pattern_path)))
        else:
            # 旧形式（ルートディレクトリ）もチェック
            pattern_path = data_dir / input_pattern
            files_to_merge = sorted(glob.glob(str(pattern_path)))
        print(f"パターン '{input_pattern}' にマッチするファイル: {len(files_to_merge)}個")
    elif input_files:
        # 個別ファイル指定
        for file in input_files:
            file_path = data_dir / file if not os.path.isabs(file) else file
            if os.path.exists(file_path):
                files_to_merge.append(str(file_path))
            else:
                print(f"警告: ファイルが見つかりません: {file_path}")
    else:
        # デフォルト: 指定銘柄の全ファイル
        symbol_dir = data_dir / symbol
        if symbol_dir.exists():
            pattern_path = symbol_dir / f"{symbol}_*.csv"
            files_to_merge = sorted(glob.glob(str(pattern_path)))
        else:
            # 旧形式（ルートディレクトリ）もチェック
            pattern_path = data_dir / f"{symbol}_*.csv"
            files_to_merge = sorted(glob.glob(str(pattern_path)))
        print(f"すべての{symbol}ファイルを結合: {len(files_to_merge)}個")
    
    if not files_to_merge:
        print("エラー: 結合するファイルが見つかりません")
        return False
    
    # ファイルリストを表示
    print("\n結合するファイル:")
    for i, file in enumerate(files_to_merge, 1):
        file_size = os.path.getsize(file) / 1024  # KB
        print(f"  {i}. {os.path.basename(file)} ({file_size:.1f} KB)")
    
    # データフレームのリスト
    dfs = []
    total_records = 0
    
    # 各ファイルを読み込み
    for file in files_to_merge:
        try:
            df = pd.read_csv(file)
            records = len(df)
            total_records += records
            dfs.append(df)
            print(f"  読み込み完了: {os.path.basename(file)} ({records}レコード)")
        except Exception as e:
            print(f"  エラー: {os.path.basename(file)} - {e}")
    
    if not dfs:
        print("エラー: 有効なデータが読み込めませんでした")
        return False
    
    # データフレームを結合
    print(f"\n結合中... (合計 {total_records} レコード)")
    merged_df = pd.concat(dfs, ignore_index=True)
    
    # 重複除去（オプション）
    before_dedup = len(merged_df)
    # timestamp, symbol, bucket_startの組み合わせで重複を判定
    merged_df = merged_df.drop_duplicates(subset=['timestamp', 'symbol', 'bucket_start'], keep='first')
    after_dedup = len(merged_df)
    if before_dedup > after_dedup:
        print(f"重複除去: {before_dedup - after_dedup} レコードを削除")
    
    # ソート
    if sort_by and sort_by in merged_df.columns:
        merged_df = merged_df.sort_values(by=sort_by)
        print(f"'{sort_by}' でソート完了")
    
    # 出力ファイル名の生成
    if not output_file:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = f"merged_BTCUSDT_{timestamp}.csv"
    
    output_path = data_dir / output_file
    
    # CSVファイルとして保存
    merged_df.to_csv(output_path, index=False)
    output_size = os.path.getsize(output_path) / 1024  # KB
    
    print(f"\n=== 結合完了 ===")
    print(f"出力ファイル: {output_path}")
    print(f"ファイルサイズ: {output_size:.1f} KB")
    print(f"総レコード数: {len(merged_df)}")
    
    # 統計情報を表示
    if 'timestamp' in merged_df.columns:
        # ISO8601形式のタイムスタンプをパース
        merged_df['timestamp'] = pd.to_datetime(merged_df['timestamp'], format='ISO8601')
        print(f"\n=== データ統計 ===")
        print(f"期間: {merged_df['timestamp'].min()} ～ {merged_df['timestamp'].max()}")
    
    if 'skew_ratio' in merged_df.columns:
        print(f"偏り比率:")
        print(f"  最小: {merged_df['skew_ratio'].min():.2f}")
        print(f"  最大: {merged_df['skew_ratio'].max():.2f}")
        print(f"  平均: {merged_df['skew_ratio'].mean():.2f}")
    
    if 'total_qty' in merged_df.columns:
        print(f"取引量(BTC):")
        print(f"  最小: {merged_df['total_qty'].min():.4f}")
        print(f"  最大: {merged_df['total_qty'].max():.4f}")
        print(f"  平均: {merged_df['total_qty'].mean():.4f}")
    
    return True


def interactive_mode():
    """対話モードでファイル選択"""
    data_dir = Path("data/records")
    
    # 利用可能なファイルをリスト（銘柄別ディレクトリと旧形式の両方）
    csv_files = []
    
    # 銘柄別ディレクトリをチェック
    if data_dir.exists():
        for item in data_dir.iterdir():
            if item.is_dir():
                # 銘柄ディレクトリ内のCSVファイル
                csv_files.extend(sorted(item.glob("*.csv")))
        # ルートディレクトリのCSVファイル（旧形式）
        csv_files.extend(sorted(data_dir.glob("*.csv")))
    
    if not csv_files:
        print("エラー: CSVファイルが見つかりません")
        return
    
    print("利用可能なCSVファイル:")
    print("-" * 60)
    
    # シンボルごとにグループ化
    symbols = {}
    for file in csv_files:
        basename = os.path.basename(file)
        symbol = basename.split('_')[0]
        if symbol not in symbols:
            symbols[symbol] = []
        symbols[symbol].append(file)
    
    # シンボルごとに表示
    for symbol, files in symbols.items():
        print(f"\n[{symbol}] ({len(files)} ファイル)")
        for i, file in enumerate(files[-10:], 1):  # 最新10件を表示
            file_size = os.path.getsize(file) / 1024
            basename = os.path.basename(file)
            print(f"  {i:2d}. {basename} ({file_size:.1f} KB)")
        if len(files) > 10:
            print(f"  ... 他 {len(files) - 10} ファイル")
    
    print("\n" + "=" * 60)
    print("結合オプション:")
    print("  1. すべてのBTCUSDTファイルを結合")
    print("  2. 日付範囲を指定して結合")
    print("  3. 最新N個のファイルを結合")
    print("  4. パターンを指定して結合")
    print("  0. 終了")
    
    choice = input("\n選択してください (0-4): ").strip()
    
    if choice == '0':
        print("終了します")
        return
    elif choice == '1':
        # すべてのBTCUSDTファイル
        merge_csv_files(input_pattern="BTCUSDT_*.csv")
    elif choice == '2':
        # 日付範囲指定
        start_date = input("開始日付 (YYYYMMDD): ").strip()
        end_date = input("終了日付 (YYYYMMDD): ").strip()
        pattern = f"BTCUSDT_{start_date}*.csv"
        # TODO: より高度な日付フィルタリング
        merge_csv_files(input_pattern=pattern)
    elif choice == '3':
        # 最新N個
        n = input("結合するファイル数: ").strip()
        try:
            n = int(n)
            btc_files = sorted([f for f in csv_files if 'BTCUSDT' in os.path.basename(f)])
            if n > 0 and n <= len(btc_files):
                merge_csv_files(input_files=btc_files[-n:])
            else:
                print(f"エラー: 1から{len(btc_files)}の間で指定してください")
        except ValueError:
            print("エラー: 数値を入力してください")
    elif choice == '4':
        # パターン指定
        pattern = input("ファイルパターン (例: BTCUSDT_202508*.csv): ").strip()
        merge_csv_files(input_pattern=pattern)
    else:
        print("無効な選択です")


def main():
    """メイン関数"""
    parser = argparse.ArgumentParser(
        description='Binance Volume Trader Bot CSVファイル結合ツール',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用例:
  # 対話モードで実行
  python merge_csv.py
  
  # すべてのBTCUSDTファイルを結合
  python merge_csv.py --all
  
  # パターンを指定して結合
  python merge_csv.py --pattern "BTCUSDT_202508*.csv"
  
  # 最新10ファイルを結合
  python merge_csv.py --latest 10
  
  # 個別ファイルを指定
  python merge_csv.py --files file1.csv file2.csv file3.csv
  
  # 出力ファイル名を指定
  python merge_csv.py --all --output merged_data.csv
        """
    )
    
    parser.add_argument('--symbol', type=str, default='BTCUSDT',
                       help='銘柄シンボル (デフォルト: BTCUSDT)')
    parser.add_argument('--all', action='store_true',
                       help='指定銘柄のすべてのファイルを結合')
    parser.add_argument('--pattern', type=str,
                       help='ファイルパターンを指定 (例: "BTCUSDT_202508*.csv")')
    parser.add_argument('--latest', type=int,
                       help='最新N個のファイルを結合')
    parser.add_argument('--files', nargs='+',
                       help='結合するファイルを個別指定')
    parser.add_argument('--output', type=str,
                       help='出力ファイル名')
    parser.add_argument('--sort', type=str, default='timestamp',
                       help='ソートカラム (デフォルト: timestamp)')
    
    args = parser.parse_args()
    
    # コマンドライン引数がない場合は対話モード
    if not any([args.all, args.pattern, args.latest, args.files]):
        interactive_mode()
    else:
        # コマンドラインモード
        if args.all:
            merge_csv_files(input_pattern=f"{args.symbol}_*.csv", 
                          output_file=args.output,
                          sort_by=args.sort,
                          symbol=args.symbol)
        elif args.pattern:
            merge_csv_files(input_pattern=args.pattern,
                          output_file=args.output,
                          sort_by=args.sort,
                          symbol=args.symbol)
        elif args.latest:
            data_dir = Path("data/records")
            # 銘柄ディレクトリをチェック
            symbol_dir = data_dir / args.symbol
            if symbol_dir.exists():
                csv_files = sorted(glob.glob(str(symbol_dir / f"{args.symbol}_*.csv")))
            else:
                csv_files = sorted(glob.glob(str(data_dir / f"{args.symbol}_*.csv")))
            
            if args.latest > 0 and args.latest <= len(csv_files):
                merge_csv_files(input_files=csv_files[-args.latest:],
                              output_file=args.output,
                              sort_by=args.sort,
                              symbol=args.symbol)
            else:
                print(f"エラー: 1から{len(csv_files)}の間で指定してください")
        elif args.files:
            merge_csv_files(input_files=args.files,
                          output_file=args.output,
                          sort_by=args.sort,
                          symbol=args.symbol)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n中断されました")
        sys.exit(0)
    except Exception as e:
        print(f"\nエラーが発生しました: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)