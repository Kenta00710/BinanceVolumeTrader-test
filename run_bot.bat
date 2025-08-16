@echo off
echo ========================================
echo Binance Volume Trader Bot
echo ========================================
echo.
echo 改善済みの設定で実行します：
echo - Epsilon: 0.001 (極端な比率を防止)
echo - 閾値: 15 BTC, $2.5M USD
echo.

cd /d "C:\Users\PC_User\source\repos\BinanceVolumeTrader-test"

python src/main.py --config config/config.yaml --log-level INFO

pause