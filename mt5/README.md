# FXVolSignal (MT5)

Signal index FX Vol (Weltrade SyntX) ke Telegram. Pada chart live EA hanya hantar mesej, tidak membuka trade. Trade hanya dibuka dalam Strategy Tester.

## Pasang
1. MT5: File > Open Data Folder > `MQL5/Experts`, letak `FXVolSignal.mq5`.
2. Buka dalam MetaEditor, tekan F7 (Compile).
3. Backtest dahulu (bawah).
4. Tools > Options > Expert Advisors: tanda *Allow WebRequest* dan tambah `https://api.telegram.org`.
5. Pasang pada satu chart FX Vol, hidupkan Algo Trading, isi token dan Chat ID group private, `InpTestMsg = true`.

MT5 mesti sentiasa terbuka (PC atau VPS Windows). Jika MT5 dimulakan semula, jejak TP/SL signal yang masih terbuka hilang.

## Backtest
Strategy Tester, simbol FX Vol, M15, *Every tick based on real ticks*, 6 hingga 12 bulan jika data ada.
1. `InpEntry = ENTRY_STRATEGY`.
2. `InpEntry = ENTRY_RANDOM`, ulang dengan `InpSeed` 1 hingga 10. Laras `InpRandomOneIn` supaya bilangan trade hampir sama.
3. Jika profit factor strategi tidak jelas lebih baik daripada kumpulan rawak, strategi tiada edge: jangan hantar ke client.
