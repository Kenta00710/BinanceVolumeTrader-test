@echo off
echo Windows時刻を強制同期します...
echo.

REM 管理者権限で実行する必要があります
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [ERROR] このスクリプトは管理者権限で実行してください
    echo 右クリック → 「管理者として実行」を選択
    pause
    exit /b 1
)

echo 1. 時刻サービスを停止...
net stop w32time

echo.
echo 2. NTPサーバーを設定...
w32tm /config /manualpeerlist:"time.windows.com time.nist.gov" /syncfromflags:manual

echo.
echo 3. 時刻サービスを開始...
net start w32time

echo.
echo 4. 強制同期を実行...
w32tm /resync /force

echo.
echo 5. 現在の状態を確認...
w32tm /query /status

echo.
echo 完了しました。
echo Pythonスクリプトで時刻オフセットを再確認してください。
pause