"""
Grid Trading Bot - Main Entry Point.
CLI interface for Binance Grid Trading Bot.
"""

import os
import sys
import configparser
import logging
import signal
import time
from binance.client import Client
from utils import (
    setup_logging,
    get_api_credentials,
    load_state,
    save_state,
    check_stop_signal
)
from scanner import MarketScanner
from risk_manager import RiskManager
from grid_trader import GridTrader


class GridTradingBot:
    """Main Grid Trading Bot class."""
    
    def __init__(self, config_file: str = "config.ini"):
        """
        Initialize Grid Trading Bot.
        
        Args:
            config_file: Path to configuration file
        """
        # Load configuration
        self.config = configparser.ConfigParser()
        if not os.path.exists(config_file):
            raise FileNotFoundError(f"Configuration file not found: {config_file}")
        
        self.config.read(config_file, encoding='utf-8')
        
        # Setup logging
        self.logger = setup_logging(log_file="bot.log", log_level=logging.INFO)
        self.logger.info("=" * 60)
        self.logger.info("Grid Trading Bot Starting...")
        self.logger.info("=" * 60)
        
        # Initialize variables
        self.client = None
        self.state = None
        self.risk_manager = None
        self.grid_trader = None
        self.running = False
        
        # Setup signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.running = False
        if self.grid_trader:
            self.grid_trader.stop()
    
    def _initialize_client(self, testnet: bool = False) -> None:
        """
        Initialize Binance API client.
        
        Args:
            testnet: If True, use Binance Testnet API
        """
        try:
            api_key, api_secret = get_api_credentials()
            
            if testnet:
                # Use Binance Testnet
                # Note: For Spot trading, testnet endpoint is https://testnet.binance.vision/api
                # python-binance may not support testnet=True for spot, so we use base_url
                try:
                    # Try using testnet parameter first
                    self.client = Client(
                        api_key=api_key,
                        api_secret=api_secret,
                        testnet=True
                    )
                    self.logger.info("Using Binance TESTNET API (testnet=True)")
                except:
                    # Fallback to base_url if testnet parameter doesn't work
                    self.client = Client(
                        api_key=api_key,
                        api_secret=api_secret,
                        base_url="https://testnet.binance.vision/api"
                    )
                    self.logger.info("Using Binance TESTNET API (base_url)")
            else:
                # Use Binance Mainnet (default)
                self.client = Client(api_key, api_secret)
                self.logger.info("Using Binance MAINNET API")
            
            # Test connection
            self.client.ping()
            self.logger.info("Successfully connected to Binance API")
            
        except Exception as e:
            self.logger.error(f"Error initializing Binance client: {e}")
            raise
    
    def _get_config_value(self, section: str, key: str, default: str = None) -> str:
        """Get configuration value."""
        try:
            return self.config.get(section, key)
        except (configparser.NoSectionError, configparser.NoOptionError):
            return default
    
    def _run_testnet(self) -> None:
        """Run testnet mode - uses Binance Testnet for testing."""
        self.logger.info("=" * 60)
        self.logger.info("Running in TESTNET mode")
        self.logger.info("=" * 60)
        self.logger.warning("TESTNET MODE: Using Binance Testnet API - No real money will be used!")
        
        # Testnet mode works the same as LIVE mode but uses testnet API
        self._run_live(testnet=True)
    
    def _wait_with_check(self, seconds: int) -> None:
        """
        Wait for specified seconds while checking for stop signal.
        
        Args:
            seconds: Number of seconds to wait
        """
        elapsed = 0
        check_interval = 1  # Check every second
        while elapsed < seconds and self.running and not check_stop_signal():
            time.sleep(check_interval)
            elapsed += check_interval
    
    def _run_live(self, testnet: bool = False) -> None:
        """
        Run live trading mode with continuous market scanning.
        
        Args:
            testnet: If True, use Binance Testnet API
        """
        mode_name = "TESTNET" if testnet else "LIVE"
        self.logger.info("=" * 60)
        self.logger.info(f"Running in {mode_name} mode")
        self.logger.info("=" * 60)
        
        if testnet:
            self.logger.warning("=" * 60)
            self.logger.warning("TESTNET MODE: Using Binance Testnet API")
            self.logger.warning("No real money will be used - this is for testing only!")
            self.logger.warning("=" * 60)
        
        try:
            # Initialize client
            self._initialize_client(testnet=testnet)
            
            # Load state
            self.state = load_state("state.json")
            self.logger.info("State loaded")
            
            # Get configuration
            trading_pair = self._get_config_value("main", "trading_pair", "AUTO")
            scan_interval_minutes = int(self._get_config_value("main", "scan_interval_minutes", "5"))
            scan_interval_seconds = scan_interval_minutes * 60
            
            # Initialize risk manager
            risk_config = dict(self.config["risk_management"])
            self.risk_manager = RiskManager(self.client, risk_config, self.state)
            
            # Main loop: continuously scan and trade
            self.running = True
            current_trading_pair = None
            grid_trader = None
            
            try:
                while self.running and not check_stop_signal():
                    try:
                        # Determine trading pair
                        if trading_pair.upper() == "AUTO":
                            self.logger.info("AUTO mode: Scanning market for suitable trading pairs...")
                            scanner_config = dict(self.config["scanner"])
                            scanner = MarketScanner(self.client, scanner_config)
                            
                            top_pairs = scanner.scan_market(top_n=1)
                            if not top_pairs:
                                self.logger.warning(f"No suitable trading pairs found. Will retry in {scan_interval_minutes} minutes...")
                                # Wait for scan interval before retrying
                                self._wait_with_check(scan_interval_seconds)
                                continue
                            
                            selected_pair = top_pairs[0]
                            new_trading_pair = selected_pair["symbol"]
                            lower_bound = selected_pair["recommended_lower_bound"]
                            upper_bound = selected_pair["recommended_upper_bound"]
                            stop_loss_price = selected_pair["recommended_stop_loss"]
                            
                            # If we're already trading this pair, continue
                            if current_trading_pair == new_trading_pair and grid_trader:
                                self.logger.info(f"Already trading {new_trading_pair}. Continuing...")
                                self._wait_with_check(scan_interval_seconds)
                                continue
                            
                            # New pair selected, stop old trader if exists
                            if grid_trader:
                                self.logger.info(f"Stopping trading on {current_trading_pair} to switch to {new_trading_pair}")
                                grid_trader.stop()
                                grid_trader = None
                            
                            current_trading_pair = new_trading_pair
                            self.logger.info(f"Selected trading pair: {current_trading_pair}")
                            self.logger.info(f"Recommended bounds: [{lower_bound:.8f}, {upper_bound:.8f}]")
                            self.logger.info(f"Recommended stop-loss: {stop_loss_price:.8f}")
                        else:
                            # Manual mode - get bounds from config or calculate from market data
                            # Only initialize once for manual mode
                            if current_trading_pair != trading_pair or not grid_trader:
                                grid_config = dict(self.config["grid"])
                                lower_bound = float(grid_config.get("lower_bound", 0))
                                upper_bound = float(grid_config.get("upper_bound", 0))
                                stop_loss_type = risk_config.get("stop_loss_type", "DYNAMIC")
                                stop_loss_value = float(risk_config.get("stop_loss_value", 2.0))
                                
                                # Get market data if needed (for bounds calculation or stop-loss)
                                atr = None
                                if lower_bound == 0 or upper_bound == 0 or stop_loss_type.upper() == "DYNAMIC":
                                    self.logger.info("Fetching market data for bounds/stop-loss calculation...")
                                    scanner_config = dict(self.config["scanner"])
                                    scanner = MarketScanner(self.client, scanner_config)
                                    timeframe = scanner_config.get("candle_timeframe", "4h")
                                    df = scanner.get_klines(trading_pair, timeframe, 100)
                                    
                                    if df.empty:
                                        self.logger.error(f"Failed to get market data for {trading_pair}")
                                        self._wait_with_check(scan_interval_seconds)
                                        continue
                                    
                                    # Calculate indicators
                                    indicators = scanner.calculate_indicators(df)
                                    atr = indicators.get("atr", 0)
                                    current_price = indicators.get("current_price", df['close'].iloc[-1])
                                    
                                    # Calculate bounds if not set
                                    if lower_bound == 0 or upper_bound == 0:
                                        self.logger.info("Calculating bounds from market data...")
                                        support, resistance = scanner.calculate_support_resistance(df)
                                        
                                        # Set bounds
                                        if lower_bound == 0:
                                            if support > 0:
                                                lower_bound = support
                                            elif atr and atr > 0:
                                                lower_bound = current_price - (2 * atr)
                                            else:
                                                lower_bound = current_price * 0.95
                                        
                                        if upper_bound == 0:
                                            if resistance > 0:
                                                upper_bound = resistance
                                            elif atr and atr > 0:
                                                upper_bound = current_price + (2 * atr)
                                            else:
                                                upper_bound = current_price * 1.05
                                        
                                        self.logger.info(f"Calculated bounds: lower={lower_bound:.8f}, upper={upper_bound:.8f}")
                                    else:
                                        self.logger.info(f"Using manual bounds: lower={lower_bound:.8f}, upper={upper_bound:.8f}")
                                
                                # Validate bounds
                                if lower_bound >= upper_bound:
                                    self.logger.error(f"Invalid bounds: lower_bound ({lower_bound}) must be less than upper_bound ({upper_bound})")
                                    self._wait_with_check(scan_interval_seconds)
                                    continue
                                
                                # Calculate stop-loss
                                if stop_loss_type.upper() == "DYNAMIC":
                                    if atr and atr > 0:
                                        stop_loss_price = self.risk_manager.calculate_stop_loss(lower_bound, atr)
                                    else:
                                        # Need to get ATR
                                        scanner_config = dict(self.config["scanner"])
                                        scanner = MarketScanner(self.client, scanner_config)
                                        df = scanner.get_klines(trading_pair, scanner_config.get("candle_timeframe", "4h"), 100)
                                        indicators = scanner.calculate_indicators(df)
                                        atr = indicators.get("atr", 0)
                                        stop_loss_price = self.risk_manager.calculate_stop_loss(lower_bound, atr) if atr > 0 else None
                                else:
                                    stop_loss_price = self.risk_manager.calculate_stop_loss(lower_bound)
                                
                                current_trading_pair = trading_pair
                        
                        # Get grid count (common for both AUTO and MANUAL modes)
                        grid_config = dict(self.config["grid"])
                        grid_count = int(grid_config.get("grid_count", 30))
                        
                        # Verify account balance
                        account = self.client.get_account()
                        usdt_balance = 0.0
                        for balance in account["balances"]:
                            if balance["asset"] == "USDT":
                                usdt_balance = float(balance["free"])
                                break
                        
                        total_capital = float(risk_config.get("total_capital", 1000))
                        if usdt_balance < total_capital:
                            self.logger.warning(
                                f"Insufficient balance: {usdt_balance:.2f} USDT < {total_capital:.2f} USDT"
                            )
                        
                        # Initialize grid trader if not already running
                        if not grid_trader and current_trading_pair:
                            grid_trader = GridTrader(
                                client=self.client,
                                config=dict(self.config),
                                state=self.state,
                                risk_manager=self.risk_manager,
                                trading_pair=current_trading_pair,
                                lower_bound=lower_bound,
                                upper_bound=upper_bound,
                                grid_count=grid_count,
                                stop_loss_price=stop_loss_price
                            )
                            
                            # Start grid trader in a separate thread or run it
                            import threading
                            trader_thread = threading.Thread(target=grid_trader.start, daemon=True)
                            trader_thread.start()
                            self.logger.info(f"Grid trader started for {current_trading_pair}")
                        
                        # Wait for scan interval before next check
                        self._wait_with_check(scan_interval_seconds)
                    
                    except Exception as e:
                        self.logger.error(f"Error in trading loop: {e}")
                        self._wait_with_check(scan_interval_seconds)
                        continue
            except Exception as e:
                self.logger.error(f"Error in live trading: {e}")
                raise
            finally:
                # Stop grid trader if running
                if grid_trader:
                    self.logger.info("Stopping grid trader...")
                    grid_trader.stop()
                self._shutdown()
        except Exception as e:
            self.logger.error(f"Fatal error in live trading: {e}")
            raise
    
    def _shutdown(self) -> None:
        """Shutdown bot and generate performance report."""
        self.logger.info("=" * 60)
        self.logger.info("Shutting down bot...")
        self.logger.info("=" * 60)
        
        try:
            # Generate performance report
            if self.risk_manager and self.state:
                stats = self.risk_manager.get_performance_stats()
                
                self.logger.info("=" * 60)
                self.logger.info("PERFORMANCE REPORT")
                self.logger.info("=" * 60)
                self.logger.info(f"Session Start Balance: {stats['session_start_balance']:.2f} USDT")
                self.logger.info(f"Current Balance: {stats['current_balance']:.2f} USDT")
                self.logger.info(f"Total PnL: {stats['total_pnl']:.2f} USDT ({stats['return_percent']:.2f}%)")
                self.logger.info(f"Total Fees: {stats['total_fees']:.2f} USDT")
                self.logger.info(f"Trade Count: {stats['trade_count']}")
                self.logger.info(f"Winning Trades: {stats['winning_trades']}")
                self.logger.info(f"Losing Trades: {stats['losing_trades']}")
                self.logger.info(f"Win Rate: {stats['win_rate']:.2f}%")
                self.logger.info(f"Average PnL per Trade: {stats['avg_pnl_per_trade']:.4f} USDT")
                self.logger.info("=" * 60)
            
            # Save final state
            if self.state:
                save_state(self.state)
            
            self.logger.info("Bot shutdown complete")
            
        except Exception as e:
            self.logger.error(f"Error during shutdown: {e}")
    
    def run(self) -> None:
        """Run the bot."""
        try:
            # Get mode
            mode = self._get_config_value("main", "mode", "LIVE").upper()
            
            if mode == "TESTNET":
                self._run_testnet()
            elif mode == "LIVE":
                self._run_live(testnet=False)
            else:
                self.logger.error(f"Invalid mode: {mode}. Must be 'LIVE' or 'TESTNET'")
                self.logger.info("TESTNET mode uses Binance Testnet API for safe testing")
                return
                
        except KeyboardInterrupt:
            self.logger.info("Keyboard interrupt received")
            self._shutdown()
        except Exception as e:
            self.logger.error(f"Fatal error: {e}")
            self._shutdown()
            sys.exit(1)


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Grid Trading Bot for Binance")
    parser.add_argument(
        "--config",
        type=str,
        default="config.ini",
        help="Path to configuration file (default: config.ini)"
    )
    
    args = parser.parse_args()
    
    try:
        bot = GridTradingBot(config_file=args.config)
        bot.run()
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

