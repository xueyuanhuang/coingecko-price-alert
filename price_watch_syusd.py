#!/usr/bin/env python3
"""
SYUSD Price Threshold Telegram Alert Script

Monitors SYUSD (Synnax Stablecoin) price on CoinGecko and sends
Telegram alerts when price crosses the configured threshold.

Usage:
    1. Copy env.example to .env and fill in your credentials
    2. Run: python price_watch_syusd.py
"""

import os
import sys
import time
import signal
import logging
from datetime import datetime
from enum import Enum
from typing import Optional

import requests
from dotenv import load_dotenv
from zoneinfo import ZoneInfo

# ============================================================================
# Timezone Configuration
# ============================================================================

TIMEZONE = ZoneInfo("Asia/Singapore")

# ============================================================================
# Logging Setup (with Asia/Singapore timezone)
# ============================================================================

class SingaporeFormatter(logging.Formatter):
    """Custom formatter that uses Asia/Singapore timezone."""
    
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=TIMEZONE)
        if datefmt:
            return dt.strftime(datefmt)
        return dt.strftime("%Y-%m-%d %H:%M:%S")


def setup_logging() -> None:
    """Configure logging with INFO level and Singapore timezone."""
    handler = logging.StreamHandler(sys.stdout)
    formatter = SingaporeFormatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    handler.setFormatter(formatter)
    
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)


# ============================================================================
# Configuration
# ============================================================================

def mask_sensitive(value: str, visible_chars: int = 4) -> str:
    """Mask sensitive string, showing only first few characters."""
    if not value or len(value) <= visible_chars:
        return "****"
    return value[:visible_chars] + "*" * (len(value) - visible_chars)


def get_env(name: str, default: Optional[str] = None, required: bool = False) -> Optional[str]:
    """Get environment variable with optional default and required flag."""
    value = os.environ.get(name, default)
    if required and not value:
        logging.error(f"Required environment variable {name} is not set")
        sys.exit(1)
    return value


def get_config() -> dict:
    """Load configuration from environment variables."""
    threshold = float(get_env("THRESHOLD", "0.98"))
    reset_default = str(threshold - 0.005)
    
    config = {
        "tg_bot_token": get_env("TG_BOT_TOKEN", required=True),
        "tg_chat_id": get_env("TG_CHAT_ID", required=True),
        "threshold": threshold,
        "check_interval": int(get_env("CHECK_INTERVAL", "60")),
        "reset_threshold": float(get_env("RESET_THRESHOLD", reset_default)),
        "coingecko_api_url": get_env(
            "COINGECKO_API_URL", 
            "https://api.coingecko.com/api/v3/simple/price"
        ),
        "coingecko_ids": get_env("COINGECKO_IDS", "syusd"),
        "vs_currencies": get_env("VS_CURRENCIES", "usd"),
    }
    
    return config


def print_config(config: dict) -> None:
    """Print current configuration with sensitive fields masked."""
    logging.info("=" * 60)
    logging.info("SYUSD Price Watcher - Configuration")
    logging.info("=" * 60)
    logging.info(f"CoinGecko API URL: {config['coingecko_api_url']}")
    logging.info(f"Token ID: {config['coingecko_ids']}")
    logging.info(f"VS Currency: {config['vs_currencies']}")
    logging.info(f"Threshold: ${config['threshold']:.6f}")
    logging.info(f"Reset Threshold: ${config['reset_threshold']:.6f}")
    logging.info(f"Check Interval: {config['check_interval']}s")
    logging.info(f"TG Bot Token: {mask_sensitive(config['tg_bot_token'], 8)}")
    logging.info(f"TG Chat ID: {mask_sensitive(config['tg_chat_id'], 4)}")
    logging.info("=" * 60)


# ============================================================================
# State Machine
# ============================================================================

class PriceState(Enum):
    """State machine states for price monitoring."""
    BELOW = "BELOW"
    ABOVE = "ABOVE"


# ============================================================================
# CoinGecko API Client
# ============================================================================

# Required headers as per user specification
COINGECKO_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
}

# Exponential backoff settings for rate limiting
INITIAL_BACKOFF = 60  # seconds
MAX_BACKOFF = 3600    # 1 hour max
MAX_CONSECUTIVE_FAILURES = 10  # Avoid infinite retry loops


