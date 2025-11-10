"""
Grid Trading Core Module.
Handles grid order placement, monitoring, and execution.
"""

import logging
import time
import json
from typing import Dict, List, Optional, Tuple
from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceOrderException
from utils import retry_api_call, save_state, check_stop_signal
from risk_manager import RiskManager
from decimal import Decimal, ROUND_DOWN, getcontext


class GridTrader:
    """Grid Trading Core Engine."""
    
    def __init__(
        self,
        client: Client,
        config: dict,
        state: dict,
        risk_manager: RiskManager,
        trading_pair: str,
        lower_bound: float,
        upper_bound: float,
        grid_count: int,
        stop_loss_price: float
    ):
        """
        Initialize Grid Trader.
        
        Args:
            client: Binance API client
            config: Configuration dictionary
            state: Bot state dictionary
            risk_manager: Risk Manager instance
            trading_pair: Trading pair symbol
            lower_bound: Lower bound of grid
            upper_bound: Upper bound of grid
            grid_count: Number of grid levels
            stop_loss_price: Stop-loss price
        """
        self.client = client
        self.config = config
        self.state = state
        self.risk_manager = risk_manager
        self.trading_pair = trading_pair
        self.lower_bound = lower_bound
        self.upper_bound = upper_bound
        self.grid_count = grid_count
        self.stop_loss_price = stop_loss_price
        
        self.logger = logging.getLogger("GridTradingBot")
        self.running = False
        
        # Get trading pair info
        self._get_symbol_info()
        
        # Calculate grid levels
        self.grid_levels = self._calculate_grid_levels()
        
        # Calculate position size
        current_price = (lower_bound + upper_bound) / 2
        self.quantity_per_order = risk_manager.calculate_position_size(
            current_price, lower_bound, upper_bound, grid_count
        )
        
        # Round quantity to symbol's step size
        self.quantity_per_order = self._round_quantity(self.quantity_per_order)
        
        self.logger.info(
            f"Grid Trader initialized: {trading_pair}, "
            f"Bounds: [{lower_bound:.8f}, {upper_bound:.8f}], "
            f"Grid levels: {grid_count}, Quantity: {self.quantity_per_order:.8f}"
        )
    
    def _get_symbol_info(self) -> None:
        """Get trading symbol information from Binance."""
        try:
            exchange_info = self.client.get_exchange_info()
            symbol_info = next(
                (s for s in exchange_info["symbols"] if s["symbol"] == self.trading_pair),
                None
            )
            
            if not symbol_info:
                raise ValueError(f"Symbol {self.trading_pair} not found")
            
            # Initialize defaults
            self.min_qty = 0.0
            self.max_qty = 0.0
            self.step_size = 0.0
            self.min_price = 0.0
            self.tick_size = 0.0
            self.min_notional = 10.0  # Default minimum notional (10 USDT)
            
            # Extract filters
            for filter_item in symbol_info["filters"]:
                if filter_item["filterType"] == "LOT_SIZE":
                    self.min_qty = float(filter_item["minQty"])
                    self.max_qty = float(filter_item["maxQty"])
                    self.step_size = float(filter_item["stepSize"])
                elif filter_item["filterType"] == "PRICE_FILTER":
                    self.min_price = float(filter_item["minPrice"])
                    self.tick_size = float(filter_item["tickSize"])
                elif filter_item["filterType"] == "MIN_NOTIONAL":
                    self.min_notional = float(filter_item["minNotional"])
                elif filter_item["filterType"] == "NOTIONAL":
                    # Some symbols use NOTIONAL instead of MIN_NOTIONAL
                    self.min_notional = float(filter_item.get("minNotional", filter_item.get("notional", 10.0)))
            
            self.logger.info(
                f"Symbol info: min_qty={self.min_qty}, step_size={self.step_size}, "
                f"tick_size={self.tick_size}, min_notional={self.min_notional}"
            )
            
        except Exception as e:
            self.logger.error(f"Error getting symbol info: {e}")
            raise
    
    def _round_quantity(self, quantity: float) -> float:
        """Round quantity to symbol's step size using Decimal and floor to step."""
        if quantity < self.min_qty:
            return self.min_qty
        
        # Use Decimal for precise step rounding
        getcontext().prec = 28
        step = Decimal(str(self.step_size))
        qty = Decimal(str(quantity))
        # Floor to step size: floor(qty / step) * step
        steps = (qty / step).to_integral_value(rounding=ROUND_DOWN)
        rounded = steps * step
        # Clamp to bounds
        rounded_f = float(rounded)
        return max(self.min_qty, min(rounded_f, self.max_qty))

    def _format_quantity(self, quantity: float) -> str:
        """Format quantity string matching step_size precision to avoid extra decimals."""
        step_str = f"{self.step_size:.10f}".rstrip('0').rstrip('.')
        if '.' in step_str:
            precision = len(step_str.split('.')[1])
        else:
            precision = 0
        return f"{quantity:.{precision}f}"
    
    def _round_price(self, price: float) -> float:
        """Round price to symbol's tick size using Decimal and floor to tick."""
        getcontext().prec = 28
        tick = Decimal(str(self.tick_size))
        pr = Decimal(str(price))
        steps = (pr / tick).to_integral_value(rounding=ROUND_DOWN)
        rounded = steps * tick
        return max(self.min_price, float(rounded))
    
    def _calculate_grid_levels(self) -> List[float]:
        """Calculate grid price levels."""
        price_range = self.upper_bound - self.lower_bound
        step = price_range / self.grid_count
        
        levels = []
        for i in range(self.grid_count + 1):
            level = self.lower_bound + (i * step)
            levels.append(self._round_price(level))
        
        return levels
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def _place_order(
        self,
        side: str,
        price: float,
        quantity: float
    ) -> Optional[Dict]:
        """
        Place a limit order.
        
        Args:
            side: 'BUY' or 'SELL'
            price: Order price
            quantity: Order quantity
            
        Returns:
            Order result dictionary or None
        """
        try:
            # Round price and quantity
            price = self._round_price(price)
            quantity = self._round_quantity(quantity)
            
            # Check minimum notional
            notional = price * quantity
            if notional < self.min_notional:
                self.logger.warning(
                    f"Order notional too small: {notional:.8f} < {self.min_notional:.8f}"
                )
                return None
            
            # Format quantity as string to avoid floating precision issues on API side
            order = self.client.create_order(
                symbol=self.trading_pair,
                side=side,
                type="LIMIT",
                timeInForce="GTC",
                quantity=self._format_quantity(quantity),
                price=price,
                recvWindow=60000
            )
            
            self.logger.info(
                f"Order placed: {side} {quantity:.8f} {self.trading_pair} @ {price:.8f}"
            )
            
            return order
            
        except BinanceOrderException as e:
            self.logger.error(f"Order error: {e}")
            return None
        except BinanceAPIException as e:
            if getattr(e, "code", None) == -2015:
                self.logger.error(
                    "Binance API rejected the order with code -2015 (Invalid API-key/IP/permissions). "
                    "Please verify that your Binance Testnet API key has 'Enable Spot Trading' permission "
                    "and that you are using the Testnet key/secret."
                )
            raise
        except Exception as e:
            self.logger.error(f"Error placing order: {e}")
            raise
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def _cancel_order(self, order_id: int) -> bool:
        """
        Cancel an order.
        
        Args:
            order_id: Order ID to cancel
            
        Returns:
            True if successful, False otherwise
        """
        try:
            self.client.cancel_order(symbol=self.trading_pair, orderId=order_id, recvWindow=60000)
            self.logger.info(f"Order cancelled: {order_id}")
            return True
        except Exception as e:
            self.logger.warning(f"Error cancelling order {order_id}: {e}")
            return False
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def _get_open_orders(self) -> List[Dict]:
        """Get all open orders for the trading pair."""
        try:
            orders = self.client.get_open_orders(symbol=self.trading_pair, recvWindow=60000)
            return orders
        except Exception as e:
            self.logger.error(f"Error getting open orders: {e}")
            return []
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def _get_current_price(self) -> float:
        """Get current market price."""
        try:
            ticker = self.client.get_ticker(symbol=self.trading_pair)
            return float(ticker["lastPrice"])
        except Exception as e:
            self.logger.error(f"Error getting current price: {e}")
            raise
    
    def _initialize_grid(self) -> None:
        """Initialize grid by placing initial buy orders below current price."""
        try:
            current_price = self._get_current_price()
            self.logger.info(f"Current price: {current_price:.8f}")
            
            # Find grid levels below current price
            buy_levels = [level for level in self.grid_levels if level < current_price]
            buy_levels.sort(reverse=True)  # Highest first
            
            # Place buy orders at these levels
            placed_orders = 0
            for level in buy_levels[:self.grid_count // 2]:
                order = self._place_order("BUY", level, self.quantity_per_order)
                if order:
                    order_id = order["orderId"]
                    self.state["active_orders"][str(order_id)] = {
                        "orderId": order_id,
                        "side": "BUY",
                        "price": level,
                        "quantity": self.quantity_per_order,
                        "filled_quantity": 0.0,
                        "status": order["status"]
                    }
                    placed_orders += 1
                    time.sleep(0.1)  # Small delay to avoid rate limits
            
            self.logger.info(f"Initialized grid with {placed_orders} buy orders")
            save_state(self.state)
            
        except Exception as e:
            self.logger.error(f"Error initializing grid: {e}")
            raise
    
    def _handle_filled_order(self, order: Dict) -> None:
        """
        Handle a filled order and place corresponding order.
        
        Args:
            order: Filled order dictionary
        """
        try:
            order_id = str(order["orderId"])
            side = order["side"]
            price = float(order["price"])
            filled_qty = float(order["executedQty"])
            commission = float(order.get("cummulativeQuoteQty", 0)) * 0.001  # 0.1% fee estimate
            
            # Get related buy price from state before removing (for SELL orders)
            related_buy_price = None
            if order_id in self.state.get("active_orders", {}):
                related_buy_price = self.state["active_orders"][order_id].get("related_buy_price")
            
            # Remove from active orders
            if order_id in self.state["active_orders"]:
                del self.state["active_orders"][order_id]
            
            # Add to filled orders
            self.state["filled_orders"].append({
                "orderId": order["orderId"],
                "side": side,
                "price": price,
                "quantity": filled_qty,
                "timestamp": order.get("time", int(time.time() * 1000))
            })
            
            # Place opposite order
            if side == "BUY":
                # Find next sell level above
                sell_levels = [level for level in self.grid_levels if level > price]
                if sell_levels:
                    sell_price = min(sell_levels)
                    sell_order = self._place_order("SELL", sell_price, filled_qty)
                    if sell_order:
                        sell_order_id = sell_order["orderId"]
                        self.state["active_orders"][str(sell_order_id)] = {
                            "orderId": sell_order_id,
                            "side": "SELL",
                            "price": sell_price,
                            "quantity": filled_qty,
                            "filled_quantity": 0.0,
                            "status": sell_order["status"],
                            "related_buy_price": price
                        }
                        
                        # Calculate potential PnL
                        potential_pnl = (sell_price - price) * filled_qty - (commission * 2)
                        self.logger.info(
                            f"Buy order filled: {filled_qty:.8f} @ {price:.8f}, "
                            f"Placed sell order @ {sell_price:.8f}, "
                            f"Potential PnL: {potential_pnl:.4f} USDT"
                        )
                
                # Place new buy order at lower level
                buy_levels = [level for level in self.grid_levels if level < price]
                if buy_levels:
                    buy_price = max(buy_levels)
                    buy_order = self._place_order("BUY", buy_price, self.quantity_per_order)
                    if buy_order:
                        buy_order_id = buy_order["orderId"]
                        self.state["active_orders"][str(buy_order_id)] = {
                            "orderId": buy_order_id,
                            "side": "BUY",
                            "price": buy_price,
                            "quantity": self.quantity_per_order,
                            "filled_quantity": 0.0,
                            "status": buy_order["status"]
                        }
            
            elif side == "SELL":
                # Calculate actual PnL
                buy_price = related_buy_price
                
                if not buy_price:
                    # Try to find related buy order from filled orders
                    filled_orders = self.state.get("filled_orders", [])
                    for filled in reversed(filled_orders):
                        if filled["side"] == "BUY" and filled["price"] < price:
                            buy_price = filled["price"]
                            break
                
                if buy_price:
                    trade_pnl = (price - buy_price) * filled_qty - (commission * 2)
                    self.risk_manager.update_pnl(trade_pnl, commission * 2)
                    self.logger.info(
                        f"Sell order filled: {filled_qty:.8f} @ {price:.8f}, "
                        f"Buy price: {buy_price:.8f}, PnL: {trade_pnl:.4f} USDT"
                    )
                
                # Place new sell order at higher level
                sell_levels = [level for level in self.grid_levels if level > price]
                if sell_levels:
                    sell_price = min(sell_levels)
                    sell_order = self._place_order("SELL", sell_price, self.quantity_per_order)
                    if sell_order:
                        sell_order_id = sell_order["orderId"]
                        self.state["active_orders"][str(sell_order_id)] = {
                            "orderId": sell_order_id,
                            "side": "SELL",
                            "price": sell_price,
                            "quantity": self.quantity_per_order,
                            "filled_quantity": 0.0,
                            "status": sell_order["status"]
                        }
                
                # Place new buy order at lower level
                buy_levels = [level for level in self.grid_levels if level < price]
                if buy_levels:
                    buy_price = max(buy_levels)
                    buy_order = self._place_order("BUY", buy_price, self.quantity_per_order)
                    if buy_order:
                        buy_order_id = buy_order["orderId"]
                        self.state["active_orders"][str(buy_order_id)] = {
                            "orderId": buy_order_id,
                            "side": "BUY",
                            "price": buy_price,
                            "quantity": self.quantity_per_order,
                            "filled_quantity": 0.0,
                            "status": buy_order["status"]
                        }
            
            save_state(self.state)
            
        except Exception as e:
            self.logger.error(f"Error handling filled order: {e}")
    
    def _check_orders(self) -> None:
        """Check order status and handle filled orders."""
        try:
            # Get open orders from exchange
            open_orders = self._get_open_orders()
            open_order_ids = {str(order["orderId"]) for order in open_orders}
            
            # Check state orders
            state_order_ids = set(self.state.get("active_orders", {}).keys())
            
            # Find filled orders (in state but not in exchange)
            filled_order_ids = state_order_ids - open_order_ids
            
            # Handle filled orders
            for order_id in filled_order_ids:
                order_info = self.state["active_orders"].get(order_id)
                if order_info:
                    # Get full order details from exchange history
                    try:
                        order = self.client.get_order(
                            symbol=self.trading_pair,
                            orderId=int(order_id)
                        )
                        if order["status"] == "FILLED":
                            self._handle_filled_order(order)
                    except Exception as e:
                        self.logger.warning(f"Error getting order {order_id}: {e}")
            
            # Find orphaned orders (in exchange but not in state)
            orphaned_order_ids = open_order_ids - state_order_ids
            for order_id in orphaned_order_ids:
                order = next((o for o in open_orders if str(o["orderId"]) == order_id), None)
                if order:
                    self.logger.warning(f"Found orphaned order: {order_id}, cancelling...")
                    self._cancel_order(int(order_id))
            
        except Exception as e:
            self.logger.error(f"Error checking orders: {e}")
    
    def _cancel_all_orders(self) -> None:
        """Cancel all open orders."""
        try:
            open_orders = self._get_open_orders()
            for order in open_orders:
                self._cancel_order(order["orderId"])
                time.sleep(0.1)
            
            self.logger.info(f"Cancelled {len(open_orders)} orders")
        except Exception as e:
            self.logger.error(f"Error cancelling all orders: {e}")
    
    def start(self) -> None:
        """Start grid trading."""
        self.logger.info("Starting grid trading...")
        self.running = True
        
        try:
            # Initialize grid
            self._initialize_grid()
            
            # Main trading loop
            loop_count = 0
            while self.running:
                loop_count += 1
                
                # Check stop conditions
                if check_stop_signal():
                    self.logger.info("Stop signal detected")
                    break
                
                # Check stop-loss
                try:
                    current_price = self._get_current_price()
                    if self.risk_manager.check_stop_loss(current_price, self.stop_loss_price):
                        self.logger.warning("Stop-loss triggered, shutting down...")
                        break
                except Exception as e:
                    self.logger.warning(f"Error checking stop-loss: {e}")
                
                # Check max drawdown
                if self.risk_manager.check_max_drawdown():
                    self.logger.warning("Max drawdown exceeded, shutting down...")
                    break
                
                # Check breakout
                if self.risk_manager.check_breakout(current_price, self.upper_bound):
                    self.logger.info("Breakout detected, taking profit and shutting down...")
                    break
                
                # Check orders
                self._check_orders()
                
                # Save state periodically
                if loop_count % 10 == 0:
                    save_state(self.state)
                    # Periodic PnL summary
                    try:
                        stats = self.risk_manager.get_performance_stats()
                        self.logger.info(
                            f"PnL summary: Total PnL={stats['total_pnl']:.4f} USDT, "
                            f"Fees={stats['total_fees']:.4f} USDT, "
                            f"Trades={stats['trade_count']}, "
                            f"Balance={stats['current_balance']:.2f} USDT"
                        )
                    except Exception as e:
                        self.logger.warning(f"Could not compute PnL summary: {e}")
                
                # Sleep to avoid rate limits
                time.sleep(2)  # Check every 2 seconds
                
        except KeyboardInterrupt:
            self.logger.info("Keyboard interrupt received")
        except Exception as e:
            self.logger.error(f"Error in trading loop: {e}")
        finally:
            self.stop()
    
    def stop(self) -> None:
        """Stop grid trading and cleanup."""
        self.logger.info("Stopping grid trading...")
        self.running = False
        
        # Cancel all orders
        self._cancel_all_orders()
        
        # Save final state
        save_state(self.state)
        
        self.logger.info("Grid trading stopped")

