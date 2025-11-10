"""
Utility functions for the Grid Trading Bot.
Handles logging, API retry mechanisms, and common utilities.
"""

import os
import logging
import time
import json
from functools import wraps
from typing import Any, Callable, Optional, Tuple
from binance.exceptions import BinanceAPIException, BinanceRequestException

# Try to load dotenv for .env file support
try:
    from dotenv import load_dotenv
    load_dotenv()  # Load .env file if it exists
except ImportError:
    # python-dotenv not installed, skip
    pass


def setup_logging(log_file: str = "bot.log", log_level: int = logging.INFO) -> logging.Logger:
    """
    Setup logging configuration.
    
    Args:
        log_file: Path to log file
        log_level: Logging level
        
    Returns:
        Configured logger instance
    """
    # Create logger
    logger = logging.getLogger("GridTradingBot")
    logger.setLevel(log_level)
    
    # Remove existing handlers
    logger.handlers.clear()
    
    # Create formatters
    file_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    console_formatter = logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%H:%M:%S'
    )
    
    # File handler
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(log_level)
    file_handler.setFormatter(file_formatter)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)
    console_handler.setFormatter(console_formatter)
    
    # Add handlers
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    return logger


def retry_api_call(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    backoff_factor: float = 2.0,
    timeout: float = 10.0
):
    """
    Decorator for retrying API calls with exponential backoff.
    
    Args:
        max_retries: Maximum number of retry attempts
        initial_delay: Initial delay in seconds
        backoff_factor: Multiplier for delay between retries
        timeout: Timeout for API calls in seconds
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            logger = logging.getLogger("GridTradingBot")
            delay = initial_delay
            
            for attempt in range(max_retries):
                try:
                    # Add timeout to kwargs if function supports it
                    if 'timeout' in func.__code__.co_varnames:
                        kwargs['timeout'] = timeout
                    
                    return func(*args, **kwargs)
                    
                except (BinanceAPIException, BinanceRequestException) as e:
                    if attempt == max_retries - 1:
                        logger.error(f"API call failed after {max_retries} attempts: {e}")
                        raise
                    
                    # Check if error is retryable
                    if hasattr(e, 'status_code'):
                        # Don't retry on client errors (4xx) except 429 (rate limit)
                        if 400 <= e.status_code < 500 and e.status_code != 429:
                            logger.error(f"Non-retryable API error: {e}")
                            raise
                    
                    logger.warning(
                        f"API call failed (attempt {attempt + 1}/{max_retries}): {e}. "
                        f"Retrying in {delay:.2f} seconds..."
                    )
                    time.sleep(delay)
                    delay *= backoff_factor
                    
                except Exception as e:
                    logger.error(f"Unexpected error in API call: {e}")
                    if attempt == max_retries - 1:
                        raise
                    time.sleep(delay)
                    delay *= backoff_factor
                    
            return None
            
        return wrapper
    return decorator


def load_state(state_file: str = "state.json") -> dict:
    """
    Load bot state from JSON file.
    
    Args:
        state_file: Path to state file
        
    Returns:
        State dictionary
    """
    if not os.path.exists(state_file):
        return {
            "active_orders": {},
            "filled_orders": [],
            "total_pnl": 0.0,
            "total_fees": 0.0,
            "trade_count": 0,
            "winning_trades": 0,
            "session_start_balance": 0.0,
            "initial_capital": 0.0
        }
    
    try:
        with open(state_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        logging.getLogger("GridTradingBot").warning(f"Error loading state file: {e}. Using default state.")
        return {
            "active_orders": {},
            "filled_orders": [],
            "total_pnl": 0.0,
            "total_fees": 0.0,
            "trade_count": 0,
            "winning_trades": 0,
            "session_start_balance": 0.0,
            "initial_capital": 0.0
        }


def save_state(state: dict, state_file: str = "state.json") -> bool:
    """
    Save bot state to JSON file.
    
    Args:
        state: State dictionary
        state_file: Path to state file
        
    Returns:
        True if successful, False otherwise
    """
    try:
        with open(state_file, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        return True
    except IOError as e:
        logging.getLogger("GridTradingBot").error(f"Error saving state file: {e}")
        return False


def check_stop_signal(stop_file: str = "stop.txt") -> bool:
    """
    Check if stop signal file exists.
    
    Args:
        stop_file: Path to stop signal file
        
    Returns:
        True if stop signal exists, False otherwise
    """
    return os.path.exists(stop_file)


def get_api_credentials() -> Tuple[str, str]:
    """
    Get API credentials from environment variables or .env file.
    Priority: environment variables > .env file
    
    Returns:
        Tuple of (api_key, api_secret)
        
    Raises:
        ValueError: If credentials are not found
    """
    # Try to load .env file if dotenv is available
    try:
        from dotenv import load_dotenv
        load_dotenv()  # This will load .env file if it exists
    except ImportError:
        pass  # python-dotenv not installed, continue with env vars only
    
    api_key = os.getenv("BINANCE_API_KEY")
    api_secret = os.getenv("BINANCE_API_SECRET")
    
    if not api_key or not api_secret:
        raise ValueError(
            "API credentials not found. Please set BINANCE_API_KEY and BINANCE_API_SECRET in:\n"
            "  1. Environment variables, OR\n"
            "  2. .env file in the project root directory\n"
            "\n"
            "Example .env file content:\n"
            "  BINANCE_API_KEY=your_api_key_here\n"
            "  BINANCE_API_SECRET=your_api_secret_here"
        )
    
    return api_key, api_secret


def format_float(value: float, precision: int = 8) -> str:
    """
    Format float value with specified precision.
    
    Args:
        value: Float value to format
        precision: Number of decimal places
        
    Returns:
        Formatted string
    """
    return f"{value:.{precision}f}".rstrip('0').rstrip('.')


def calculate_percentage(value: float, total: float) -> float:
    """
    Calculate percentage.
    
    Args:
        value: Value to calculate percentage for
        total: Total value
        
    Returns:
        Percentage value
    """
    if total == 0:
        return 0.0
    return (value / total) * 100.0

