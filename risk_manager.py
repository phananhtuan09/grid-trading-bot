"""
Risk Management Module.
Handles position sizing, stop-loss, and drawdown management.
"""

import logging
from typing import Optional, Dict
from binance.client import Client


class RiskManager:
    """Risk Management for Grid Trading Bot."""
    
    def __init__(self, client: Client, config: dict, state: dict):
        """
        Initialize Risk Manager.
        
        Args:
            client: Binance API client
            config: Risk management configuration dictionary
            state: Bot state dictionary
        """
        self.client = client
        self.config = config
        self.state = state
        self.logger = logging.getLogger("GridTradingBot")
        
        # Configuration parameters
        self.total_capital = float(config.get("total_capital", 1000))
        self.risk_per_trade_percent = float(config.get("risk_per_trade_percent", 0.5))
        self.max_drawdown_percent = float(config.get("max_drawdown_percent", 10))
        self.stop_loss_type = config.get("stop_loss_type", "DYNAMIC")
        self.stop_loss_value = float(config.get("stop_loss_value", 2.0))
        self.take_profit_on_breakout = config.get("take_profit_on_breakout", "True").lower() == "true"
        
        # Initialize session balance
        if self.state.get("session_start_balance", 0) == 0:
            self.state["session_start_balance"] = self.total_capital
            self.state["initial_capital"] = self.total_capital
    
    def calculate_position_size(
        self,
        price: float,
        lower_bound: float,
        upper_bound: float,
        grid_count: int
    ) -> float:
        """
        Calculate position size (quantity) for each grid order.
        
        Args:
            price: Current price
            lower_bound: Lower bound of grid
            upper_bound: Upper bound of grid
            grid_count: Number of grid levels
            
        Returns:
            Quantity per order
        """
        try:
            # Calculate risk per order
            risk_per_order = self.total_capital * (self.risk_per_trade_percent / 100)
            
            # Calculate price range per grid
            price_range = upper_bound - lower_bound
            price_per_grid = price_range / grid_count
            
            # Calculate quantity based on risk
            # Risk = quantity * price_per_grid
            # quantity = risk / price_per_grid
            quantity = risk_per_order / price_per_grid
            
            # Ensure we don't exceed available capital
            # Total capital needed = quantity * price * grid_count / 2 (assuming half buy, half sell)
            total_capital_needed = (quantity * price * grid_count) / 2
            
            if total_capital_needed > self.total_capital:
                # Adjust quantity to fit available capital
                quantity = (self.total_capital * 2) / (price * grid_count)
            
            self.logger.info(
                f"Calculated position size: {quantity:.6f} per order "
                f"(risk: {risk_per_order:.2f} USDT per trade)"
            )
            
            return quantity
            
        except Exception as e:
            self.logger.error(f"Error calculating position size: {e}")
            # Fallback to conservative size
            return (self.total_capital * 0.01) / price
    
    def calculate_stop_loss(
        self,
        lower_bound: float,
        atr: Optional[float] = None,
        current_price: Optional[float] = None
    ) -> float:
        """
        Calculate stop-loss price.
        
        Args:
            lower_bound: Lower bound of grid
            atr: Average True Range (for dynamic stop-loss)
            current_price: Current price (for dynamic stop-loss)
            
        Returns:
            Stop-loss price
        """
        if self.stop_loss_type.upper() == "DYNAMIC" and atr is not None:
            # Dynamic stop-loss: lower_bound - (stop_loss_value * ATR)
            stop_loss = lower_bound - (self.stop_loss_value * atr)
            self.logger.info(
                f"Dynamic stop-loss calculated: {stop_loss:.8f} "
                f"(lower_bound: {lower_bound:.8f}, ATR: {atr:.8f}, multiplier: {self.stop_loss_value})"
            )
            return stop_loss
        else:
            # Fixed stop-loss
            if self.stop_loss_type.upper() == "FIXED":
                stop_loss = self.stop_loss_value
            else:
                # Default: percentage below lower bound
                stop_loss = lower_bound * (1 - self.stop_loss_value / 100)
            
            self.logger.info(f"Fixed stop-loss: {stop_loss:.8f}")
            return stop_loss
    
    def check_stop_loss(self, current_price: float, stop_loss_price: float) -> bool:
        """
        Check if stop-loss is triggered.
        
        Args:
            current_price: Current market price
            stop_loss_price: Stop-loss price
            
        Returns:
            True if stop-loss is triggered, False otherwise
        """
        if current_price <= stop_loss_price:
            self.logger.warning(
                f"Stop-loss triggered! Current price: {current_price:.8f}, "
                f"Stop-loss: {stop_loss_price:.8f}"
            )
            return True
        return False
    
    def check_max_drawdown(self) -> bool:
        """
        Check if max drawdown is exceeded.
        
        Returns:
            True if max drawdown is exceeded, False otherwise
        """
        session_start_balance = self.state.get("session_start_balance", self.total_capital)
        total_pnl = self.state.get("total_pnl", 0.0)
        current_balance = session_start_balance + total_pnl
        
        # Calculate drawdown
        drawdown = session_start_balance - current_balance
        drawdown_percent = (drawdown / session_start_balance) * 100 if session_start_balance > 0 else 0
        
        if drawdown_percent >= self.max_drawdown_percent:
            self.logger.error(
                f"Max drawdown exceeded! Drawdown: {drawdown_percent:.2f}%, "
                f"Max allowed: {self.max_drawdown_percent}%"
            )
            return True
        
        return False
    
    def update_pnl(self, trade_pnl: float, fees: float) -> None:
        """
        Update total PnL and trade statistics.
        
        Args:
            trade_pnl: PnL from a single trade
            fees: Trading fees
        """
        self.state["total_pnl"] = self.state.get("total_pnl", 0.0) + trade_pnl
        self.state["total_fees"] = self.state.get("total_fees", 0.0) + fees
        self.state["trade_count"] = self.state.get("trade_count", 0) + 1
        
        if trade_pnl > 0:
            self.state["winning_trades"] = self.state.get("winning_trades", 0) + 1
        
        self.logger.info(
            f"PnL updated: Trade PnL: {trade_pnl:.4f} USDT, "
            f"Fees: {fees:.4f} USDT, Total PnL: {self.state['total_pnl']:.4f} USDT"
        )
    
    def get_performance_stats(self) -> Dict:
        """
        Get performance statistics.
        
        Returns:
            Dictionary with performance statistics
        """
        session_start_balance = self.state.get("session_start_balance", self.total_capital)
        total_pnl = self.state.get("total_pnl", 0.0)
        total_fees = self.state.get("total_fees", 0.0)
        trade_count = self.state.get("trade_count", 0)
        winning_trades = self.state.get("winning_trades", 0)
        
        # Calculate metrics
        win_rate = (winning_trades / trade_count * 100) if trade_count > 0 else 0
        avg_pnl_per_trade = (total_pnl / trade_count) if trade_count > 0 else 0
        current_balance = session_start_balance + total_pnl
        return_percent = (total_pnl / session_start_balance * 100) if session_start_balance > 0 else 0
        
        return {
            "session_start_balance": session_start_balance,
            "current_balance": current_balance,
            "total_pnl": total_pnl,
            "total_fees": total_fees,
            "trade_count": trade_count,
            "winning_trades": winning_trades,
            "losing_trades": trade_count - winning_trades,
            "win_rate": win_rate,
            "avg_pnl_per_trade": avg_pnl_per_trade,
            "return_percent": return_percent
        }
    
    def check_breakout(
        self,
        current_price: float,
        upper_bound: float
    ) -> bool:
        """
        Check if price has broken above upper bound (breakout).
        
        Args:
            current_price: Current market price
            upper_bound: Upper bound of grid
            
        Returns:
            True if breakout detected, False otherwise
        """
        if self.take_profit_on_breakout and current_price > upper_bound:
            self.logger.info(
                f"Breakout detected! Current price: {current_price:.8f}, "
                f"Upper bound: {upper_bound:.8f}"
            )
            return True
        return False

