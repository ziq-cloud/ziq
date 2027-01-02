//+------------------------------------------------------------------+
//| FXVolSignal: signal FX Vol (Weltrade SyntX) ke Telegram           |
//| Chart live      : hantar signal SAHAJA, tidak pernah buka trade.  |
//| Strategy Tester : buka trade simulasi untuk backtest.             |
//+------------------------------------------------------------------+
#property copyright "ZIQ FX"
#property version   "1.00"
#include <Trade/Trade.mqh>

enum ENUM_ENTRY { ENTRY_STRATEGY = 0, ENTRY_RANDOM = 1 };

input group "Telegram"
input string InpToken   = "";          // Bot token (jangan kongsi)
input string InpChatId  = "";          // Chat ID (mula dengan group private)
input string InpBrand   = "ZIQFX FX VOL SIGNAL";
input bool   InpTestMsg = false;       // Hantar mesej test bila EA mula

input group "Strategi"
input ENUM_TIMEFRAMES InpTF      = PERIOD_M15; // TF entry
input ENUM_TIMEFRAMES InpTrendTF = PERIOD_H1;  // TF trend
input int    InpFast      = 50;        // EMA trend laju
input int    InpSlow      = 200;       // EMA trend perlahan
input int    InpPullback  = 20;        // EMA pullback (TF entry)
input int    InpAtr       = 14;        // Tempoh ATR
input double InpSlAtr     = 1.5;       // SL = ATR x
input double InpMaxSpread = 10.0;      // Spread maksimum (% jarak SL)

input group "Backtest (Strategy Tester sahaja)"
input ENUM_ENTRY InpEntry = ENTRY_STRATEGY; // Strategi atau entry rawak
input int    InpRandomOneIn = 20;      // Rawak: purata 1 entry setiap N candle
input int    InpSeed      = 1;         // Rawak: seed
input double InpTpR       = 2.0;       // TP backtest (R)
input double InpRiskPct   = 1.0;       // Risiko setiap trade (%)

CTrade   trade;
int      hFast, hSlow, hPull, hAtr;
datetime lastBar = 0;
bool     tester  = false;

// signal live yang sedang dijejak: 0 tiada, 1 BUY, -1 SELL
int      sigSide = 0;
int      sigHit  = 0;
double   sigEntry = 0, sigSl = 0, sigRisk = 0;

int OnInit()
  {
   tester = (bool)MQLInfoInteger(MQL_TESTER);
   if(InpFast >= InpSlow || InpSlAtr <= 0 || InpTpR <= 0 || InpRandomOneIn < 1)
      return(INIT_PARAMETERS_INCORRECT);
   if(!tester && (InpToken == "" || InpChatId == ""))
     {
      Alert("FXVolSignal: isi Bot token dan Chat ID.");
      return(INIT_PARAMETERS_INCORRECT);
     }
   hFast = iMA(_Symbol, InpTrendTF, InpFast, 0, MODE_EMA, PRICE_CLOSE);
   hSlow = iMA(_Symbol, InpTrendTF, InpSlow, 0, MODE_EMA, PRICE_CLOSE);
   hPull = iMA(_Symbol, InpTF, InpPullback, 0, MODE_EMA, PRICE_CLOSE);
   hAtr  = iATR(_Symbol, InpTF, InpAtr);
   if(hFast == INVALID_HANDLE || hSlow == INVALID_HANDLE || hPull == INVALID_HANDLE || hAtr == INVALID_HANDLE)
      return(INIT_FAILED);
   MathSrand(InpSeed);
   trade.SetTypeFillingBySymbol(_Symbol);
   // jangan hantar signal dari candle yang tutup sebelum EA dipasang
   lastBar = iTime(_Symbol, InpTF, 0);
   if(!tester && InpTestMsg)
      SendTelegram(InpBrand + "\nTest OK: " + _Symbol);
   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason)
  {
   IndicatorRelease(hFast);
   IndicatorRelease(hSlow);
   IndicatorRelease(hPull);
   IndicatorRelease(hAtr);
  }

void OnTick()
  {
   if(!tester)
      TrackSignal();

   datetime bar = iTime(_Symbol, InpTF, 0);
   if(bar == 0 || bar == lastBar)
      return;
   lastBar = bar;

   if(tester ? PositionSelect(_Symbol) : sigSide != 0)
      return;                                  // satu signal pada satu masa

   double atr;
   if(!Value(hAtr, atr) || atr <= 0)
      return;
   int side = (tester && InpEntry == ENTRY_RANDOM) ? RandomSide() : StrategySide();
   if(side == 0)
      return;

   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double risk = InpSlAtr * atr;
   if(ask - bid > risk * InpMaxSpread / 100.0)
     {
      Print("Langkau: spread terlalu besar berbanding SL");
      return;
     }
   double entry = side > 0 ? ask : bid;
   if(tester)
      OpenTest(side, entry, risk);
   else
      SendSignal(side, entry, risk);
  }

// nilai indikator pada candle terakhir yang dah tutup
bool Value(const int handle, double &out)
  {
   double v[1];
   if(CopyBuffer(handle, 0, 1, 1, v) != 1 || v[0] == EMPTY_VALUE)
      return(false);
   out = v[0];
   return(true);
  }

