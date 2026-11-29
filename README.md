# KalaaVeer CoinDCX BB Blast — Android project

This Android app project is based on the scanner source you uploaded. It keeps the same scan logic for the selected timeframes:
- 1H, 4H, 1D (buttons in app; all three selected by default)
- CoinDCX USDT Futures public market data
- BB(20, 2), close-crossing logic, only closed candles
- prior 20 completed candle average volume; Yellow >=2x, Green >=4x, Red >=6.5x
- results grouped by timeframe and volume category
- results shown only inside the app (no Telegram alerts or bot setup)

**Manual operation:** Open app, select 1H/4H/1D and tap SCAN NOW. No automatic schedule/cloud is included.

## Build an APK (free GitHub Actions workflow)
1. Create/sign in to a GitHub account.
2. Create a new repository and upload the contents of this project (do not upload your Windows `.env`).
3. Open the repository's **Actions** tab and enable workflows if asked.
4. Run **Build Android APK** using **Run workflow** (or push to `main`).
5. When complete, open the workflow run, scroll to **Artifacts**, and download `KalaaVeer-BBBlast-Android-debug`.
6. Extract the artifact ZIP and install the APK on Android. Android may ask you to allow installation from that source.

This source project is not a precompiled APK. GitHub Actions builds the APK and provides it as an artifact.

## Notes
- First scan can take a while because the app checks each active USDT futures instrument for each selected timeframe. Keep the app open during the manual scan and use a stable connection.
- CoinDCX API availability / rate limits can affect results.
- Android phone must have internet access.
- The app does not place trades and does not require CoinDCX trading credentials.
