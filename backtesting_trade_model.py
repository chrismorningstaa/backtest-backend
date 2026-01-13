import pandas as pd
import json
import numpy as np
import re
from datetime import datetime, timedelta
import os
from collections import defaultdict
import argparse
import sys
import io
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# ============================================================================
# API INTEGRATION - Parse command line arguments
# ============================================================================
parser = argparse.ArgumentParser()
parser.add_argument('--config', type=str, help='Path to config JSON file')
args = parser.parse_args()

# Load config if provided
config_data = None
if args.config:
    try:
        with open(args.config, 'r') as f:
            config_data = json.load(f)
        print(f"Loaded config from API: {args.config}")
    except Exception as e:
        print(f"Warning: Could not load config file: {e}")

# ============================================================================
# CONFIGURATION - MODIFY THESE SETTINGS
# ============================================================================

# Input file paths - Override from API if config provided
if config_data:
    OHLCV_CSV = config_data.get('ohlcv_path', 'ohlcv-data/ohlcv_new.csv')
    TRANSACTIONS_CSV = config_data.get('transactions_path', 'transactions-data/transact_new.csv')
    PROMISING_WALLETS_FILE = config_data.get('wallets_path', 'promising_wallets_20251112.csv')
else:
    OHLCV_CSV = 'ohlcv-data/ohlcv_new.csv'
    TRANSACTIONS_CSV = 'transactions-data/transact_new.csv'
    PROMISING_WALLETS_FILE = 'promising_wallets_20251112.csv'

# Output directory
OUTPUT_DIR = 'wallet_following_backtest_results'

# Output file prefix
OUTPUT_PREFIX = 'wallet_backtest'

# ============================================================================
# STRATEGY CONFIGURATION
# ============================================================================

# Entry settings - Override from API if config provided
ENTRY_DELAY_SECONDS = config_data.get('entryDelaySeconds', 1) if config_data else 1
USE_EMA200_FILTER = config_data.get('useEma200Filter', True) if config_data else True
FILTER_BY_WALLETS = config_data.get('filterByWallets', True) if config_data else True

# Exit settings (Take Profit / Stop Loss) - Override from API if config provided
TAKE_PROFIT_PCT = config_data.get('takeProfitPct', 20.0) if config_data else 20.0
STOP_LOSS_PCT = config_data.get('stopLossPct', 10.0) if config_data else 10.0
MAX_HOLD_SECONDS = config_data.get('maxHoldSeconds', 3600) if config_data else 3600

# Position sizing - Override from API if config provided
POSITION_SIZE_USD = config_data.get('positionSizeUsd', 100) if config_data else 100

# Transaction filters
ALLOWED_PROGRAMS = {
    "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P",
    "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",
}

# ============================================================================
# AUTO-GENERATED
# ============================================================================
RUN_DATETIME = datetime.now().strftime('%Y%m%d_%H%M%S')

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def load_promising_wallets(filepath):
    """Load list of promising wallets to follow (supports both CSV and JSON)
    Returns: (set of wallet addresses, DataFrame with full wallet data)
    """
    print(f"Loading promising wallets from: {filepath}")
    
    try:
        # Check file extension
        if filepath.endswith('.csv'):
            # Load from CSV
            df = pd.read_csv(filepath)
            
            # Find wallet address column (flexible naming)
            wallet_col = None
            for col in ['wallet_address', 'wallet', 'address', 'Account.Address']:
                if col in df.columns:
                    wallet_col = col
                    break
            
            if not wallet_col:
                print(f"ERROR: No wallet address column found!")
                print(f"   Available columns: {df.columns.tolist()}")
                exit(1)
            
            wallets_set = set(df[wallet_col].dropna().unique())
            
            print(f"Loaded {len(wallets_set)} promising wallets")
            print(f"  Columns: {df.columns.tolist()}")
            
            return wallets_set, df
            
        else:
            # Load from JSON
            with open(filepath, 'r') as f:
                data = json.load(f)
            
            # Extract wallet addresses
            wallets = set()
            for item in data:
                addr = item.get('wallet_address')
                if addr:
                    wallets.add(addr)
            
            # Convert to DataFrame
            df = pd.DataFrame(data)
            
            print(f"Loaded {len(wallets)} promising wallets")
            return wallets, df
    
    except FileNotFoundError:
        print(f"ERROR: Wallet file not found: {filepath}")
        exit(1)
    except Exception as e:
        print(f"ERROR loading wallets: {e}")
        import traceback
        traceback.print_exc()
        exit(1)

    """Load list of promising wallets to follow (supports both CSV and JSON)
    Returns: (set of wallet addresses, DataFrame with full wallet data)
    """
    print(f"Loading promising wallets from: {filepath}")
    
    try:
        # Check file extension
        if filepath.endswith('.csv'):
            # Load from CSV
            # df = pd.read_csv(filepath) to be change
            pd.read_csv(filepath, engine='pyarrow')
            # Find wallet address column (flexible naming)
            wallet_col = None
            for col in ['wallet_address', 'wallet', 'address', 'Account.Address']:
                if col in df.columns:
                    wallet_col = col
                    break
            
            if not wallet_col:
                print(f"  ERROR: No wallet address column found!")
                print(f"   Available columns: {df.columns.tolist()}")
                exit(1)
            
            wallets_set = set(df[wallet_col].dropna().unique())
            
            print(f"  Loaded {len(wallets_set)} promising wallets")
            print(f"  Columns: {df.columns.tolist()}")
            
            return wallets_set, df
            
        else:
            # Load from JSON
            with open(filepath, 'r') as f:
                data = json.load(f)
            
            # Extract wallet addresses
            wallets = set()
            for item in data:
                addr = item.get('wallet_address')
                if addr:
                    wallets.add(addr)
            
            # Convert to DataFrame
            df = pd.DataFrame(data)
            
            print(f"  Loaded {len(wallets)} promising wallets")
            return wallets, df
    
    except FileNotFoundError:
        print(f"  ERROR: Wallet file not found: {filepath}")
        exit(1)
    except Exception as e:
        print(f"  ERROR loading wallets: {e}")
        import traceback
        traceback.print_exc()
        exit(1)