class CoinGeckoClient:
    """Client for fetching prices from CoinGecko API."""
    
    def __init__(self, api_url: str, token_id: str, vs_currency: str):
        self.api_url = api_url
        self.token_id = token_id
        self.vs_currency = vs_currency
        self.backoff_time = INITIAL_BACKOFF
        self.consecutive_failures = 0
        self.session = requests.Session()
        self.session.headers.update(COINGECKO_HEADERS)
    
    def get_price(self) -> Optional[float]:
        """
        Fetch the current price of the configured token from CoinGecko.
        
        Returns:
            Price as float, or None if fetch failed
        """
        params = {
            "ids": self.token_id,
            "vs_currencies": self.vs_currency,
        }
        
        try:
            response = self.session.get(
                self.api_url,
                params=params,
                timeout=30
            )
            
            # Handle rate limiting (429)
            if response.status_code == 429:
                self.consecutive_failures += 1
                logging.warning(
                    f"Rate limited by CoinGecko (429). "
                    f"Backing off for {self.backoff_time}s "
                    f"(failure {self.consecutive_failures}/{MAX_CONSECUTIVE_FAILURES})"
                )
                
                if self.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    logging.error("Too many consecutive failures, consider increasing CHECK_INTERVAL")
                
                time.sleep(self.backoff_time)
                # Exponential backoff
                self.backoff_time = min(self.backoff_time * 2, MAX_BACKOFF)
                return None
            
            # Reset backoff on successful request
            self.backoff_time = INITIAL_BACKOFF
            self.consecutive_failures = 0
            
            response.raise_for_status()
            data = response.json()
            
            # Handle empty response (often due to missing headers)
            if not data or data == {}:
                logging.error(
                    "CoinGecko returned empty response. "
                    "This often happens without proper User-Agent header."
                )
                return None
            
            # Validate response structure
            if self.token_id not in data:
                logging.error(f"Token '{self.token_id}' not found in response: {data}")
                return None
            
            if self.vs_currency not in data[self.token_id]:
                logging.error(
                    f"Currency '{self.vs_currency}' not found for token '{self.token_id}': {data}"
                )
                return None
            
            price = data[self.token_id][self.vs_currency]
            logging.info(f"SYUSD price: ${price:.6f}")
            return float(price)
            
        except requests.exceptions.Timeout:
            logging.error("Request to CoinGecko timed out")
            self.consecutive_failures += 1
            return None
        except requests.exceptions.ConnectionError as e:
            logging.error(f"Network error connecting to CoinGecko: {e}")
            self.consecutive_failures += 1
            return None
        except requests.exceptions.HTTPError as e:
            logging.error(f"HTTP error from CoinGecko: {e}")
            self.consecutive_failures += 1
            return None
        except ValueError as e:
            logging.error(f"Failed to parse JSON response: {e}")
            self.consecutive_failures += 1
            return None
        except Exception as e:
            logging.error(f"Unexpected error fetching price: {e}")
            self.consecutive_failures += 1
            return None


# ============================================================================
# Telegram Client
# ============================================================================

TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"
MAX_TELEGRAM_RETRIES = 3
TELEGRAM_RETRY_DELAY = 5  # seconds


class TelegramClient:
    """Client for sending messages via Telegram Bot API."""
    
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.api_url = TELEGRAM_API_URL.format(token=bot_token)
        self.session = requests.Session()
    
    def send_message(self, text: str, parse_mode: str = "HTML") -> bool:
        """
        Send a message to the configured Telegram chat.
        
        Args:
            text: Message text to send
            parse_mode: Parse mode (HTML or Markdown)
            
        Returns:
            True if message sent successfully, False otherwise
        """
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        
        for attempt in range(1, MAX_TELEGRAM_RETRIES + 1):
            try:
                response = self.session.post(
                    self.api_url,
                    data=payload,
                    timeout=30
                )
                
                if response.status_code == 200:
                    logging.info("Telegram message sent successfully")
                    return True
                
                # Parse error details if available
                try:
                    error_data = response.json()
                    error_desc = error_data.get("description", "Unknown error")
                except:
                    error_desc = response.text
                
                logging.warning(
                    f"Telegram API error (attempt {attempt}/{MAX_TELEGRAM_RETRIES}): "
                    f"Status {response.status_code}, Error: {error_desc}"
                )
                
            except requests.exceptions.Timeout:
                logging.warning(
                    f"Telegram request timed out (attempt {attempt}/{MAX_TELEGRAM_RETRIES})"
                )
            except requests.exceptions.ConnectionError as e:
                logging.warning(
                    f"Network error sending Telegram message "
                    f"(attempt {attempt}/{MAX_TELEGRAM_RETRIES}): {e}"
                )
            except Exception as e:
                logging.error(f"Unexpected error sending Telegram message: {e}")
            
            if attempt < MAX_TELEGRAM_RETRIES:
                time.sleep(TELEGRAM_RETRY_DELAY)
        
        logging.error("Failed to send Telegram message after all retries")
        return False


