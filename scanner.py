"""
Market Scanner Module.
Scans Binance market for trading pairs suitable for Grid Trading strategy.
"""

import logging
import pandas as pd
import pandas_ta as ta
from typing import List, Dict, Optional, Tuple
from binance.client import Client
from utils import retry_api_call


class MarketScanner:
    """Market Scanner for finding suitable trading pairs for Grid Trading."""
    
    def __init__(self, client: Client, config: dict):
        """
        Initialize Market Scanner.
        
        Args:
            client: Binance API client
            config: Scanner configuration dictionary
        """
        self.client = client
        self.config = config
        self.logger = logging.getLogger("GridTradingBot")
        
        # Configuration parameters
        self.min_24h_volume_usdt = float(config.get("min_24h_volume_usdt", 50000000))
        self.adx_threshold = float(config.get("adx_threshold", 25))
        self.min_atr_percent = float(config.get("min_atr_percent", 1))
        self.max_atr_percent = float(config.get("max_atr_percent", 8))
        self.candle_timeframe = config.get("candle_timeframe", "4h")
        self.candle_limit = int(config.get("candle_limit", 100))
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def get_all_usdt_pairs(self) -> List[str]:
        """
        Get all USDT trading pairs from Binance.
        
        Returns:
            List of trading pair symbols
        """
        try:
            ticker_info = self.client.get_exchange_info()
            usdt_pairs = []
            for symbol in ticker_info["symbols"]:
                # Check if symbol ends with USDT
                if not symbol["symbol"].endswith("USDT"):
                    continue
                
                # Check if status is TRADING
                if symbol["status"] != "TRADING":
                    continue
                
                # Check permissions - handle both mainnet and testnet
                # Mainnet has permissions list with "SPOT", testnet may have empty list
                permissions = symbol.get("permissions", [])
                if permissions:
                    # Mainnet: check if SPOT is in permissions
                    if "SPOT" not in permissions:
                        continue
                # Testnet: if permissions is empty, assume SPOT is allowed
                # (testnet may not have permissions field or it's empty)
                
                usdt_pairs.append(symbol["symbol"])
            
            self.logger.info(f"Found {len(usdt_pairs)} USDT trading pairs")
            return usdt_pairs
        except Exception as e:
            self.logger.error(f"Error getting USDT pairs: {e}")
            raise
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def get_24h_volume(self, symbol: str) -> float:
        """
        Get 24h volume for a trading pair.
        
        Args:
            symbol: Trading pair symbol
            
        Returns:
            24h volume in USDT
        """
        try:
            ticker = self.client.get_ticker(symbol=symbol)
            return float(ticker["quoteVolume"])  # quoteVolume is in USDT
        except Exception as e:
            self.logger.warning(f"Error getting 24h volume for {symbol}: {e}")
            return 0.0
    
    @retry_api_call(max_retries=3, timeout=10.0)
    def get_klines(self, symbol: str, interval: str, limit: int) -> pd.DataFrame:
        """
        Get klines (candlestick data) for a trading pair.
        
        Args:
            symbol: Trading pair symbol
            interval: Time interval (e.g., '4h', '1d')
            limit: Number of candles to retrieve
            
        Returns:
            DataFrame with OHLCV data
        """
        try:
            klines = self.client.get_klines(symbol=symbol, interval=interval, limit=limit)
            df = pd.DataFrame(klines, columns=[
                'timestamp', 'open', 'high', 'low', 'close', 'volume',
                'close_time', 'quote_volume', 'trades', 'taker_buy_base',
                'taker_buy_quote', 'ignore'
            ])
            
            # Convert to numeric
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = pd.to_numeric(df[col])
            
            # Convert timestamp to datetime
            df['datetime'] = pd.to_datetime(df['timestamp'], unit='ms')
            df.set_index('datetime', inplace=True)
            
            return df[['open', 'high', 'low', 'close', 'volume']]
            
        except Exception as e:
            self.logger.warning(f"Error getting klines for {symbol}: {e}")
            return pd.DataFrame()
    
    def calculate_indicators(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        Calculate technical indicators (ADX, ATR) from price data.
        
        Args:
            df: DataFrame with OHLCV data
            
        Returns:
            Dictionary with indicator values
        """
        if df.empty or len(df) < 14:
            return {"adx": 999, "atr": 0, "atr_percent": 0}
        
        try:
            # Calculate ADX (Average Directional Index)
            adx_result = ta.adx(df['high'], df['low'], df['close'], length=14)
            if adx_result is not None and not adx_result.empty:
                adx = adx_result['ADX_14'].iloc[-1]
                if pd.isna(adx):
                    adx = 999
            else:
                adx = 999
            
            # Calculate ATR (Average True Range)
            atr_result = ta.atr(df['high'], df['low'], df['close'], length=14)
            if atr_result is not None and not atr_result.empty:
                # ATR returns a Series, get the last non-null value
                atr_series = atr_result.dropna()
                if len(atr_series) > 0:
                    atr = atr_series.iloc[-1]
                    if pd.isna(atr):
                        atr = 0
                else:
                    atr = 0
            else:
                atr = 0
            
            # Calculate ATR as percentage of current price
            current_price = df['close'].iloc[-1]
            atr_percent = (atr / current_price) * 100 if current_price > 0 else 0
            
            return {
                "adx": float(adx) if not pd.isna(adx) else 999,
                "atr": float(atr) if not pd.isna(atr) else 0,
                "atr_percent": float(atr_percent) if not pd.isna(atr_percent) else 0,
                "current_price": float(current_price)
            }
            
        except Exception as e:
            self.logger.warning(f"Error calculating indicators: {e}")
            return {"adx": 999, "atr": 0, "atr_percent": 0, "current_price": 0}
    
    def calculate_support_resistance(self, df: pd.DataFrame) -> Tuple[float, float]:
        """
        Calculate support and resistance levels from price data.
        
        Args:
            df: DataFrame with OHLCV data
            
        Returns:
            Tuple of (support_level, resistance_level)
        """
        if df.empty or len(df) < 20:
            current_price = df['close'].iloc[-1] if not df.empty else 0
            return current_price * 0.95, current_price * 1.05
        
        try:
            # Use recent data for support/resistance
            recent_df = df.tail(50)
            
            # Support: lowest low in recent period
            support = recent_df['low'].min()
            
            # Resistance: highest high in recent period
            resistance = recent_df['high'].max()
            
            # Add some buffer
            price_range = resistance - support
            support = support - (price_range * 0.05)  # 5% buffer below
            resistance = resistance + (price_range * 0.05)  # 5% buffer above
            
            return float(support), float(resistance)
            
        except Exception as e:
            self.logger.warning(f"Error calculating support/resistance: {e}")
            current_price = df['close'].iloc[-1] if not df.empty else 0
            return current_price * 0.95, current_price * 1.05
    
    def scan_pair(self, symbol: str) -> Optional[Dict]:
        """
        Scan a single trading pair for Grid Trading suitability.
        
        Args:
            symbol: Trading pair symbol
            
        Returns:
            Dictionary with scan results or None if not suitable
        """
        try:
            # Get 24h volume
            volume_24h = self.get_24h_volume(symbol)
            if volume_24h < self.min_24h_volume_usdt:
                return None
            
            # Get klines
            df = self.get_klines(symbol, self.candle_timeframe, self.candle_limit)
            if df.empty:
                return None
            
            # Calculate indicators
            indicators = self.calculate_indicators(df)
            adx = indicators["adx"]
            atr_percent = indicators["atr_percent"]
            current_price = indicators["current_price"]
            
            # Filter by ADX (low ADX = sideways market)
            if adx > self.adx_threshold:
                return None
            
            # Filter by ATR (moderate volatility)
            if atr_percent < self.min_atr_percent or atr_percent > self.max_atr_percent:
                return None
            
            # Calculate support and resistance
            support, resistance = self.calculate_support_resistance(df)
            
            # Calculate score (lower ADX and moderate ATR = better)
            # Score formula: (1 / ADX) * (1 / abs(ATR_percent - optimal_ATR))
            optimal_atr = (self.min_atr_percent + self.max_atr_percent) / 2
            atr_diff = abs(atr_percent - optimal_atr)
            score = (1 / max(adx, 1)) * (1 / max(atr_diff, 0.1)) * (volume_24h / 1000000)
            
            return {
                "symbol": symbol,
                "volume_24h": volume_24h,
                "adx": adx,
                "atr": indicators["atr"],
                "atr_percent": atr_percent,
                "current_price": current_price,
                "support": support,
                "resistance": resistance,
                "score": score
            }
            
        except Exception as e:
            self.logger.warning(f"Error scanning pair {symbol}: {e}")
            return None
    
    def scan_market(self, top_n: int = 3) -> List[Dict]:
        """
        Scan the market for suitable trading pairs.
        
        Args:
            top_n: Number of top pairs to return
            
        Returns:
            List of top N suitable trading pairs with recommendations
        """
        self.logger.info("Starting market scan...")
        
        # Get all USDT pairs
        usdt_pairs = self.get_all_usdt_pairs()
        if not usdt_pairs:
            self.logger.error("No USDT pairs found")
            return []
        
        # Scan pairs
        suitable_pairs = []
        scanned_count = 0
        
        for symbol in usdt_pairs:
            scanned_count += 1
            if scanned_count % 10 == 0:
                self.logger.info(f"Scanned {scanned_count}/{len(usdt_pairs)} pairs...")
            
            result = self.scan_pair(symbol)
            if result:
                suitable_pairs.append(result)
        
        # Sort by score (highest first)
        suitable_pairs.sort(key=lambda x: x["score"], reverse=True)
        
        # Get top N
        top_pairs = suitable_pairs[:top_n]
        
        # Add recommendations
        for pair in top_pairs:
            # Recommend grid bounds based on support/resistance
            pair["recommended_lower_bound"] = pair["support"]
            pair["recommended_upper_bound"] = pair["resistance"]
            
            # Recommend stop loss (2 ATR below lower bound)
            atr = pair["atr"]
            pair["recommended_stop_loss"] = pair["support"] - (2 * atr)
        
        self.logger.info(f"Market scan complete. Found {len(suitable_pairs)} suitable pairs.")
        self.logger.info(f"Top {len(top_pairs)} pairs:")
        for i, pair in enumerate(top_pairs, 1):
            self.logger.info(
                f"{i}. {pair['symbol']} - ADX: {pair['adx']:.2f}, "
                f"ATR%: {pair['atr_percent']:.2f}, Score: {pair['score']:.2f}"
            )
        
        return top_pairs