def calculate_ema200(df):
    """
    Calculate EMA200 for each token.
    Note: This is actually a Simple Moving Average (SMA) of the last 200 candles,
    not an Exponential Moving Average. Column is named ema200 for consistency.
    """
    # Sort by mint and timestamp to ensure correct order
    df = df.sort_values(['mint_address', 'timestamp']).reset_index(drop=True)
    
    # Calculate 200-period moving average grouped by mint_address
    # Using rolling window of 200 periods
    df['ema200'] = df.groupby('mint_address')['close'].transform(
        lambda x: x.rolling(window=200, min_periods=1).mean()
    )
    
    return df

def load_ohlcv_data(filepath, min_date=None, max_date=None, mint_filter=None):
    """Load OHLCV data from single CSV file with memory-efficient chunked loading and filtering"""
    print(f"\nLoading OHLCV data from: {filepath}")
    
    try:
        if mint_filter:
            print(f"  Loading with MINT filtering ({len(mint_filter)} tokens) - memory-efficient!")
        print(f"  Loading in chunks with date filtering (memory-safe)...")
        
        # Load in chunks and filter by date AND mint
        chunk_size = 100000  # 100k rows at a time
        chunks = []
        rows_loaded = 0
        rows_kept = 0
        first_chunk = True
        
        for chunk in pd.read_csv(filepath, chunksize=chunk_size):
            rows_loaded += len(chunk)
            
            # Check first chunk for required columns
            if first_chunk:
                if 'timestamp' not in chunk.columns:
                    print(f"  ERROR: No 'timestamp' column found!")
                    print(f"   Available columns: {chunk.columns.tolist()}")
                    exit(1)
                if 'mint_address' not in chunk.columns and mint_filter:
                    print(f"  ERROR: No 'mint_address' column found for mint filtering!")
                    print(f"   Available columns: {chunk.columns.tolist()}")
                    exit(1)
                first_chunk = False
            
            # Convert timestamp
            chunk['timestamp'] = pd.to_datetime(chunk['timestamp'])
            
            # Filter by date range if provided
            if min_date is not None and max_date is not None:
                # Add some buffer (1 hour before and after)
                buffer = pd.Timedelta(hours=1)
                chunk = chunk[
                    (chunk['timestamp'] >= min_date - buffer) &
                    (chunk['timestamp'] <= max_date + buffer)
                ]
            
            # Filter by mint addresses if provided (HUGE memory saver!)
            if mint_filter and len(chunk) > 0:
                chunk = chunk[chunk['mint_address'].isin(mint_filter)]
            
            if len(chunk) > 0:
                chunks.append(chunk)
                rows_kept += len(chunk)
            
            if rows_loaded % 500000 == 0:
                print(f"    Processed {rows_loaded:,} rows, kept {rows_kept:,}...")
        
        print(f"    Processed {rows_loaded:,} rows total, kept {rows_kept:,}")
        
        if len(chunks) == 0:
            print(f"  ERROR: No OHLCV data found after filtering!")
            if min_date and max_date:
                print(f"   Date range: {min_date} to {max_date}")
            if mint_filter:
                print(f"   Mint filter: {len(mint_filter)} tokens")
            exit(1)
        
        print(f"  Concatenating {len(chunks)} filtered chunks...")
        df = pd.concat(chunks, ignore_index=True)
        df = df.sort_values('timestamp').reset_index(drop=True)
        
        # Convert to timezone-naive for consistency
        if hasattr(df['timestamp'].dtype, 'tz') and df['timestamp'].dtype.tz is not None:
            df['timestamp'] = df['timestamp'].dt.tz_localize(None)
        
        reduction_pct = (1 - rows_kept / rows_loaded) * 100 if rows_loaded > 0 else 0
        print(f"  Loaded {len(df):,} OHLCV records ({rows_kept:,} kept from {rows_loaded:,} total, {reduction_pct:.1f}% reduction)")
        print(f"  Time range: {df['timestamp'].min()} to {df['timestamp'].max()}")
        print(f"  Unique tokens: {df['mint_address'].nunique()}")
        
        # Calculate EMA200 (actually SMA - Simple Moving Average of last 200 candles)
        print(f"  Calculating EMA200 (200-period moving average)...")
        df = calculate_ema200(df)
        print(f"    EMA200 calculated")
        
        return df
        
        return df
    
    except MemoryError as e:
        print(f"  ERROR: Out of memory!")
        print(f"   Your OHLCV file is too large.")
        print(f"   ")
        print(f"   SOLUTION: Create a filtered CSV with only your backtest dates")
        print(f"   Example: Filter to only Nov 10, 09:00-11:00 in Excel/Python")
        exit(1)
    except FileNotFoundError:
        print(f"  ERROR: OHLCV file not found: {filepath}")
        exit(1)
    except Exception as e:
        print(f"  ERROR loading OHLCV: {e}")
        import traceback
        traceback.print_exc()
        exit(1)

