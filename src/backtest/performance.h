#pragma once

#include <cstddef>
#include <vector>

#include "backtest/strategy.h"

namespace barcola {

constexpr int TRADING_DAYS_PER_YEAR = 252;
constexpr double DEFAULT_RISK_FREE_RATE = 0.05;

struct TradeStatistics {
    size_t totalTrades = 0;
    size_t winningTrades = 0;
    size_t losingTrades = 0;
    double winRate = 0.0;
    double avgWin = 0.0;
    double avgLoss = 0.0;
    // Gross wins / gross losses. 0 with no trades; +infinity with wins and no losses.
    double profitFactor = 0.0;
    double avgHoldDays = 0.0;  // calendar days
};

// Compound annual growth rate for `totalReturn` earned over `periods` daily returns
// (one fewer than the number of bars). Returns 0 for zero periods and -1 for a total loss.
[[nodiscard]] double annualizeReturn(double totalReturn, size_t periods);

[[nodiscard]] double calculateSharpeRatio(const std::vector<double>& equityCurve,
                                          double riskFreeRate = DEFAULT_RISK_FREE_RATE);

// Annualized Sharpe ratio of daily returns: mean excess return over the population standard
// deviation, times sqrt(252). Returns 0 for no returns or zero volatility.
[[nodiscard]] double calculateSharpeRatioFromReturns(const std::vector<double>& dailyReturns,
                                                     double riskFreeRate = DEFAULT_RISK_FREE_RATE);

[[nodiscard]] double calculateMaxDrawdown(const std::vector<double>& equityCurve);

[[nodiscard]] double calculateSortinoRatio(const std::vector<double>& equityCurve,
                                           double riskFreeRate = DEFAULT_RISK_FREE_RATE);

[[nodiscard]] double calculateCalmarRatio(const std::vector<double>& equityCurve);

// A trade wins when it makes money after slippage and both commissions (pnl > 0). Every report
// that counts wins uses this, so a price rise smaller than the commissions counts as a loss.
[[nodiscard]] inline bool isWinningTrade(const Trade& trade) {
    return trade.pnl > 0.0;
}

[[nodiscard]] TradeStatistics analyzeTradeHistory(const std::vector<Trade>& trades);

}  // namespace barcola