// Trend H1 + harga sentuh EMA20 + candle rejection yang tutup semula ikut trend
int StrategySide()
  {
   double fast, slow, pull;
   if(!Value(hFast, fast) || !Value(hSlow, slow) || !Value(hPull, pull))
      return(0);
   MqlRates r[1];
   if(CopyRates(_Symbol, InpTF, 1, 1, r) != 1)
      return(0);
   double range = r[0].high - r[0].low;
   if(range <= 0)
      return(0);
   double lower = MathMin(r[0].open, r[0].close) - r[0].low;
   double upper = r[0].high - MathMax(r[0].open, r[0].close);

   if(fast > slow && r[0].low <= pull && r[0].close > pull &&
      r[0].close > r[0].open && lower >= 0.4 * range)
      return(1);
   if(fast < slow && r[0].high >= pull && r[0].close < pull &&
      r[0].close < r[0].open && upper >= 0.4 * range)
      return(-1);
   return(0);
  }

int RandomSide()
  {
   if(MathRand() % InpRandomOneIn != 0)
      return(0);
   return(MathRand() < 16384 ? 1 : -1);
  }

double Norm(const double price)
  {
   double tick = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   return(NormalizeDouble(tick > 0 ? MathRound(price / tick) * tick : price, _Digits));
  }

string Px(const double price) { return(DoubleToString(price, _Digits)); }

//--- Strategy Tester -------------------------------------------------
void OpenTest(const int side, const double entry, const double risk)
  {
   if(!tester)
      return;
   ENUM_ORDER_TYPE type = side > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double sl = Norm(entry - side * risk);
   double tp = Norm(entry + side * risk * InpTpR);
   double loss = 0;
   if(!OrderCalcProfit(type, _Symbol, 1.0, entry, sl, loss) || loss >= 0)
      return;
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double lot = AccountInfoDouble(ACCOUNT_BALANCE) * InpRiskPct / 100.0 / MathAbs(loss);
   lot = NormalizeDouble(MathFloor(MathMin(lot, vmax) / step) * step, 8);
   if(lot < vmin)
     {
      Print("Langkau: baki terlalu kecil untuk lot minimum ", DoubleToString(vmin, 2));
      return;
     }
   if(!trade.PositionOpen(_Symbol, type, lot, entry, sl, tp))
      Print("Gagal buka trade: ", trade.ResultRetcodeDescription());
  }

//--- Live: signal sahaja ---------------------------------------------
void SendSignal(const int side, const double entry, const double risk)
  {
   string text = InpBrand + "\n\n" + (side > 0 ? "BUY " : "SELL ") + _Symbol +
                 " (" + StringSubstr(EnumToString(InpTF), 7) + ")\n" +
                 "Entry: " + Px(Norm(entry)) + "\n" +
                 "SL: "    + Px(Norm(entry - side * risk)) + "\n" +
                 "TP1: "   + Px(Norm(entry + side * risk)) + "\n" +
                 "TP2: "   + Px(Norm(entry + side * risk * 2)) + "\n" +
                 "TP3: "   + Px(Norm(entry + side * risk * 3)) + "\n\n" +
                 "Index synthetic: harga dijana algoritma broker.\n" +
                 "Bukan nasihat kewangan. Guna risk management sendiri.";
   if(!SendTelegram(text))
      return;
   sigSide  = side;
   sigHit   = 0;
   sigEntry = entry;
   sigRisk  = risk;
   sigSl    = entry - side * risk;
  }

void TrackSignal()
  {
   if(sigSide == 0)
      return;
   double price = SymbolInfoDouble(_Symbol, sigSide > 0 ? SYMBOL_BID : SYMBOL_ASK);
   if(price <= 0)
      return;
   string name = (sigSide > 0 ? "BUY " : "SELL ") + _Symbol + " @ " + Px(sigEntry);

   if((price - sigSl) * sigSide <= 0)
     {
      string after = sigHit > 0 ? " selepas TP" + IntegerToString(sigHit) : "";
      sigSide = 0;
      SendTelegram(name + "\nKena SL" + after);
      return;
     }
   int hit = (int)MathMin(3, MathFloor((price - sigEntry) * sigSide / sigRisk + 1e-9));
   if(hit > sigHit)
     {
      sigHit = hit;
      if(hit == 3)
         sigSide = 0;
      SendTelegram(name + "\nTP" + IntegerToString(hit) + " kena");
     }
  }

string UrlEncode(const string text)
  {
   uchar bytes[];
   int n = StringToCharArray(text, bytes, 0, WHOLE_ARRAY, CP_UTF8) - 1; // tanpa null
   string out = "";
   for(int i = 0; i < n; i++)
     {
      uchar c = bytes[i];
      if((c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
         c == '-' || c == '_' || c == '.' || c == '~')
         out += CharToString(c);
      else
         out += StringFormat("%%%02X", c);
     }
   return(out);
  }

bool SendTelegram(const string text)
  {
   string body = "chat_id=" + UrlEncode(InpChatId) + "&text=" + UrlEncode(text);
   char data[], result[];
   string headers;
   int n = StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(data, n - 1);
   ResetLastError();
   int code = WebRequest("POST", "https://api.telegram.org/bot" + InpToken + "/sendMessage",
                         "Content-Type: application/x-www-form-urlencoded\r\n", 10000,
                         data, result, headers);
   if(code == 200)
      return(true);
   if(code == -1)
      Print("Telegram gagal, error ", GetLastError(),
            ". Benarkan https://api.telegram.org dalam Tools > Options > Expert Advisors.");
   else
      Print("Telegram HTTP ", code, ": ", CharArrayToString(result, 0, WHOLE_ARRAY, CP_UTF8));
   return(false);
  }