def load_transactions_data(filepath):
    """Load transactions from single CSV file"""
    print(f"\nLoading transactions from: {filepath}")
    
    try:
        df = pd.read_csv(filepath)
        
        print(f"  Detected columns: {df.columns.tolist()}")
        
        # Check if we have nested block column with timestamp
        if 'block' in df.columns and isinstance(df['block'].iloc[0], str):
            print(f"  Extracting timestamp from nested 'block' column...")
            
            # Parse timestamp from block column: {time=2025-11-10T09:00:00Z}
            def extract_time_from_block(block_str):
                if pd.isna(block_str):
                    return None
                try:
                    match = re.search(r'time=([^,}]+)', str(block_str))
                    if match:
                        time_str = match.group(1)
                        return pd.to_datetime(time_str)
                    return None
                except:
                    return None
            
            df['timestamp'] = df['block'].apply(extract_time_from_block)
            
            # Remove rows where timestamp extraction failed
            df = df.dropna(subset=['timestamp'])
            
        else:
            # Find timestamp column (flexible naming)
            timestamp_col = None
            for col in ['timestamp', 'date', 'time', 'Block.Time', 'block_time']:
                if col in df.columns:
                    timestamp_col = col
                    break
            
            if not timestamp_col:
                print(f"  ERROR: No timestamp column found!")
                print(f"   Available columns: {df.columns.tolist()}")
                print(f"   Expected one of: timestamp, date, time, Block.Time, or block with nested time")
                exit(1)
            
            print(f"  Using timestamp column: {timestamp_col}")
            
            # Convert timestamp
            df['timestamp'] = pd.to_datetime(df[timestamp_col])
        
        df = df.sort_values('timestamp').reset_index(drop=True)
        
        # Convert to timezone-naive for consistency
        if hasattr(df['timestamp'].dtype, 'tz') and df['timestamp'].dtype.tz is not None:
            df['timestamp'] = df['timestamp'].dt.tz_localize(None)
        
        print(f"  Loaded {len(df)} transactions")
        print(f"  Time range: {df['timestamp'].min()} to {df['timestamp'].max()}")
        
        return df
    
    except FileNotFoundError:
        print(f"  ERROR: Transactions file not found: {filepath}")
        exit(1)
    except Exception as e:
        print(f"  ERROR loading transactions: {e}")
        import traceback
        traceback.print_exc()
        exit(1)

