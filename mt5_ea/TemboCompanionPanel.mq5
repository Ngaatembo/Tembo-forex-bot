//+------------------------------------------------------------------+
//|                                          TemboCompanionPanel.mq5 |
//|  Tembo Trade Companion panel for MT5 charts (DISPLAY ONLY).       |
//|  Draws your plan entry/stop/target lines on the chart and shows   |
//|  live R-multiple + suggested stop in a chart comment.             |
//|  It NEVER places, modifies or closes orders. Advisory only —      |
//|  the same rules as Tembo's companion engine (breakeven at +1R,    |
//|  lock +1R at +2R). Attach to the chart of the instrument in your  |
//|  plan, set the inputs, and trade in MT5 as normal.                |
//+------------------------------------------------------------------+
#property copyright "Tembo (self-hosted, open research platform)"
#property version   "1.00"

enum TradeDir { DIR_BUY = 0, DIR_SELL = 1 };

input double   InpEntry      = 0.0;   // Entry price (0 = use current price at attach)
input double   InpStopLoss   = 0.0;   // Stop loss price (required)
input double   InpTakeProfit = 0.0;   // Take profit price (0 = none)
input TradeDir InpDirection  = DIR_BUY;
input double   InpRiskPct    = 1.0;   // Planned risk (% of equity) - display only

string LN_ENTRY = "TC_ENTRY", LN_STOP = "TC_STOP", LN_TARGET = "TC_TARGET", LN_SUGG = "TC_SUGGESTED";

void DrawLine(string name, double price, color col, string label)
  {
   if(price <= 0) { ObjectDelete(0, name); return; }
   if(ObjectFind(0, name) < 0)
      ObjectCreate(0, name, OBJ_HLINE, 0, 0, price);
   ObjectMove(0, name, 0, 0, price);
   ObjectSetInteger(0, name, OBJPROP_COLOR, col);
   ObjectSetInteger(0, name, OBJPROP_STYLE, STYLE_DASH);
   ObjectSetInteger(0, name, OBJPROP_WIDTH, 1);
   ObjectSetString(0, name, OBJPROP_TEXT, label);
  }

double SuggestedStop(double entry, double riskDist, double r)
  {
   if(r < 1.0) return 0.0;
   double lockR = (r < 2.0) ? 0.0 : MathMin(r - 1.0, 3.0);
   return (InpDirection == DIR_BUY) ? entry + lockR * riskDist
                                    : entry - lockR * riskDist;
  }

int OnInit()
  {
   if(InpStopLoss <= 0)
     {
      Print("TemboCompanionPanel: set InpStopLoss (required).");
      return INIT_PARAMETERS_INCORRECT;
     }
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   ObjectDelete(0, LN_ENTRY);
   ObjectDelete(0, LN_STOP);
   ObjectDelete(0, LN_TARGET);
   ObjectDelete(0, LN_SUGG);
   Comment("");
  }

void OnTick()
  {
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick)) return;
   double mid = (tick.bid + tick.ask) / 2.0;
   double entry = (InpEntry > 0) ? InpEntry : mid;
   double riskDist = MathAbs(entry - InpStopLoss);
   if(riskDist <= 0) return;

   double r = (InpDirection == DIR_BUY) ? (mid - entry) / riskDist
                                        : (entry - mid) / riskDist;
   double sugg = SuggestedStop(entry, riskDist, r);
   string dirTxt = (InpDirection == DIR_BUY) ? "BUY" : "SELL";

   DrawLine(LN_ENTRY, entry, clrGold, "ENTRY");
   DrawLine(LN_STOP, InpStopLoss, clrTomato, "STOP");
   DrawLine(LN_TARGET, InpTakeProfit, clrLimeGreen, "TARGET");
   DrawLine(LN_SUGG, sugg, clrDodgerBlue, "SUGGESTED STOP");

   string action = (r <= -1.0) ? "EXIT NOW - stop reached"
                    : (r >= 1.0) ? "PROTECT PROFITS"
                    : (r <= -0.5) ? "WATCH CLOSE - losing, do not add"
                    : "HOLD PLAN";
   Comment("TEMBO COMPANION (display only - no orders)\n",
           _Symbol, " ", dirTxt, " | Now: ", DoubleToString(mid, _Digits), "\n",
           "R: ", DoubleToString(r, 2), " | Action: ", action, "\n",
           "Entry: ", DoubleToString(entry, _Digits),
           "  Stop: ", DoubleToString(InpStopLoss, _Digits),
           "  Risk: ", DoubleToString(InpRiskPct, 2), "%\n",
           (sugg > 0 ? "Suggested stop: " + DoubleToString(sugg, _Digits) : "Suggested stop: (at +1R)"));
  }
//+------------------------------------------------------------------+
