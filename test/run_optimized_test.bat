@echo off
echo ========================================
echo 最適化済みボットのテスト実行
echo ========================================
echo.
echo 以下の改善が適用されています：
echo - Epsilon値: 0.001 (極端な比率を防止)
echo - 処理遅延: 100ms以下を目標
echo - テスト用閾値: 0.5 BTC, $50,000
echo.
echo 30秒間実行します...
echo ========================================
echo.

cd /d "C:\Users\PC_User\source\repos\BinanceVolumeTrader-test"

python test\run_test.py

echo.
echo ========================================
echo テスト完了
echo ========================================
pause