def parse_nested_field(text, field_path):
    """
    Parse nested field from string format like: {key1=value1, key2={nested=value}}
    field_path example: 'buy.account.address' or 'buy.currency.mintaddress'
    """
    if pd.isna(text) or not isinstance(text, str):
        return None
    
    try:
        # Split path
        parts = field_path.split('.')
        
        # Navigate through nested structure
        current = text
        for i, part in enumerate(parts):
            # For the last part, we want the actual value
            is_last = (i == len(parts) - 1)
            
            # Find the part in the string
            # Look for "part=" followed by either:
            # - A value up to next comma or closing brace
            # - A nested object {....}
            
            # First try to find the field
            pattern = f"{part}="
            start_idx = current.find(pattern)
            if start_idx == -1:
                return None
            
            # Move past "part="
            start_idx += len(pattern)
            
            # Determine what follows
            value_start = start_idx
            
            # Check if it's a nested object
            if current[value_start:value_start+1] == '{':
                # Find matching closing brace
                brace_count = 0
                for j in range(value_start, len(current)):
                    if current[j] == '{':
                        brace_count += 1
                    elif current[j] == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            current = current[value_start:j+1]
                            break
            else:
                # It's a simple value - find the end (comma or closing brace)
                end_idx = value_start
                for j in range(value_start, len(current)):
                    if current[j] in [',', '}']:
                        end_idx = j
                        break
                else:
                    end_idx = len(current)
                
                if is_last:
                    # This is the final value we want
                    value = current[value_start:end_idx].strip()
                    return value if value else None
                else:
                    current = current[value_start:end_idx]
        
        return current.strip() if current else None
    except Exception as e:
        return None

