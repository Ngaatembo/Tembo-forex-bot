//+------------------------------------------------------------------+
//|                                          TemboCompanionPanel.mq5 |
//|  Tembo guidance INSIDE MT5 (DISPLAY ONLY - never trades).         |
//|  Auto-detects your open MANUAL position on this chart symbol,     |
//|  draws entry/SL/TP lines from the real position, and shows live   |
//|  R-multiple + HOLD/PROTECT/EXIT guidance in the chart corner.     |
//|  With no open position it falls back to the plan inputs below.    |
//|  Attach to a chart, trade in MT5 as normal - Tembo guides here.   |
//+------------------------------------------------------------------+
#property copyright "Tembo (self-hosted, open research platform)"
#property version   "2.00"

enum TradeDir { DIR_BUY = 0, DIR_SELL = 1 };

input TradeDir InpDirection  = DIR_BUY;  // Fallback plan direction (no open position)
input double   InpEntry      = 0.0;      // Fallback plan entry (0 = current price)
input double   InpStopLoss   = 0.0;      // Fallback plan stop
input double   InpTakeProfit = 0.0;      // Fallback plan target (0 = none)
input bool     InpOnlyManual = true;     // Only guide manual positions (magic=0)
input double   InpRiskPct    = 0.5;      // Risk % of equity for lot suggestion

string LN_ENTRY = "TC_ENTRY", LN_STOP = "TC_STOP", LN_TARGET = "TC_TARGET", LN_SUGG = "TC_SUGGESTED";

void DrawLine(string name, double price, color col, string label)
  {
   if(price <= 0) { ObjectDelete(0, name); return; }
   if(ObjectFind(0, name) < 0) ObjectCreate(0, name, OBJ_HLINE, 0, 0, price);
   ObjectMove(0, name, 0, 0, price);
   ObjectSetInteger(0, name, OBJPROP_COLOR, col);
   ObjectSetInteger(0, name, OBJPROP_STYLE, STYLE_DASH);
   ObjectSetInteger(0, name, OBJPROP_WIDTH, 1);
   ObjectSetString(0, name, OBJPROP_TEXT, label);
  }

double SuggestedStop(bool isBuy, double entry, double riskDist, double r)
  {
   if(r < 1.0) return 0.0;
   double lockR = (r < 2.0) ? 0.0 : MathMin(r - 1.0, 3.0);
   return isBuy ? entry + lockR * riskDist : entry - lockR * riskDist;
  }

bool FindPosition(ulong &ticket, bool &isBuy, double &entry, double &sl, double &tp, double &vol)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(InpOnlyManual && PositionGetInteger(POSITION_MAGIC) != 0) continue;
      entry = PositionGetDouble(POSITION_PRICE_OPEN);
      sl    = PositionGetDouble(POSITION_SL);
      tp    = PositionGetDouble(POSITION_TP);
      vol   = PositionGetDouble(POSITION_VOLUME);
      isBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      return true;
     }
   return false;
  }

int OnInit() { return INIT_SUCCEEDED; }

void OnDeinit(const int reason)
  {
   ObjectDelete(0, LN_ENTRY); ObjectDelete(0, LN_STOP);
   ObjectDelete(0, LN_TARGET); ObjectDelete(0, LN_SUGG);
   Comment("");
  }

void OnTick()
  {
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick)) return;
   double mid = (tick.bid + tick.ask) / 2.0;

   ulong ticket; bool isBuy; double entry, sl, tp, vol;
   bool live = FindPosition(ticket, isBuy, entry, sl, tp, vol);
   string header;
   if(live)
     {
      isBuy = isBuy; // (dir from position)
      header = "TEMBO COMPANION - LIVE MT5 POSITION #" + IntegerToString((long)ticket);
     }
   else
     {
      isBuy = (InpDirection == DIR_BUY);
      entry = (InpEntry > 0) ? InpEntry : mid;
      sl = InpStopLoss; tp = InpTakeProfit; vol = 0;
      header = "TEMBO COMPANION - PLAN LEVELS (no open manual position)";
     }

   double riskDist = (sl > 0) ? MathAbs(entry - sl) : 0.0;
   double r = 0.0;
   if(riskDist > 0) r = isBuy ? (mid - entry) / riskDist : (entry - mid) / riskDist;
   double sugg = (riskDist > 0) ? SuggestedStop(isBuy, entry, riskDist, r) : 0.0;

   DrawLine(LN_ENTRY, entry, clrGold, "ENTRY");
   DrawLine(LN_STOP, sl, clrTomato, "STOP");
   DrawLine(LN_TARGET, tp, clrLimeGreen, "TARGET");
   DrawLine(LN_SUGG, sugg, clrDodgerBlue, "SUGGESTED STOP");

   // Suggested lot size for InpRiskPct of equity at this stop distance
   // (OrderCalcProfit = loss of 1.0 lot from entry to stop; round DOWN to step).
   string lotTxt = "Lots: (set a stop first)";
   if(riskDist > 0 && entry > 0)
     {
      double equity = AccountInfoDouble(ACCOUNT_EQUITY);
      double riskAmt = equity * InpRiskPct / 100.0;
      double loss1 = 0.0;
      if(OrderCalcProfit(isBuy ? ORDER_TYPE_SELL : ORDER_TYPE_BUY, _Symbol, 1.0, entry, sl, loss1) && loss1 < 0)
        {
         double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
         double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
         double rawLot = riskAmt / MathAbs(loss1);
         double lots = MathFloor(rawLot / step) * step;
         if(lots < minLot) lotTxt = "Lots: below broker minimum at this risk/stop";
         else lotTxt = "Suggested lots: " + DoubleToString(lots, 2) + " (risk " + DoubleToString(InpRiskPct, 2) + "%)";
        }
     }

   string action;
   if(!live && sl <= 0)       action = "SET YOUR PLAN in EA inputs (entry/SL/TP)";
   else if(live && sl <= 0)   action = "WARNING: no stop-loss on this position!";
   else if(r <= -1.0)         action = "EXIT NOW - stop level reached";
   else if(tp > 0 && ((isBuy && mid >= tp) || (!isBuy && mid <= tp))) action = "TARGET REACHED - secure profit";
   else if(r >= 1.0)          action = "PROTECT PROFITS - move stop per blue line";
   else if(r <= -0.5)         action = "WATCH CLOSE - losing, do not add";
   else                       action = "HOLD PLAN";

   Comment(header, "\n",
           _Symbol, " ", (isBuy ? "BUY" : "SELL"), (live ? " " + DoubleToString(vol, 2) + " lots" : ""), " | Now: ", DoubleToString(mid, _Digits), "\n",
           "R: ", DoubleToString(r, 2), " | ", action, "\n",
           "Entry: ", DoubleToString(entry, _Digits), "  Stop: ", DoubleToString(sl, _Digits), "  Target: ", DoubleToString(tp, _Digits), "\n",
           (sugg > 0 ? "Suggested stop: " + DoubleToString(sugg, _Digits) : "Suggested stop: (at +1R)"),
           "\n", lotTxt,
           "\nDisplay only - Tembo never trades for you.");
  }
//+------------------------------------------------------------------+