# ============================================================================
# Alert Formatter
# ============================================================================

def format_alert_message(
    token_name: str,
    current_price: float,
    threshold: float,
) -> str:
    """
    Format the alert message for Telegram.
    
    Args:
        token_name: Name of the token
        current_price: Current price in USD
        threshold: Price threshold that was crossed
        
    Returns:
        Formatted HTML message string
    """
    now = datetime.now(TIMEZONE)
    timestamp = now.strftime("%Y-%m-%d %H:%M:%S %Z")
    
    return (
        f"🚀 <b>Price Alert: {token_name}</b>\n\n"
        f"💰 Current Price: <code>${current_price:.6f}</code>\n"
        f"📈 Threshold: <code>${threshold:.6f}</code>\n"
        f"🕐 Time: <code>{timestamp}</code>\n\n"
        f"Price has crossed above the threshold!"
    )


# ============================================================================
# Price Watcher
# ============================================================================

class PriceWatcher:
    """Main price monitoring and alerting class."""
    
    def __init__(self, config: dict):
        self.config = config
        self.state = PriceState.BELOW
        self.running = True
        
        self.coingecko = CoinGeckoClient(
            api_url=config["coingecko_api_url"],
            token_id=config["coingecko_ids"],
            vs_currency=config["vs_currencies"],
        )
        self.telegram = TelegramClient(
            config["tg_bot_token"],
            config["tg_chat_id"]
        )
        
        # Register signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)
    
    def _handle_signal(self, signum: int, frame) -> None:
        """Handle shutdown signals gracefully."""
        signal_name = "SIGINT" if signum == signal.SIGINT else "SIGTERM"
        logging.info(f"Received {signal_name}, shutting down gracefully...")
        self.running = False
    
    def check_and_alert(self) -> None:
        """Check price and send alert if threshold is crossed."""
        price = self.coingecko.get_price()
        
        if price is None:
            logging.warning("Could not fetch price, will retry next interval")
            return
        
        threshold = self.config["threshold"]
        reset_threshold = self.config["reset_threshold"]
        
        if self.state == PriceState.BELOW:
            # Check if price crosses above threshold
            if price >= threshold:
                logging.info(
                    f"Price ${price:.6f} crossed above threshold ${threshold:.6f}, "
                    f"sending alert..."
                )
                
                message = format_alert_message(
                    token_name="SYUSD (Synnax Stablecoin)",
                    current_price=price,
                    threshold=threshold
                )
                
                if self.telegram.send_message(message):
                    self.state = PriceState.ABOVE
                    logging.info("State changed: BELOW -> ABOVE")
                else:
                    logging.error("Failed to send alert, will retry on next check")
            else:
                logging.info(
                    f"Price ${price:.6f} below threshold ${threshold:.6f} - State: {self.state.value}"
                )
        
        elif self.state == PriceState.ABOVE:
            # Check if price falls below reset threshold (hysteresis)
            if price < reset_threshold:
                logging.info(
                    f"Price ${price:.6f} fell below reset threshold ${reset_threshold:.6f}, "
                    f"resetting state"
                )
                self.state = PriceState.BELOW
                logging.info("State changed: ABOVE -> BELOW")
            else:
                logging.info(
                    f"Price ${price:.6f} still above reset ${reset_threshold:.6f} - "
                    f"State: {self.state.value} (no alert, already triggered)"
                )
    
    def run(self) -> None:
        """Main monitoring loop."""
        logging.info("Starting price monitoring...")
        logging.info(f"Initial State: {self.state.value}")
        logging.info("=" * 60)
        
        while self.running:
            try:
                self.check_and_alert()
            except Exception as e:
                logging.error(f"Unexpected error in check loop: {e}")
            
            # Sleep in small intervals to allow quick shutdown
            for _ in range(self.config["check_interval"]):
                if not self.running:
                    break
                time.sleep(1)
        
        logging.info("Price watcher stopped")


# ============================================================================
# Main Entry Point
# ============================================================================

def main() -> None:
    """Main entry point."""
    # Load .env file if it exists
    load_dotenv()
    
    # Setup logging
    setup_logging()
    
    logging.info("Loading configuration from environment...")
    config = get_config()
    
    # Print configuration (with sensitive fields masked)
    print_config(config)
    
    watcher = PriceWatcher(config)
    watcher.run()


if __name__ == "__main__":
    main()