def filter_wallet_buys_simple(transactions_df, promising_wallets_set, promising_wallets_df):
    """
    Filter transactions for promising wallet buys.
    Handles both flat CSV and nested string format.
    Returns signals with full wallet metadata.
    """
    signals = []
    
    # Determine wallet column name in the DataFrame
    wallet_col = None
    for col in ['wallet_address', 'wallet', 'address', 'Account.Address']:
        if col in promising_wallets_df.columns:
            wallet_col = col
            break
    
    if not wallet_col:
        print(f"   Could not find wallet column in promising_wallets_df")
        wallet_col = 'wallet_address'  # Default
    
    print(f"\n  Processing {len(transactions_df)} transactions...")
    
    # Check if we have nested format (columns: block, trade, transaction, trade_type, date)
    has_nested = 'trade' in transactions_df.columns and isinstance(transactions_df['trade'].iloc[0], str)
    
    if has_nested:
        print(f"  Detected nested data format, parsing...")
        
        # Filter for buys first
        buys = transactions_df[transactions_df['trade_type'] == 'buy'].copy()
        print(f"  Total buy transactions: {len(buys)}")
        
        # Diagnostic: Check first few extractions
        print(f"\n  Diagnostic: Checking first 5 buy transactions...")
        sample_wallets = []
        for idx, row in buys.head(5).iterrows():
            trade_str = row['trade']
            wallet = parse_nested_field(trade_str, 'buy.account.address')
            mint = parse_nested_field(trade_str, 'buy.currency.mintaddress')
            price = parse_nested_field(trade_str, 'buy.priceinusd')
            print(f"    Trade sample:")
            print(f"      Wallet extracted: {wallet}")
            print(f"      Mint extracted: {mint}")
            print(f"      Price extracted: {price}")
            print(f"      In promising wallets? {wallet in promising_wallets_set if wallet else False}")
            if wallet:
                sample_wallets.append(wallet)
        
        # Show sample of promising wallets
        print(f"\n  Sample promising wallets (first 5):")
        for w in list(promising_wallets_set)[:5]:
            print(f"    {w}")
        
        print(f"\n  Comparing formats...")
        if sample_wallets and promising_wallets_set:
            print(f"    Extracted wallet length: {len(sample_wallets[0]) if sample_wallets else 0}")
            print(f"    Promising wallet length: {len(list(promising_wallets_set)[0])}")
        
        # Check wallet filtering setting
        if not FILTER_BY_WALLETS:
            print(f"\n     WALLET FILTERING IS DISABLED (FILTER_BY_WALLETS = False)")
            print(f"    Will process ALL wallet buys, not just promising wallets")
        else:
            # Check for ANY overlap
            print(f"\n  Checking for wallet overlap in all transactions...")
            all_transaction_wallets = set()
            for idx, row in buys.head(1000).iterrows():  # Check first 1000 for speed
                wallet = parse_nested_field(row['trade'], 'buy.account.address')
                if wallet:
                    all_transaction_wallets.add(wallet)
            
            overlap = all_transaction_wallets & promising_wallets_set
            print(f"    Transaction wallets (sample of 1000): {len(all_transaction_wallets)}")
            print(f"    Overlap with promising wallets: {len(overlap)}")
            
            if len(overlap) > 0:
                print(f"      Found {len(overlap)} matching wallets!")
                print(f"    Sample matches: {list(overlap)[:3]}")
            else:
                print(f"       NO OVERLAP FOUND!")
                print(f"    This means your promising_wallets CSV doesn't contain")
                print(f"    any wallets that traded during this time period.")
                print(f"    ")
                print(f"    Possible solutions:")
                print(f"    1. Use wallets from BEFORE this date range")
                print(f"    2. Set FILTER_BY_WALLETS = False to test ALL wallets")
                print(f"    3. Check wallet list is correct")
        
        print(f"\n  Processing all {len(buys)} buy transactions...")
        
        processed = 0
        for idx, row in buys.iterrows():
            if (processed + 1) % 1000 == 0:
                print(f"    Parsed {processed + 1}/{len(buys)} buys...")
            processed += 1
            
            trade_str = row['trade']
            
            # Extract wallet address
            wallet = parse_nested_field(trade_str, 'buy.account.address')
            
            # Filter by promising wallets if enabled
            if FILTER_BY_WALLETS:
                if not wallet or wallet not in promising_wallets_set:
                    continue
            else:
                if not wallet:
                    continue
            
            # Extract mint address
            mint = parse_nested_field(trade_str, 'buy.currency.mintaddress')
            if not mint:
                continue
            
            # Extract price
            price_str = parse_nested_field(trade_str, 'buy.priceinusd')
            if not price_str:
                continue
            
            try:
                # Handle scientific notation
                price = float(price_str)
                if price <= 0:
                    continue
            except:
                continue
            
            # Get wallet metadata from promising_wallets_df
            wallet_metadata = {}
            if wallet in promising_wallets_set:
                wallet_row = promising_wallets_df[promising_wallets_df[wallet_col] == wallet]
                if not wallet_row.empty:
                    wallet_metadata = wallet_row.iloc[0].to_dict()
            
            signals.append({
                'wallet': wallet,
                'mint': mint,
                'timestamp': row['timestamp'],
                'price_usd': price,
                'wallet_metadata': wallet_metadata  # Include all wallet columns
            })
        
        print(f"  Valid signals from promising wallets: {len(signals)}")
        
    else:
        # Original flat CSV handling
        # Detect column names (flexible)
        type_col = None
        wallet_col = None
        mint_col = None
        price_col = None
        success_col = None
        program_col = None
        
        cols = transactions_df.columns.tolist()
        
        # Find type column
        for col in ['trade_type', 'type', 'side']:
            if col in cols:
                type_col = col
                break
        
        # Find wallet column
        for col in ['wallet_address', 'buyer_wallet', 'wallet', 'Trade.Sell.Account.Address']:
            if col in cols:
                wallet_col = col
                break
        
        # Find mint column
        for col in ['mint_address', 'token', 'mint', 'Trade.Buy.Currency.MintAddress']:
            if col in cols:
                mint_col = col
                break
        
        # Find price column
        for col in ['price_usd', 'price', 'Trade.Buy.PriceInUSD']:
            if col in cols:
                price_col = col
                break
        
        # Find success column
        for col in ['success', 'Transaction.Result.Success']:
            if col in cols:
                success_col = col
                break
        
        # Find program column
        for col in ['program_address', 'program', 'Trade.Dex.ProgramAddress']:
            if col in cols:
                program_col = col
                break
        
        print(f"\n  Detected columns:")
        print(f"    Type: {type_col}")
        print(f"    Wallet: {wallet_col}")
        print(f"    Mint: {mint_col}")
        print(f"    Price: {price_col}")
        print(f"    Success: {success_col}")
        print(f"    Program: {program_col}")
        
        if not all([type_col, wallet_col, mint_col, price_col]):
            print(f"  ERROR: Missing required columns!")
            print(f"   Available columns: {cols}")
            exit(1)
        
        # Filter for buy transactions
        buys = transactions_df[transactions_df[type_col] == 'buy'].copy()
        
        print(f"\n  Total buy transactions: {len(buys)}")
        
        # Filter for promising wallets
        buys = buys[buys[wallet_col].isin(promising_wallets_set)]
        
        print(f"  Buys from promising wallets: {len(buys)}")
        
        # Filter by success if column exists
        if success_col:
            buys = buys[buys[success_col] == True]
            print(f"  Successful buys: {len(buys)}")
        
        # Filter by program if column exists
        if program_col and ALLOWED_PROGRAMS:
            buys = buys[buys[program_col].isin(ALLOWED_PROGRAMS)]
            print(f"  Buys from allowed programs: {len(buys)}")
        
        # Convert to signals with wallet metadata
        for _, row in buys.iterrows():
            try:
                price = float(row[price_col])
                if price <= 0:
                    continue
                
                wallet = row[wallet_col]
                
                # Get wallet metadata from promising_wallets_df
                wallet_metadata = {}
                if wallet in promising_wallets_set:
                    # Find wallet column in DataFrame
                    wallet_df_col = None
                    for col in ['wallet_address', 'wallet', 'address', 'Account.Address']:
                        if col in promising_wallets_df.columns:
                            wallet_df_col = col
                            break
                    
                    if wallet_df_col:
                        wallet_row = promising_wallets_df[promising_wallets_df[wallet_df_col] == wallet]
                        if not wallet_row.empty:
                            wallet_metadata = wallet_row.iloc[0].to_dict()
                
                signals.append({
                    'wallet': wallet,
                    'mint': row[mint_col],
                    'timestamp': row['timestamp'],
                    'price_usd': price,
                    'wallet_metadata': wallet_metadata
                })
            except:
                continue
        
        print(f"  Valid signals: {len(signals)}")
    
    return signals

def get_ohlcv_at_time(ohlcv_df, mint_address, timestamp, tolerance_seconds=5):
    """
    Get OHLCV data for a token at a specific time.
    Returns the closest OHLCV record within tolerance.
    """
    token_data = ohlcv_df[ohlcv_df['mint_address'] == mint_address].copy()
    
    if len(token_data) == 0:
        return None
    
    # Find closest timestamp
    token_data['time_diff'] = abs((token_data['timestamp'] - timestamp).dt.total_seconds())
    closest = token_data[token_data['time_diff'] <= tolerance_seconds]
    
    if len(closest) == 0:
        return None
    
    return closest.iloc[0].to_dict()

def check_entry_conditions(ohlcv_row):
    """Check if entry conditions are met"""
    
    # Check EMA200 filter
    if USE_EMA200_FILTER:
        ema200 = ohlcv_row.get('ema200')
        close = ohlcv_row.get('close')
        
        if pd.isna(ema200) or pd.isna(close):
            return False, "Missing EMA200 or close price"
        
        if close <= ema200:
            return False, "Price below EMA200"
    
    return True, "Conditions met"

def simulate_trade(ohlcv_df, mint_address, entry_time, entry_price):
    """
    Simulate a trade from entry to exit.
    Returns trade result or None if trade couldn't be simulated.
    """
    
    # Calculate TP and SL prices
    tp_price = entry_price * (1 + TAKE_PROFIT_PCT / 100)
    sl_price = entry_price * (1 - STOP_LOSS_PCT / 100)
    
    # Get future OHLCV data for this token
    future_data = ohlcv_df[
        (ohlcv_df['mint_address'] == mint_address) &
        (ohlcv_df['timestamp'] > entry_time)
    ].copy()
    
    if len(future_data) == 0:
        return None
    
    # Sort by timestamp
    future_data = future_data.sort_values('timestamp')
    
    # Max hold time
    max_time = entry_time + timedelta(seconds=MAX_HOLD_SECONDS)
    
    # Check each candle for exit
    for idx, row in future_data.iterrows():
        current_time = row['timestamp']
        
        # Check max duration
        if current_time >= max_time:
            exit_price = float(row['close'])
            duration = (current_time - entry_time).total_seconds()
            profit_pct = ((exit_price - entry_price) / entry_price) * 100
            
            return {
                'exit_time': current_time,
                'exit_price': exit_price,
                'exit_reason': 'Max Duration',
                'duration_seconds': duration,
                'profit_pct': profit_pct
            }
        
        # Check TP (using high)
        high = float(row['high'])
        if high >= tp_price:
            duration = (current_time - entry_time).total_seconds()
            profit_pct = TAKE_PROFIT_PCT
            
            return {
                'exit_time': current_time,
                'exit_price': tp_price,
                'exit_reason': 'Take Profit',
                'duration_seconds': duration,
                'profit_pct': profit_pct
            }
        
        # Check SL (using low)
        low = float(row['low'])
        if low <= sl_price:
            duration = (current_time - entry_time).total_seconds()
            profit_pct = -STOP_LOSS_PCT
            
            return {
                'exit_time': current_time,
                'exit_price': sl_price,
                'exit_reason': 'Stop Loss',
                'duration_seconds': duration,
                'profit_pct': profit_pct
            }
    
    # Ran out of data
    last_row = future_data.iloc[-1]
    exit_price = float(last_row['close'])
    duration = (last_row['timestamp'] - entry_time).total_seconds()
    profit_pct = ((exit_price - entry_price) / entry_price) * 100
    
    return {
        'exit_time': last_row['timestamp'],
        'exit_price': exit_price,
        'exit_reason': 'End of Data',
        'duration_seconds': duration,
        'profit_pct': profit_pct
    }

# ============================================================================
# MAIN BACKTESTING ENGINE
# ============================================================================

def run_backtest():
    """Main backtesting function"""
    
    print("="*80)
    print("WALLET FOLLOWING BACKTEST ENGINE")
    print("="*80)
    
    # Load data
    promising_wallets_set, promising_wallets_df = load_promising_wallets(PROMISING_WALLETS_FILE)
    
    # Load transactions first to get date range AND mints
    transactions_df = load_transactions_data(TRANSACTIONS_CSV)
    
    # Get date range from transactions
    min_date = transactions_df['timestamp'].min()
    max_date = transactions_df['timestamp'].max()
    
    print(f"\n  Date range from transactions: {min_date} to {max_date}")
    
    # Extract unique mints from transactions (for OHLCV filtering)
    print(f"  Extracting unique token mints from transactions...")
    
    # Get all mints that appear in buy transactions
    all_mints = set()
    processed = 0
    
    for idx, row in transactions_df[transactions_df['trade_type'] == 'buy'].iterrows():
        if 'trade' in row and isinstance(row['trade'], str):
            mint = parse_nested_field(row['trade'], 'buy.currency.mintaddress')
            if mint:
                all_mints.add(mint)
        
        processed += 1
        if processed % 5000 == 0:
            print(f"    Extracted mints from {processed} transactions, found {len(all_mints)} unique tokens...")
    
    if len(all_mints) == 0:
        print(f"     No mints extracted, will load all OHLCV (may be slow)")
        mint_filter = None
    else:
        print(f"   Found {len(all_mints)} unique token mints")
        print(f"  Will load OHLCV only for these tokens (huge memory savings!)")
        mint_filter = all_mints
    
    # Load OHLCV with date AND mint filtering
    ohlcv_df = load_ohlcv_data(OHLCV_CSV, min_date, max_date, mint_filter)
    
    print(f"\nStrategy Configuration:")
    print(f"  Entry Delay: {ENTRY_DELAY_SECONDS} seconds")
    print(f"  EMA200 Filter: {'ON' if USE_EMA200_FILTER else 'OFF'}")
    print(f"  Take Profit: {TAKE_PROFIT_PCT}%")
    print(f"  Stop Loss: {STOP_LOSS_PCT}%")
    print(f"  Max Hold: {MAX_HOLD_SECONDS} seconds")
    print(f"  Position Size: ${POSITION_SIZE_USD}")
    
    # Extract wallet buy signals
    print("\n" + "="*80)
    print("DETECTING WALLET BUY SIGNALS")
    print("="*80)
    
    signals = filter_wallet_buys_simple(transactions_df, promising_wallets_set, promising_wallets_df)
    
    if len(signals) == 0:
        print("\n ' No valid signals detected!")
        print("   Check that:")
        print("   - Promising wallets are in the transactions")
        print("   - Column names match expected format")
        print("   - Transactions have 'buy' type")
        exit(1)
    
    print("\n" + "="*80)
    print("PROCESSING SIGNALS")
    print("="*80)
    
    all_trades = []
    skip_reasons = defaultdict(int)
    active_trades = {}
    
    for idx, signal in enumerate(signals):
        if (idx + 1) % 10 == 0:
            print(f"Processing signal {idx + 1}/{len(signals)}...")
        
        mint = signal['mint']
        signal_time = signal['timestamp']
        wallet_metadata = signal.get('wallet_metadata', {})
        
        # Skip if already have active trade for this token
        if mint in active_trades:
            skip_reasons['Already trading this token'] += 1
            continue
        
        # Calculate entry time (signal time + delay)
        entry_time = signal_time + timedelta(seconds=ENTRY_DELAY_SECONDS)
        
        # Get OHLCV at entry time
        ohlcv_at_entry = get_ohlcv_at_time(ohlcv_df, mint, entry_time)
        
        if not ohlcv_at_entry:
            skip_reasons['No OHLCV data at entry time'] += 1
            continue
        
        # Check entry conditions
        conditions_met, reason = check_entry_conditions(ohlcv_at_entry)
        
        if not conditions_met:
            skip_reasons[reason] += 1
            continue
        
        # Enter trade
        entry_price = float(ohlcv_at_entry['close'])
        
        # Simulate trade
        exit_result = simulate_trade(ohlcv_df, mint, entry_time, entry_price)
        
        if not exit_result:
            skip_reasons['No exit data available'] += 1
            continue
        
        # Record trade
        quantity = POSITION_SIZE_USD / entry_price
        profit_usd = (exit_result['exit_price'] - entry_price) * quantity
        
        # Build trade record with all wallet metadata columns
        trade_record = {
            'mint_address': mint,
            'signal_time': signal_time,
            'signal_wallet': signal['wallet'],
            'entry_time': entry_time,
            'entry_price': entry_price,
            'exit_time': exit_result['exit_time'],
            'exit_price': exit_result['exit_price'],
            'exit_reason': exit_result['exit_reason'],
            'quantity': quantity,
            'position_size_usd': POSITION_SIZE_USD,
            'profit_usd': profit_usd,
            'profit_pct': exit_result['profit_pct'],
            'duration_seconds': exit_result['duration_seconds']
        }
        
        # Add all wallet metadata columns (excluding the wallet_address itself)
        for key, value in wallet_metadata.items():
            # Skip wallet address column as it's already included as signal_wallet
            if key not in ['wallet_address', 'wallet', 'address', 'Account.Address']:
                trade_record[key] = value
        
        all_trades.append(trade_record)
        
    print("\n" + "="*80)
    print("BACKTEST COMPLETE")
    print("="*80)
    print(f"Total Signals Detected: {len(signals)}")
    print(f"Total Trades Executed: {len(all_trades)}")
    print(f"Signals Skipped: {sum(skip_reasons.values())}")
    
    if skip_reasons:
        print(f"\nSkip Reasons:")
        for reason, count in sorted(skip_reasons.items(), key=lambda x: x[1], reverse=True):
            print(f"  {reason}: {count}")
    
    return signals, all_trades

def save_results(signals, trades):
    """Save backtest results"""
    
    print("\n" + "="*80)
    print("SAVING RESULTS")
    print("="*80)
    
    # Create output directory
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    
    # Save signals
    signals_df = pd.DataFrame(signals)
    # Remove wallet_metadata column if it exists (we only need it in trades)
    if 'wallet_metadata' in signals_df.columns:
        signals_df = signals_df.drop(columns=['wallet_metadata'])
    signals_file = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_signals_{RUN_DATETIME}.csv")
    signals_df.to_csv(signals_file, index=False)
    print(f"  Saved {len(signals)} signals: {signals_file}")
    
    # Save trades
    if trades:
        trades_df = pd.DataFrame(trades)
        trades_file = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_trades_{RUN_DATETIME}.csv")
        trades_df.to_csv(trades_file, index=False)
        print(f"  Saved {len(trades)} trades: {trades_file}")
        
        # Calculate performance
        winning_trades = len(trades_df[trades_df['profit_pct'] > 0])
        losing_trades = len(trades_df[trades_df['profit_pct'] < 0])
        win_rate = (winning_trades / len(trades_df) * 100) if len(trades_df) > 0 else 0
        
        total_profit = trades_df['profit_usd'].sum()
        avg_profit = trades_df['profit_pct'].mean()
        avg_duration = trades_df['duration_seconds'].mean()
        
        # Exit reason breakdown
        exit_reasons = trades_df['exit_reason'].value_counts().to_dict()
        
        # Save summary
        summary = {
            'backtest_timestamp': RUN_DATETIME,
            'data_files': {
                'ohlcv': OHLCV_CSV,
                'transactions': TRANSACTIONS_CSV,
                'wallets': PROMISING_WALLETS_FILE
            },
            'strategy_config': {
                'entry_delay_seconds': ENTRY_DELAY_SECONDS,
                'use_ema200_filter': USE_EMA200_FILTER,
                'take_profit_pct': TAKE_PROFIT_PCT,
                'stop_loss_pct': STOP_LOSS_PCT,
                'max_hold_seconds': MAX_HOLD_SECONDS,
                'position_size_usd': POSITION_SIZE_USD
            },
            'performance': {
                'total_signals': len(signals),
                'total_trades': len(trades),
                'winning_trades': int(winning_trades),
                'losing_trades': int(losing_trades),
                'win_rate_pct': win_rate,
                'total_profit_usd': total_profit,
                'avg_profit_pct': avg_profit,
                'avg_duration_seconds': avg_duration,
                'exit_reasons': exit_reasons
            }
        }
        
        summary_file = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_summary_{RUN_DATETIME}.json")
        with open(summary_file, 'w') as f:
            json.dump(summary, f, indent=2, default=str)
        print(f"  Saved summary: {summary_file}")
        
        # Display results
        print("\n" + "="*80)
        print("PERFORMANCE SUMMARY")
        print("="*80)
        print(f"Total Signals: {len(signals)}")
        print(f"Total Trades: {len(trades)}")
        print(f"Win Rate: {win_rate:.2f}%")
        print(f"Total Profit: ${total_profit:.2f}")
        print(f"Avg Profit: {avg_profit:.2f}%")
        print(f"Avg Duration: {avg_duration:.1f} seconds ({avg_duration/60:.1f} minutes)")
        print(f"\nExit Reasons:")
        for reason, count in exit_reasons.items():
            pct = (count / len(trades) * 100)
            print(f"  {reason}: {count} ({pct:.1f}%)")
    
    else:
        print("\n   No trades executed")
        print("   Possible reasons:")
        print("   - All signals filtered by EMA200")
        print("   - No OHLCV data matching signal times")
        print("   - Entry delay pushed entry past available data")

def main():
    """Main execution"""
    
    try:
        signals, trades = run_backtest()
        save_results(signals, trades)
        
        print("\nBacktest completed successfully!")
        print(f"Results saved to: {OUTPUT_DIR}/\n")
        
    except Exception as e:
        print(f"\n  ERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()